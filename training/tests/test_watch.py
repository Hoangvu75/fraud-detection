import json
from datetime import date, timedelta
from math import sqrt
from statistics import stdev
from unittest.mock import MagicMock, Mock

import pandas as pd
import pytest

import files
import watch
from split import midnight
from watch import bells, rates

FIRST = date(2027, 1, 1)
DAY = timedelta(days=1)
REPLIES = ["payment_id", "answered_at", "confirmed"]
COMPLAINTS = ["payment_id", "reported_at"]


def decisions(counts: list[int]) -> pd.DataFrame:
    days = pd.date_range(midnight(FIRST), periods=len(counts)).tz_convert("UTC")
    return pd.DataFrame(
        {
            "payment_id": range(sum(counts)),
            "decided_at": days.repeat(counts),
            "answer": "pass",
        }
    )


def test_last_decision_and_reply_before_midnight_count_on_the_decision_day() -> None:
    rows = decisions([1000, 2000, 999, 0])
    second = midnight(FIRST + DAY)
    before = second - timedelta(seconds=1)
    cutoff = midnight(FIRST + 4 * DAY)
    rows.loc[0, "decided_at"] = before
    rows.loc[[0, 1001, 1002, 1003], "answer"] = "ask"
    retries = pd.DataFrame(
        [(1000, before, "ask"), (1001, before, "pass"), (0, cutoff, "block")],
        columns=rows.columns,
    )
    rows = pd.concat([rows, retries], ignore_index=True)
    replies = pd.DataFrame(
        [
            (0, cutoff, True),
            (0, second, False),
            (1000, second, False),
            (1001, second + timedelta(seconds=1), False),
            (1001, second, True),
            (1002, second + timedelta(seconds=1), True),
            (1002, second, False),
        ],
        columns=REPLIES,
    )
    table = rates(
        rows, replies, pd.DataFrame(columns=COMPLAINTS), FIRST, FIRST + 3 * DAY
    )
    assert table.index.equals(pd.date_range(FIRST, periods=4))
    assert table["decided"].tolist() == [1000, 2000, 999, 0]
    assert table["not_me"].iloc[:2].tolist() == [1.0, 0.5]
    assert table["not_me"].iloc[2:].isna().all()


def test_complaints_use_calendar_days_and_include_quiet_days_in_the_average() -> None:
    rows = decisions([0, 999, 1000, 0] + [1000] * 7 + [2000, 1000, 999])
    second = midnight(FIRST + 2 * DAY)
    rows.loc[1, "decided_at"] = second - timedelta(seconds=1)
    report = second + 10 * DAY
    complaints = pd.DataFrame(
        [
            (0, report - timedelta(seconds=1)),
            (8999, report - timedelta(seconds=1)),
            (1, report),
            (999, report),
            (99999, report),
            (11000, report - DAY),
        ],
        columns=COMPLAINTS,
    )
    table = rates(
        rows, pd.DataFrame(columns=REPLIES), complaints, FIRST, FIRST + 13 * DAY
    )
    early = table["early_complaints"]
    assert early.iloc[:11].isna().all()
    assert early.iloc[11] == pytest.approx(2_000 / (10_999 / 11))
    assert early.iloc[12] == 1
    assert pd.isna(early.iloc[13])
    assert table["not_me"].iloc[2] == 0
    assert pd.isna(table["not_me"].iloc[3])


def test_week_and_earlier_days_skip_missing_numbers() -> None:
    earlier = [1, 3] * 7
    rate = pd.Series(earlier[:6] + [None] + earlier[6:] + [4] * 6 + [None] * 8 + [11])
    table = bells(rate)
    assert table.loc[rate.isna()].isna().all().all()
    assert table["week"].iloc[:7].isna().all()
    assert table["week"].iloc[7] == pytest.approx(13 / 7)
    assert table[["usual", "limit", "ring"]].iloc[:-1].isna().all().all()
    last = table.iloc[-1]
    assert last["week"] == 5
    assert last["usual"] == 2
    assert last["limit"] == pytest.approx(2 + 3 * stdev(earlier) / sqrt(7))
    assert last["ring"]


def test_only_28_earlier_days_count_and_equality_does_not_ring() -> None:
    table = bells(pd.Series([100] + [2] * 35))
    last = table.iloc[-1]
    assert last["limit"] == last["usual"] == last["week"] == 2
    assert not last["ring"]


@pytest.mark.parametrize("last_count", [0, 1000])
def test_watch_writes_the_last_calendar_day_even_if_missing(
    last_count: int, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    night = FIRST + 31 * DAY
    lake = Mock()
    rows = decisions([1000] * 30 + [last_count])
    rows.loc[30000:30006, "answer"] = "ask"
    lake.decisions_between.return_value = rows
    lake.confirmations_before.return_value = pd.DataFrame(
        [(key, midnight(night - DAY), False) for key in range(30000, 30007)],
        columns=REPLIES,
    )
    lake.complaints_before.return_value = pd.DataFrame(columns=COMPLAINTS)
    saved, mlflow = Mock(), MagicMock()
    monkeypatch.setattr(watch, "Lake", lambda: lake)
    monkeypatch.setattr(files, "write_json", saved)
    monkeypatch.setattr(watch, "mlflow", mlflow)
    monkeypatch.setenv("MLFLOW_TRACKING_URI", "http://mlflow")
    watch.watch(night)

    lake.decisions_between.assert_called_once_with(
        midnight(night - 60 * DAY), midnight(night)
    )
    lake.confirmations_before.assert_called_once_with(midnight(night))
    lake.complaints_before.assert_called_once_with(midnight(night))
    assert saved.call_args.args[:2] == (night, "watch.json")
    result = json.loads(json.dumps(saved.call_args.args[2], allow_nan=False))
    mlflow.set_experiment.assert_called_once_with("watch")
    mlflow.start_run.assert_called_once_with(
        run_name=f"night {night}", tags={"kind": "watch", "night": str(night)}
    )
    metrics = mlflow.log_metrics.call_args.args[0]
    html, name = mlflow.log_text.call_args.args
    assert name == "watch.html"
    assert "__DATA__" not in html and "Chuông báo sớm" in html
    assert len(capsys.readouterr().out.splitlines()) == 2
    if last_count:
        assert result["not_me"] == {
            "day": "2027-01-31",
            "rate": 7,
            "week": 1,
            "usual": 0,
            "limit": 0,
            "ring": True,
            "days": 31,
        }
        assert result["early_complaints"]["ring"] is False
        assert metrics["not_me_week"] == 1
        assert metrics["early_complaints_limit"] == 0
    else:
        for key in ("not_me", "early_complaints"):
            assert result[key]["day"] == "2027-01-31"
            for field in ("rate", "week", "usual", "limit", "ring"):
                assert result[key][field] is None
        assert metrics == {"not_me_days": 30, "early_complaints_days": 20}


def test_rate_without_a_baseline_is_not_a_normal_day() -> None:
    rate = pd.Series([0.0] * 20, index=pd.date_range(FIRST, periods=20))
    result = watch.summary(rate)
    assert result["rate"] == result["week"] == 0
    assert result["usual"] is result["limit"] is result["ring"] is None

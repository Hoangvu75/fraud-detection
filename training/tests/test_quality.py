from datetime import date, datetime, timedelta
from functools import partial

import pandas as pd
import pytest

import files
import quality
from split import VIETNAM, split_for

START = datetime(2026, 11, 1, tzinfo=VIETNAM)
END = START + timedelta(days=5)
problems = partial(
    quality.problems,
    start=START,
    end=END,
    expected=0,
    asked_instead=0,
    blocked_unknown=0,
)


def payments(start: datetime = START, end: datetime = END) -> pd.DataFrame:
    days = pd.date_range(start, end, inclusive="left").tz_convert("UTC")
    return pd.DataFrame(
        {
            "payment_id": range(len(days) * 100),
            "paid_at": days.repeat(100),
            "payments_now": 1,
            "amount_now": 100,
            "amount": 100,
            "times_usual": 1.0,
            "known_shop": 0,
            "fraud": ([True] + [False] * 99) * len(days),
            "weight": 1,
        }
    )


def test_days_start_at_vietnamese_midnight() -> None:
    assert problems(payments()) == []


def test_weight_must_be_a_positive_integer() -> None:
    assert "weight must be an integer" in problems(payments().assign(weight=1.5))[0]
    table = payments()
    table.loc[1, "weight"] = 0
    assert "weight must be at least 1" in problems(table)[0]


def test_daily_share_weights_both_fraud_and_total() -> None:
    table = payments()
    table.loc[0, "weight"] = 20
    table.loc[101, "weight"] = 501
    assert problems(table) == [
        "2026-11-01: fraud share is 16.81%, outside 0.2% to 4%.",
        "2026-11-02: fraud share is 0.17%, outside 0.2% to 4%.",
    ]


@pytest.mark.parametrize(
    ("expected", "actual", "broken"),
    [
        (19.99, 0, False),
        (20, 9, True),
        (20, 10, False),
        (20, 40, False),
        (20, 41, True),
    ],
)
def test_draw(expected: float, actual: int, broken: bool) -> None:
    issues = problems(payments(), expected=expected, asked_instead=actual)
    assert len(issues) == int(broken)
    if broken:
        assert "Asked instead of blocking" in issues[0]


def test_unknown_blocks_are_compared_to_weighted_frauds() -> None:
    table = payments()
    table.loc[table["fraud"], "weight"] = 4
    assert problems(table, blocked_unknown=1) == []
    assert problems(table, blocked_unknown=2) == [
        "2 payments were blocked without sampling, more than 5% of 20 weighted frauds."
    ]


def test_all_problems_are_listed_together() -> None:
    table = payments().drop(index=[*range(100), *range(150, 200)])
    table.loc[200:299, "fraud"] = False
    table.loc[300, "payments_now"] = 0
    table.loc[400, "amount_now"] = 99
    issues = problems(table)
    assert len(issues) == 5
    assert "2026-11-01: missing day, 0 payments." in issues
    assert "2026-11-02: only 50 payments, below 80% of the median (100)." in issues
    assert "2026-11-03: fraud share is 0.00%, outside 0.2% to 4%." in issues
    assert (
        "2026-11-04: payments_now must be at least 1, wrong in 1 rows, for example 0."
        in issues
    )
    assert (
        "2026-11-05: amount_now must be at least amount, wrong in 1 rows, for example 99."
        in issues
    )


def test_bad_columns_nulls_duplicates_and_dates() -> None:
    table = payments().drop(columns="payments_now").assign(extra=1)
    table.loc[0, "payment_id"] = 1
    table.loc[1, "amount"] = 0
    table.loc[2, "amount_now"] = None
    table.loc[3, "amount_now"] = 50
    table.loc[4, "paid_at"] = pd.Timestamp(END).tz_convert("UTC")
    table["fraud"] = table["fraud"].astype("boolean")
    table.loc[100:199, "fraud"] = pd.NA
    issues = "\n".join(problems(table))
    for message in (
        "missing column payments_now",
        "unexpected column extra",
        "must be unique",
        "2026-11-01: amount must be at least 1, wrong in 1 rows, for example 0",
        "must not be null",
        "amount_now must be at least amount",
        "must be in [2026-11-01, 2026-11-06)",
    ):
        assert message in issues


def test_times_usual_may_be_missing_but_must_be_positive() -> None:
    table = payments()
    table.loc[0, "times_usual"] = None
    assert problems(table) == []
    table.loc[1, "times_usual"] = 0
    assert "times_usual must be greater than 0" in problems(table)[0]


def test_known_shop_is_zero_or_one() -> None:
    table = payments()
    table.loc[0, "known_shop"] = 2
    assert "known_shop must be 0 or 1" in problems(table)[0]
    table = payments()
    table.loc[0, "known_shop"] = None
    assert "must not be null" in "\n".join(problems(table))


def test_missing_habits_after_the_first_week() -> None:
    table = payments()
    table.loc[:24, "times_usual"] = None
    assert problems(table) == [
        "2026-11-01: 25.00% of payments have no times_usual, so the nightly job did not run."
    ]
    table.loc[:19, "times_usual"] = None
    table.loc[20:24, "times_usual"] = 1.0
    assert problems(table) == []


def test_missing_habits_are_allowed_in_the_first_week() -> None:
    start = datetime(2026, 9, 1, tzinfo=VIETNAM)
    end = start + timedelta(days=7)
    table = payments(start, end)
    table["times_usual"] = None
    table["fraud"] = ([True] + [False] * 99) * 7
    assert problems(table, start=start, end=end) == []


def test_a_broken_column_gives_one_sentence_for_a_day() -> None:
    issues = problems(payments().assign(payments_now=0))
    assert len(issues) == 5
    assert all("wrong in 100 rows, for example 0." in issue for issue in issues)


def test_check_reports_both_tables_before_exiting(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    night = date(2026, 12, 30)
    tables = {
        f"{name}/payments.parquet": payments(start, end)
        for name, start, end in split_for(night).periods()
    }
    monkeypatch.setattr(files, "read_table", lambda night, name: tables[name])
    gathered = {
        "learn_expected_asked_instead": 20,
        "learn_asked_instead": 20,
        "learn_blocked_unknown": 0,
        "exam_expected_asked_instead": 0,
        "exam_asked_instead": 0,
        "exam_blocked_unknown": 0,
    }
    monkeypatch.setattr(files, "read_json", lambda night, name: gathered)
    quality.check(night)
    gathered.update(learn_asked_instead=9, exam_blocked_unknown=2)
    for table in tables.values():
        table.loc[:4, "fraud"] = True
    with pytest.raises(SystemExit) as error:
        quality.check(night)
    assert error.value.code == 1
    assert capsys.readouterr().out.splitlines() == [
        "learn: Asked instead of blocking 9 times, expected about 20.",
        "learn: 2026-09-01: fraud share is 5.00%, outside 0.2% to 4%.",
        "exam: 2 payments were blocked without sampling, more than 5% of 34 weighted frauds.",
        "exam: 2026-11-01: fraud share is 5.00%, outside 0.2% to 4%.",
    ]

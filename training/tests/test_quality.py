from datetime import date, datetime, timedelta

import pandas as pd
import pytest

import files
import quality
from split import VIETNAM, split_for

START = datetime(2026, 11, 1, tzinfo=VIETNAM)
END = START + timedelta(days=5)


def payments(start: datetime = START, end: datetime = END) -> pd.DataFrame:
    days = pd.date_range(start, end, inclusive="left").tz_convert("UTC")
    return pd.DataFrame(
        {
            "payment_id": range(len(days) * 100),
            "paid_at": days.repeat(100),
            "payments_now": 1,
            "amount_now": 100,
            "amount": 100,
            "fraud": ([True] + [False] * 99) * len(days),
        }
    )


def test_days_start_at_vietnamese_midnight() -> None:
    assert quality.problems(payments(), START, END) == []


def test_all_problems_are_listed_together() -> None:
    table = payments().drop(index=[*range(100), *range(150, 200)])
    table.loc[200:299, "fraud"] = False
    table.loc[300, "payments_now"] = 0
    table.loc[400, "amount_now"] = 99
    issues = quality.problems(table, START, END)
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
    issues = "\n".join(quality.problems(table, START, END))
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


def test_a_broken_column_gives_one_sentence_for_a_day() -> None:
    issues = quality.problems(payments().assign(payments_now=0), START, END)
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
    quality.check(night)
    for table in tables.values():
        table.loc[:4, "fraud"] = True
    with pytest.raises(SystemExit) as error:
        quality.check(night)
    assert error.value.code == 1
    assert capsys.readouterr().out.splitlines() == [
        "learn: 2026-09-01: fraud share is 5.00%, outside 0.2% to 4%.",
        "exam: 2026-11-01: fraud share is 5.00%, outside 0.2% to 4%.",
    ]

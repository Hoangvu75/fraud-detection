import sys
from datetime import date, datetime

import pandas as pd
import pandera.pandas as pa

import files
from split import VIETNAM, split_for


def problems(table: pd.DataFrame, start: datetime, end: datetime) -> list[str]:
    issues: list[str] = []
    table = table.reset_index(drop=True)
    days = None
    if "paid_at" in table:
        table["paid_at"] = pd.to_datetime(
            table["paid_at"], utc=True, errors="coerce"
        ).dt.tz_convert(VIETNAM)
        days = table["paid_at"].dt.date
    positive = pa.Check.ge(1, error="must be at least 1")
    period = pa.Check.in_range(
        start,
        end,
        include_max=False,
        error=f"must be in [{start.date()}, {end.date()})",
    )
    total = pa.Check(
        lambda values: values >= table.loc[values.index, "amount"].fillna(0),
        error="must be at least amount",
    )
    schema = pa.DataFrameSchema(
        {
            "payment_id": pa.Column(unique=True),
            "paid_at": pa.Column(checks=period),
            "payments_now": pa.Column(checks=positive),
            "amount_now": pa.Column(checks=total if "amount" in table else None),
            "amount": pa.Column(checks=positive),
            "fraud": pa.Column(),
        },
        strict=True,
    )
    try:
        schema.validate(table, lazy=True)
    except pa.errors.SchemaErrors as errors:
        messages = {
            "column_in_schema": "unexpected column",
            "column_in_dataframe": "missing column",
            "not_nullable": "must not be null",
            "field_uniqueness": "must be unique",
        }
        cases = errors.failure_cases
        whole = f"{start.date()} to {end.date()}"
        for case in cases[cases["index"].isna()].itertuples():
            reason = messages.get(case.check, case.check)
            issues.append(f"{whole}: {reason} {case.failure_case}.")
        rows = cases[cases["index"].notna()]
        found = rows["index"].map(days) if days is not None else whole
        # One sentence for a day, because a broken column fails on every row
        for (day, column, rule), same in (
            rows.assign(day=pd.Series(found, index=rows.index).fillna(whole))
            .astype({"day": str})
            .groupby(["day", "column", "check"])
        ):
            issues.append(
                f"{day}: {column} {messages.get(rule, rule)}, wrong in {len(same)} rows, "
                f"for example {same['failure_case'].iloc[0]}."
            )

    if days is None:
        return issues
    period_days = pd.date_range(start, end, inclusive="left").date
    counts = days.value_counts().reindex(period_days)
    median = counts.median()
    shares = (
        table["fraud"].groupby(days).mean()
        if "fraud" in table
        else pd.Series(dtype=float)
    )
    for day, count in counts.items():
        if pd.isna(count):
            issues.append(f"{day}: missing day, 0 payments.")
        elif count < 0.8 * median:
            issues.append(
                f"{day}: only {count:.0f} payments, below 80% of the median ({median:g})."
            )
        share = shares.get(day, float("nan"))
        if pd.notna(share) and not 0.002 <= share <= 0.04:
            issues.append(f"{day}: fraud share is {share:.2%}, outside 0.2% to 4%.")
    return issues


def check(night: date) -> None:
    failed = False
    for name, start, end in split_for(night).periods():
        table = files.read_table(night, f"{name}/payments.parquet")
        for issue in problems(table, start, end):
            print(f"{name}: {issue}")
            failed = True
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    check(date.fromisoformat(sys.argv[1]))

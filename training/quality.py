import sys
from datetime import date, datetime

import pandas as pd
import pandera.pandas as pa

import files
from split import VIETNAM, split_for

# The first payments are on 2026-09-01, so the first seven days have no 30-day past yet.
HABITS_FROM = date(2026, 9, 8)
MISSING_USUAL = 0.2


def problems(
    table: pd.DataFrame,
    start: datetime,
    end: datetime,
    *,
    expected: float,
    asked_instead: int,
    blocked_unknown: int,
) -> list[str]:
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
            "times_usual": pa.Column(
                nullable=True, checks=pa.Check.gt(0, error="must be greater than 0")
            ),
            "known_shop": pa.Column(
                checks=pa.Check.isin([0, 1], error="must be 0 or 1")
            ),
            "fraud": pa.Column(),
            "weight": pa.Column(
                checks=[
                    pa.Check(
                        pd.api.types.is_integer_dtype, error="weight must be an integer"
                    ),
                    positive,
                ]
            ),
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

    if expected >= 20 and not expected / 2 <= asked_instead <= 2 * expected:
        issues.append(
            f"Asked instead of blocking {asked_instead} times, expected about {expected:g}."
        )
    shares = pd.Series(dtype=float)
    if (
        "fraud" in table
        and "weight" in table
        and pd.api.types.is_integer_dtype(table["weight"])
    ):
        weights = table["weight"]
        frauds = weights.where(table["fraud"], 0)
        total_frauds = int(frauds.sum())
        if blocked_unknown > 0.05 * total_frauds:
            issues.append(
                f"{blocked_unknown} payments were blocked without sampling, "
                f"more than 5% of {total_frauds} weighted frauds."
            )
        if days is not None:
            shares = frauds.groupby(days).sum() / weights.groupby(days).sum()

    if days is None:
        return issues
    period_days = pd.date_range(start, end, inclusive="left").date
    counts = days.value_counts().reindex(period_days)
    median = counts.median()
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
        if day >= HABITS_FROM and "times_usual" in table:
            on_day = days == day
            if on_day.any():
                missing = float(table.loc[on_day, "times_usual"].isna().mean())
                if missing > MISSING_USUAL:
                    issues.append(
                        f"{day}: {missing:.2%} of payments have no times_usual, "
                        "so the nightly job did not run."
                    )
    return issues


def check(night: date) -> None:
    failed = False
    gathered = files.read_json(night, "gathered.json")
    for name, start, end in split_for(night).periods():
        table = files.read_table(night, f"{name}/payments.parquet")
        for issue in problems(
            table,
            start,
            end,
            expected=gathered[f"{name}_expected_asked_instead"],
            asked_instead=gathered[f"{name}_asked_instead"],
            blocked_unknown=gathered[f"{name}_blocked_unknown"],
        ):
            print(f"{name}: {issue}")
            failed = True
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    check(date.fromisoformat(sys.argv[1]))

import os
import sys
from datetime import date, timedelta
from math import sqrt
from pathlib import Path

import mlflow
import pandas as pd

import files
from answers import latest_by_payment
from lake import Lake
from split import VIETNAM, midnight

HISTORY = timedelta(days=60)
# In seven simulated months both bells caught both waves within about ten days with at most one false alarm, even with the computer off at night.
MIN_DECIDED = 1_000
EARLY_DAYS = 10
WEEK = 7
USUAL_DAYS = 28
MIN_EARLIER = 14
STANDARD_ERRORS = 3
BELLS = {
    "not_me": "Cardholders saying 'not me'",
    "early_complaints": "Complaints within ten days",
}


def vietnam_day(times: pd.Series) -> pd.Series:
    local = pd.to_datetime(times, utc=True).dt.tz_convert(VIETNAM)
    return local.dt.tz_localize(None).dt.normalize()


def rates(
    decisions: pd.DataFrame,
    confirmations: pd.DataFrame,
    complaints: pd.DataFrame,
    first: date,
    last: date,
) -> pd.DataFrame:
    days = pd.date_range(first, last)
    cutoff = midnight(last + timedelta(days=1))
    latest = latest_by_payment(
        decisions[pd.to_datetime(decisions["decided_at"], utc=True) < cutoff],
        "decided_at",
    )
    replies = latest_by_payment(
        confirmations[pd.to_datetime(confirmations["answered_at"], utc=True) < cutoff],
        "answered_at",
    )
    day = vietnam_day(latest["decided_at"])
    decided = day.value_counts().reindex(days, fill_value=0)
    asked = day[latest["answer"] == "ask"]
    denied = replies["confirmed"].reindex(asked.index).eq(False)
    not_me = asked[denied].value_counts().reindex(days, fill_value=0)

    reported = vietnam_day(complaints["reported_at"])
    age = reported - complaints["payment_id"].map(day)
    early = reported[age.dt.days.between(0, EARLY_DAYS)]
    counts = early.value_counts().reindex(days, fill_value=0)
    # Only zeros after the first decision represent days we could have observed.
    average = decided.where(decided.cumsum() > 0).rolling(EARLY_DAYS + 1).mean()
    enough = decided >= MIN_DECIDED
    return pd.DataFrame(
        {
            "decided": decided,
            "not_me": 1_000 * not_me / decided.where(enough),
            "early_complaints": 1_000 * counts / average.where(enough),
        }
    )


def bells(rate: pd.Series) -> pd.DataFrame:
    values = rate.dropna()
    week = values.rolling(WEEK).mean()
    earlier = values.shift(WEEK).rolling(USUAL_DAYS, min_periods=MIN_EARLIER)
    usual = earlier.mean()
    limit = usual + STANDARD_ERRORS * earlier.std(ddof=1) / sqrt(WEEK)
    ring = (week > limit).astype("boolean").where(limit.notna())
    return pd.DataFrame(
        {"week": week, "usual": usual, "limit": limit, "ring": ring}
    ).reindex(rate.index)


def page(table: pd.DataFrame) -> str:
    daily = table.assign(day=table.index.astype(str))
    for name in BELLS:
        daily = daily.join(bells(table[name]).add_prefix(f"{name}_"))
    html = Path(__file__).with_name("watch.html").read_text()
    return html.replace("__DATA__", daily.to_json(orient="records"))


def summary(rate: pd.Series) -> dict[str, str | float | None]:
    last = bells(rate).assign(rate=rate).iloc[-1]
    return {
        "day": rate.index[-1].date().isoformat(),
        "days": int(rate.count()),
        **{
            str(key): None if pd.isna(value) else value
            for key, value in last.to_dict().items()
        },
    }


def watch(night: date) -> None:
    first = night - HISTORY
    as_of = midnight(night)
    lake = Lake()
    table = rates(
        lake.decisions_between(midnight(first), as_of),
        lake.confirmations_before(as_of),
        lake.complaints_before(as_of),
        first,
        night - timedelta(days=1),
    )
    results = {name: summary(table[name]) for name in BELLS}
    mlflow.set_tracking_uri(os.environ["MLFLOW_TRACKING_URI"])
    mlflow.set_experiment("watch")
    with mlflow.start_run(
        run_name=f"night {night}", tags={"kind": "watch", "night": str(night)}
    ):
        mlflow.log_metrics(
            {
                f"{name}_{key}": float(value)
                for name, result in results.items()
                for key, value in result.items()
                if isinstance(value, (int, float))
            }
        )
        mlflow.log_text(page(table), "watch.html")
    files.write_json(night, "watch.json", results)
    for name, result in results.items():
        status = "not enough data to compare"
        if result["ring"] is not None:
            state = "ringing" if result["ring"] else "normal"
            status = f"{state}, {result['week']:.2f} per 1,000 versus the usual {result['usual']:.2f}"
        print(f"{result['day']} {BELLS[name]}: {status}.")


if __name__ == "__main__":
    watch(date.fromisoformat(sys.argv[1]))

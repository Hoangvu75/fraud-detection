import sys
from datetime import UTC, date, datetime, timedelta

import pandas as pd
from card_now import open_store
from pyarrow import compute
from pyiceberg.table import Table

from lake import HABITS, habits_table, known_nights, open_catalog, write_habits
from split import VIETNAM, midnight

# The day after the first payments.
FIRST = date(2026, 9, 2)
WINDOW = timedelta(days=30)


def today() -> date:
    return datetime.now(VIETNAM).date()


def now() -> datetime:
    return datetime.now(UTC)


def by_day(payments: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Sums and visited shops for each card and day, so that 122 nights do not add up every payment again."""
    days = payments.assign(day=payments["paid_at"].dt.tz_convert(VIETNAM).dt.date)
    sums = days.groupby(["day", "card_id"], as_index=False).agg(
        payments_30d=("amount", "size"), amount_30d=("amount", "sum")
    )
    visits = days[["day", "card_id", "shop_id"]].drop_duplicates()
    return sums, visits


def combine(sums: pd.DataFrame, visits: pd.DataFrame, day: date) -> pd.DataFrame:
    def window(rows: pd.DataFrame) -> pd.DataFrame:
        return rows[(rows["day"] >= day - WINDOW) & (rows["day"] < day)]

    totals = window(sums).groupby("card_id")[["payments_30d", "amount_30d"]].sum()
    shops = (
        window(visits)
        .drop_duplicates(["card_id", "shop_id"])
        .sort_values("shop_id")
        .groupby("card_id")["shop_id"]
        .agg(list)
    )
    return totals.assign(shops_30d=shops).reset_index()


def habits(payments: pd.DataFrame, day: date) -> pd.DataFrame:
    return combine(*by_day(payments), day)


def known_at(day: date) -> datetime:
    if day == today():
        return now()
    # Learning must see a payment at 00:10 with the habits of the day before, as the API did.
    return midnight(day) + timedelta(minutes=30)


def require_today(payments: Table) -> None:
    # Flink writes every five minutes, so the last payments of yesterday may not be there yet.
    times = payments.scan(selected_fields=("paid_at",)).to_arrow()["paid_at"]
    last: datetime = compute.max(times).as_py()
    if last < midnight(today()):
        raise RuntimeError(
            f"The lake knows payments only until {last.astimezone(VIETNAM):%Y-%m-%d %H:%M}."
        )


def count(night: date) -> None:
    catalog = open_catalog()
    payments = catalog.load_table("fraud.payments")
    if night == today():
        require_today(payments)
    table = habits_table(catalog)
    # Counting a night again would also move its known_at, and learning would see it too late.
    there = known_nights(table)
    every = pd.date_range(FIRST, night).date
    missing = [day for day in every if day not in there]
    if not missing:
        print(f"Every night until {night} is there.")
        return
    start, end = midnight(missing[0] - WINDOW), midnight(missing[-1])
    sums, visits = by_day(
        payments.scan(
            f"paid_at >= '{start.isoformat()}' and paid_at < '{end.isoformat()}'",
            selected_fields=("card_id", "shop_id", "amount", "paid_at"),
        ).to_pandas()
    )
    rows = pd.concat(
        [
            combine(sums, visits, day).assign(day=day, known_at=known_at(day))
            for day in missing
        ]
    )
    write_habits(table, rows, missing)
    print(
        f"{len(missing)} nights, {len(rows)} rows, newest known at "
        f"{rows['known_at'].max().astimezone(VIETNAM):%Y-%m-%d %H:%M}."
    )


def copy(night: date) -> None:
    nights = known_nights(open_catalog().load_table(HABITS))
    if night not in nights:
        raise RuntimeError(f"{night} is not in {HABITS}.")
    newest = max(nights)
    if newest > night:
        print(f"Nothing to copy: {HABITS} already holds {newest}.")
        return
    moment = nights[night]
    open_store().materialize(moment, moment, feature_views=["card_30d"])


if __name__ == "__main__":
    command = sys.argv[1]
    night = date.fromisoformat(sys.argv[2])
    if command == "count":
        count(night)
    elif command == "copy":
        copy(night)
    else:
        raise SystemExit("usage: habits.py count|copy NIGHT")

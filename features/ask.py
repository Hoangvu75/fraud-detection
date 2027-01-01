import sys
from collections.abc import Sized
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
from feast import FeatureStore


def missing_number(value: float | None) -> bool:
    return value is None or bool(pd.isna(value))


def shop_count(shops_30d: object) -> int:
    if shops_30d is None:
        return 0
    try:
        if bool(pd.isna(shops_30d)):
            return 0
    except (ValueError, TypeError):
        pass
    if isinstance(shops_30d, Sized):
        return len(shops_30d)
    return 0


def show(
    when: str,
    payments: float | None,
    amount: float | None,
    payments_30d: float | None,
    amount_30d: float | None,
    shops_30d: object,
    place: str,
) -> None:
    if (
        payments is None
        or amount is None
        or missing_number(payments)
        or missing_number(amount)
    ):
        missing = "nothing known: no payment in the hour before"
        if place == "DynamoDB":
            missing = "unknown card"
        hour = missing
    else:
        hour = f"payments_1h {int(payments):<2}   amount_1h {int(amount):,}"
    if (
        payments_30d is None
        or amount_30d is None
        or missing_number(payments_30d)
        or missing_number(amount_30d)
        or int(payments_30d) == 0
    ):
        habits = "no habits"
    else:
        average = int(amount_30d) / int(payments_30d)
        habits = f"average {average:,.0f}   shops {shop_count(shops_30d)}"
    print(f"{when:<16}   {hour}   {habits}   ({place})")


def main() -> None:
    if len(sys.argv) < 2:
        sys.exit("usage: ask.py CARD_ID [TIME ...]")
    store = FeatureStore(repo_path=str(Path(__file__).resolve().parent))
    features = [
        "card_1h:payments_1h",
        "card_1h:amount_1h",
        "card_30d:payments_30d",
        "card_30d:amount_30d",
        "card_30d:shops_30d",
    ]
    if len(sys.argv) == 2:
        row = store.get_online_features(
            features=features, entity_rows=[{"card_id": sys.argv[1]}]
        ).to_dict()
        show(
            "newest",
            row["payments_1h"][0],
            row["amount_1h"][0],
            row["payments_30d"][0],
            row["amount_30d"][0],
            row["shops_30d"][0],
            "DynamoDB",
        )
        return
    vn = ZoneInfo("Asia/Ho_Chi_Minh")
    stamps = [
        datetime.strptime(t, "%Y-%m-%d %H:%M").replace(tzinfo=vn).astimezone(UTC)
        for t in sys.argv[2:]
    ]
    frame = pd.DataFrame({"card_id": sys.argv[1], "event_timestamp": stamps})
    table = store.get_historical_features(features=features, entity_df=frame).to_df()
    found = {
        stamp: (payments, amount, payments_30d, amount_30d, shops)
        for stamp, payments, amount, payments_30d, amount_30d, shops in zip(
            table.event_timestamp,
            table.payments_1h,
            table.amount_1h,
            table.payments_30d,
            table.amount_30d,
            table.shops_30d,
            strict=True,
        )
    }
    for label, stamp in zip(sys.argv[2:], stamps, strict=True):
        payments, amount, payments_30d, amount_30d, shops = found[pd.Timestamp(stamp)]
        show(label, payments, amount, payments_30d, amount_30d, shops, "S3")


if __name__ == "__main__":
    main()

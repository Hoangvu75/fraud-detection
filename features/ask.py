import sys
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
from feast import FeatureStore


def show(when: str, payments: float | None, amount: float | None, place: str) -> None:
    if payments is None or amount is None or bool(pd.isna(payments)):
        missing = "nothing known: no payment in the hour before"
        if place == "DynamoDB":
            missing = "unknown card"
        print(f"{when:<16}   {missing}   ({place})")
        return
    print(
        f"{when:<16}   payments_1h {int(payments):<2}   amount_1h {int(amount):,}   ({place})"
    )


def main() -> None:
    if len(sys.argv) < 2:
        sys.exit("usage: ask.py CARD_ID [TIME ...]")
    store = FeatureStore(repo_path=str(Path(__file__).resolve().parent))
    features = ["card_1h:payments_1h", "card_1h:amount_1h"]
    if len(sys.argv) == 2:
        row = store.get_online_features(
            features=features, entity_rows=[{"card_id": sys.argv[1]}]
        ).to_dict()
        show("newest", row["payments_1h"][0], row["amount_1h"][0], "DynamoDB")
        return
    vn = ZoneInfo("Asia/Ho_Chi_Minh")
    stamps = [
        datetime.strptime(t, "%Y-%m-%d %H:%M").replace(tzinfo=vn).astimezone(UTC)
        for t in sys.argv[2:]
    ]
    frame = pd.DataFrame({"card_id": sys.argv[1], "event_timestamp": stamps})
    table = store.get_historical_features(features=features, entity_df=frame).to_df()
    found = dict(zip(table.event_timestamp, zip(table.payments_1h, table.amount_1h)))
    for label, stamp in zip(sys.argv[2:], stamps, strict=True):
        payments, amount = found[pd.Timestamp(stamp)]
        show(label, payments, amount, "S3")


if __name__ == "__main__":
    main()

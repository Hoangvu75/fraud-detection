import os
import sys
import warnings
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import ibis
import pandas as pd
from feast import FeatureStore

warnings.filterwarnings("ignore", category=DeprecationWarning, module="ibis")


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
    # Feast 0.69 ignores s3_endpoint_override here, so DuckDB would call the real AWS.
    host = os.environ["AWS_ENDPOINT_URL"].split("://", 1)[1]
    ibis.get_backend().raw_sql("INSTALL httpfs; LOAD httpfs")
    ibis.get_backend().raw_sql(
        "CREATE SECRET (TYPE s3, "
        f"KEY_ID '{os.environ['AWS_ACCESS_KEY_ID']}', SECRET '{os.environ['AWS_SECRET_ACCESS_KEY']}', "
        f"REGION '{os.environ['AWS_REGION']}', ENDPOINT '{host}', URL_STYLE 'path', USE_SSL false)"
    )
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

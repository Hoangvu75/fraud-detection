import os
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pandas as pd
from feast import FeatureStore

from definitions import card_1h

# A payment is counted and stored about 9 seconds after it happens. Looking 10 seconds back
# shows the past as the store showed it then.
STORE_DELAY = timedelta(seconds=10)
VIEWS = ["card_1h:payments_1h", "card_1h:amount_1h"]


@dataclass(frozen=True)
class Stored:
    payments_1h: int | None
    amount_1h: int | None
    counted_at: datetime | None
    expired: bool


def open_store() -> FeatureStore:
    # The Iceberg library reads only this variable, already on import. Without it, it asks the real AWS.
    if "PYICEBERG_CATALOG__FRAUD__S3__ENDPOINT" not in os.environ:
        raise RuntimeError("PYICEBERG_CATALOG__FRAUD__S3__ENDPOINT is missing")
    return FeatureStore(repo_path=str(Path(__file__).resolve().parent))


def with_this_payment(stored: pd.DataFrame, amount: pd.Series | int) -> pd.DataFrame:
    """The one definition of what a model sees. The store does not know this payment yet."""
    before = stored[["payments_1h", "amount_1h"]].apply(pd.to_numeric).fillna(0)
    return pd.DataFrame(
        {
            "payments_now": before["payments_1h"] + 1,
            "amount_now": before["amount_1h"] + amount,
            "amount": amount,
        },
        index=stored.index,
    ).astype("int64")


def for_learning(store: FeatureStore, payments: pd.DataFrame) -> pd.DataFrame:
    asked = payments.loc[:, ["payment_id", "card_id"]].copy()
    asked["event_timestamp"] = payments["paid_at"] - STORE_DELAY
    found = store.get_historical_features(entity_df=asked, features=VIEWS).to_df()
    ids = found["payment_id"]
    if (
        not ids.is_unique
        or len(found) != len(payments)
        or set(ids) != set(payments["payment_id"])
    ):
        raise ValueError("every payment must have exactly one count")
    stored = (
        payments.loc[:, ["payment_id"]]
        .merge(
            found.loc[:, ["payment_id", "payments_1h", "amount_1h"]],
            on="payment_id",
            how="left",
        )
        .set_axis(payments.index)
    )
    return with_this_payment(stored, payments["amount"])


def look_up(store: Any, card_id: str, paid_at: datetime) -> Stored:
    row: dict[str, Any] = store.get_online_features(
        features=VIEWS, entity_rows=[{"card_id": card_id}]
    ).to_dict(include_event_timestamps=True)
    payments_1h = row["payments_1h"][0]
    amount_1h = row["amount_1h"][0]
    seen_at = row["payments_1h__ts"][0]
    if payments_1h is None or amount_1h is None or seen_at is None:
        return Stored(None, None, None, False)
    ttl = card_1h.ttl
    if ttl is None:
        raise RuntimeError("card_1h has no ttl")
    looked_at = (paid_at - STORE_DELAY).timestamp()
    # Feast still returns an expired count here, but leaves it out of the history used for learning
    expired = looked_at - float(seen_at) > ttl.total_seconds()
    counted_at = datetime.fromtimestamp(float(seen_at), tz=UTC)
    return Stored(int(payments_1h), int(amount_1h), counted_at, expired)


def numbers(stored: Stored, amount: int) -> pd.DataFrame:
    missing = stored.expired or stored.payments_1h is None or stored.amount_1h is None
    frame = pd.DataFrame(
        {
            "payments_1h": [None if missing else stored.payments_1h],
            "amount_1h": [None if missing else stored.amount_1h],
        }
    )
    return with_this_payment(frame, amount)

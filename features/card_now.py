import os
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pandas as pd
from feast import FeatureStore, FeatureView

from definitions import card_1h, card_30d

# A payment is counted and stored about 9 seconds after it happens. Looking 10 seconds back
# shows the past as the store showed it then.
STORE_DELAY = timedelta(seconds=10)
# The join of Feast with the lists of shops needs 1.8 GB for 345,000 payments while the pod has 2 GB.
PIECE = 100_000
VIEWS = [
    "card_1h:payments_1h",
    "card_1h:amount_1h",
    "card_30d:payments_30d",
    "card_30d:amount_30d",
    "card_30d:shops_30d",
]


@dataclass(frozen=True)
class Stored:
    payments_1h: int | None
    amount_1h: int | None
    counted_at: datetime | None
    expired: bool
    payments_30d: int | None
    amount_30d: int | None
    shops_30d: tuple[str, ...] | None
    habits_at: datetime | None


def open_store() -> FeatureStore:
    # The Iceberg library reads only this variable, already on import. Without it, it asks the real AWS.
    if "PYICEBERG_CATALOG__FRAUD__S3__ENDPOINT" not in os.environ:
        raise RuntimeError("PYICEBERG_CATALOG__FRAUD__S3__ENDPOINT is missing")
    return FeatureStore(repo_path=str(Path(__file__).resolve().parent))


def too_old(seen_at: float, paid_at: datetime, view: FeatureView) -> bool:
    ttl = view.ttl
    if ttl is None:
        raise RuntimeError(f"{view.name} has no ttl")
    looked_at = (paid_at - STORE_DELAY).timestamp()
    # Feast still returns an expired row here, but leaves it out of the history used for learning
    return looked_at - float(seen_at) > ttl.total_seconds()


def known_shop(shops: object, shop_id: str | None) -> int:
    # Feast gives an array or a list. A card without habits has None, or NaN after the join.
    return int(isinstance(shops, Iterable) and shop_id in shops)


def with_this_payment(
    stored: pd.DataFrame, amount: pd.Series | int, shop_id: pd.Series | str | None
) -> pd.DataFrame:
    """The one definition of what a model sees. The store does not know this payment yet."""
    before = stored[["payments_1h", "amount_1h"]].apply(pd.to_numeric).fillna(0)
    payments_30d = pd.to_numeric(stored["payments_30d"], errors="coerce")
    amount_30d = pd.to_numeric(stored["amount_30d"], errors="coerce")
    usual = amount_30d / payments_30d
    times_usual = (amount / usual).where(payments_30d.fillna(0) > 0)
    here = shop_id if isinstance(shop_id, pd.Series) else [shop_id] * len(stored)
    frame = pd.DataFrame(
        {
            "payments_now": before["payments_1h"] + 1,
            "amount_now": before["amount_1h"] + amount,
            "amount": amount,
            "times_usual": times_usual,
            "known_shop": list(map(known_shop, stored["shops_30d"], here)),
        },
        index=stored.index,
    )
    return frame.astype(
        {
            "payments_now": "int64",
            "amount_now": "int64",
            "amount": "int64",
            "times_usual": "float64",
            "known_shop": "int64",
        }
    )


def one_answer(found: pd.DataFrame, payments: pd.DataFrame) -> None:
    ids = found["payment_id"]
    if (
        not ids.is_unique
        or len(found) != len(payments)
        or set(ids) != set(payments["payment_id"])
    ):
        raise ValueError("every payment must have exactly one count")


def for_learning(store: FeatureStore, payments: pd.DataFrame) -> pd.DataFrame:
    # Only learning needs it, so the API does not load it.
    import ibis

    pieces: list[pd.DataFrame] = []
    for start in range(0, len(payments), PIECE):
        # Feast reads both tables again for each piece, and the DuckDB of ibis keeps every copy.
        ibis.set_backend(ibis.duckdb.connect())
        part = payments.iloc[start : start + PIECE]
        asked = part.loc[:, ["payment_id", "card_id"]].copy()
        asked["event_timestamp"] = part["paid_at"] - STORE_DELAY
        found = store.get_historical_features(entity_df=asked, features=VIEWS).to_df()
        one_answer(found, part)
        stored = (
            part.loc[:, ["payment_id"]]
            .merge(
                found[["payment_id", *(view.split(":")[1] for view in VIEWS)]],
                on="payment_id",
                how="left",
            )
            .set_axis(part.index)
        )
        pieces.append(with_this_payment(stored, part["amount"], part["shop_id"]))
    result = pd.concat(pieces)
    result.index = payments.index
    return result


def hour_counts(
    row: dict[str, Any], paid_at: datetime
) -> tuple[int | None, int | None, datetime | None, bool]:
    payments_1h = row["payments_1h"][0]
    amount_1h = row["amount_1h"][0]
    seen_at = row["payments_1h__ts"][0]
    if payments_1h is None or amount_1h is None or seen_at is None:
        return None, None, None, False
    counted_at = datetime.fromtimestamp(float(seen_at), tz=UTC)
    return (
        int(payments_1h),
        int(amount_1h),
        counted_at,
        too_old(float(seen_at), paid_at, card_1h),
    )


def habit_counts(
    row: dict[str, Any], paid_at: datetime
) -> tuple[int | None, int | None, tuple[str, ...] | None, datetime | None]:
    payments_30d = row["payments_30d"][0]
    amount_30d = row["amount_30d"][0]
    shops_30d = row["shops_30d"][0]
    seen_at = row["payments_30d__ts"][0]
    if (
        payments_30d is None
        or amount_30d is None
        or shops_30d is None
        or seen_at is None
        or too_old(float(seen_at), paid_at, card_30d)
    ):
        return None, None, None, None
    return (
        int(payments_30d),
        int(amount_30d),
        tuple(shops_30d),
        datetime.fromtimestamp(float(seen_at), tz=UTC),
    )


def look_up(store: Any, card_id: str, paid_at: datetime) -> Stored:
    row: dict[str, Any] = store.get_online_features(
        features=VIEWS, entity_rows=[{"card_id": card_id}]
    ).to_dict(include_event_timestamps=True)
    payments_1h, amount_1h, counted_at, expired = hour_counts(row, paid_at)
    payments_30d, amount_30d, shops_30d, habits_at = habit_counts(row, paid_at)
    return Stored(
        payments_1h,
        amount_1h,
        counted_at,
        expired,
        payments_30d,
        amount_30d,
        shops_30d,
        habits_at,
    )


def numbers(stored: Stored, amount: int, shop_id: str | None) -> pd.DataFrame:
    hour_missing = (
        stored.expired or stored.payments_1h is None or stored.amount_1h is None
    )
    frame = pd.DataFrame(
        {
            "payments_1h": [None if hour_missing else stored.payments_1h],
            "amount_1h": [None if hour_missing else stored.amount_1h],
            "payments_30d": [stored.payments_30d],
            "amount_30d": [stored.amount_30d],
            "shops_30d": [stored.shops_30d],
        }
    )
    return with_this_payment(frame, amount, shop_id)

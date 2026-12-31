from datetime import UTC, datetime, timedelta
from typing import Any

import pandas as pd
from card_now import STORE_DELAY, for_learning, look_up, numbers, with_this_payment
from definitions import card_1h

from learn import FEATURES


class History:
    def __init__(self, rows: pd.DataFrame) -> None:
        self.rows = rows
        self.asked: pd.DataFrame | None = None

    def get_historical_features(
        self, entity_df: pd.DataFrame, features: list[str]
    ) -> "History":
        self.asked = entity_df
        return self

    def to_df(self) -> pd.DataFrame:
        return self.rows


class Online:
    def __init__(self, row: dict[str, list[Any]]) -> None:
        self.row = row

    def to_dict(self, include_event_timestamps: bool = False) -> dict[str, list[Any]]:
        return self.row


class OnlineStore:
    def __init__(self, row: dict[str, list[Any]]) -> None:
        self.row = row

    def get_online_features(
        self, features: list[str], entity_rows: list[dict[str, str]]
    ) -> Online:
        return Online(self.row)


def test_missing_count_starts_from_zero() -> None:
    stored = pd.DataFrame(
        {"payments_1h": [pd.NA], "amount_1h": [pd.NA]},
        index=pd.Index([7]),
    )
    result = with_this_payment(stored, pd.Series([150_000], index=[7]))
    assert list(result.columns) == FEATURES
    assert result.index.tolist() == [7]
    assert result.loc[7, "payments_now"] == 1
    assert result.loc[7, "amount_now"] == 150_000
    assert result.loc[7, "amount"] == 150_000
    assert result.dtypes.tolist() == ["int64", "int64", "int64"]


def test_normal_count_adds_this_payment() -> None:
    stored = pd.DataFrame({"payments_1h": [3], "amount_1h": [400_000]})
    result = with_this_payment(stored, pd.Series([50_000]))
    assert result.loc[0, "payments_now"] == 4
    assert result.loc[0, "amount_now"] == 450_000
    assert result.loc[0, "amount"] == 50_000


def test_learning_matches_payment_id_not_row_order() -> None:
    paid_at = datetime(2026, 11, 1, 10, 0, tzinfo=UTC)
    payments = pd.DataFrame(
        {
            "payment_id": ["p2", "p1"],
            "card_id": ["c2", "c1"],
            "amount": [80_000, 20_000],
            "paid_at": [paid_at, paid_at],
        },
        index=pd.Index([11, 4]),
    )
    store = History(
        pd.DataFrame(
            {
                "payment_id": ["p1", "p2"],
                "payments_1h": [1, pd.NA],
                "amount_1h": [20_000, pd.NA],
            }
        )
    )
    result = for_learning(store, payments)  # type: ignore[arg-type]
    assert store.asked is not None
    assert list(store.asked["event_timestamp"]) == [
        paid_at - STORE_DELAY,
        paid_at - STORE_DELAY,
    ]
    assert result.index.tolist() == [11, 4]
    assert result["payments_now"].tolist() == [1, 2]
    assert result["amount_now"].tolist() == [80_000, 40_000]
    assert result["amount"].tolist() == [80_000, 20_000]


def test_look_up_keeps_a_fresh_count() -> None:
    paid_at = datetime(2026, 11, 1, 12, 0, tzinfo=UTC)
    seen = paid_at - STORE_DELAY - timedelta(minutes=10)
    store = OnlineStore(
        {
            "payments_1h": [2],
            "amount_1h": [300_000],
            "payments_1h__ts": [int(seen.timestamp())],
            "amount_1h__ts": [int(seen.timestamp())],
        }
    )
    found = look_up(store, "c1", paid_at)
    assert found.payments_1h == 2
    assert found.amount_1h == 300_000
    assert found.counted_at == seen
    assert found.expired is False
    result = numbers(found, 40_000)
    assert len(result) == 1
    assert result.loc[0, "payments_now"] == 3
    assert result.loc[0, "amount_now"] == 340_000
    assert result.loc[0, "amount"] == 40_000


def test_look_up_marks_a_count_older_than_an_hour() -> None:
    paid_at = datetime(2026, 11, 1, 12, 0, tzinfo=UTC)
    seen = paid_at - STORE_DELAY - card_1h.ttl - timedelta(seconds=1)
    store = OnlineStore(
        {
            "payments_1h": [9],
            "amount_1h": [900_000],
            "payments_1h__ts": [int(seen.timestamp())],
            "amount_1h__ts": [int(seen.timestamp())],
        }
    )
    found = look_up(store, "c1", paid_at)
    assert found.payments_1h == 9
    assert found.amount_1h == 900_000
    assert found.expired is True
    result = numbers(found, 40_000)
    assert result.loc[0, "payments_now"] == 1
    assert result.loc[0, "amount_now"] == 40_000


def test_look_up_unknown_card() -> None:
    paid_at = datetime(2026, 11, 1, 12, 0, tzinfo=UTC)
    store = OnlineStore(
        {
            "payments_1h": [None],
            "amount_1h": [None],
            "payments_1h__ts": [None],
            "amount_1h__ts": [None],
        }
    )
    found = look_up(store, "nobody", paid_at)
    assert found.payments_1h is None
    assert found.amount_1h is None
    assert found.counted_at is None
    assert found.expired is False
    result = numbers(found, 40_000)
    assert result.loc[0, "payments_now"] == 1
    assert result.loc[0, "amount_now"] == 40_000
    assert result.loc[0, "amount"] == 40_000


def test_features_are_the_served_columns() -> None:
    assert FEATURES == ["payments_now", "amount_now", "amount"]

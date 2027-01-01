from datetime import UTC, datetime, timedelta
from typing import Any

import numpy as np
import pandas as pd
import pytest
from card_now import (
    STORE_DELAY,
    for_learning,
    look_up,
    numbers,
    with_this_payment,
)
from definitions import card_1h, card_30d

from learn import FEATURES


class History:
    def __init__(self, rows: pd.DataFrame) -> None:
        self.rows = rows
        self.asked: list[pd.DataFrame] = []

    def get_historical_features(
        self, entity_df: pd.DataFrame, features: list[str]
    ) -> "History":
        self.asked.append(entity_df)
        return self

    def to_df(self) -> pd.DataFrame:
        ids = set(self.asked[-1]["payment_id"])
        return self.rows[self.rows["payment_id"].isin(ids)].copy()


class Online:
    def __init__(self, row: dict[str, list[Any]]) -> None:
        self.row = row

    def to_dict(self, include_event_timestamps: bool = False) -> dict[str, list[Any]]:
        return self.row


class OnlineStore:
    def __init__(self, row: dict[str, list[Any]]) -> None:
        self.row = row
        self.features: list[str] | None = None

    def get_online_features(
        self, features: list[str], entity_rows: list[dict[str, str]]
    ) -> Online:
        self.features = features
        return Online(self.row)


def stored_frame(**columns: object) -> pd.DataFrame:
    values = {
        "payments_1h": [pd.NA],
        "amount_1h": [pd.NA],
        "payments_30d": [pd.NA],
        "amount_30d": [pd.NA],
        "shops_30d": [None],
    }
    values.update(columns)
    return pd.DataFrame(values)


def test_missing_count_starts_from_zero() -> None:
    stored = stored_frame()
    stored.index = pd.Index([7])
    result = with_this_payment(
        stored, pd.Series([150_000], index=[7]), pd.Series(["s1"], index=[7])
    )
    assert list(result.columns) == FEATURES
    assert result.index.tolist() == [7]
    assert result.loc[7, "payments_now"] == 1
    assert result.loc[7, "amount_now"] == 150_000
    assert result.loc[7, "amount"] == 150_000
    assert pd.isna(result.loc[7, "times_usual"])
    assert result.loc[7, "known_shop"] == 0
    assert result.dtypes.tolist() == ["int64", "int64", "int64", "float64", "int64"]


def test_normal_count_adds_this_payment() -> None:
    stored = stored_frame(
        payments_1h=[3],
        amount_1h=[400_000],
        payments_30d=[4],
        amount_30d=[200_000],
        shops_30d=[np.array(["s1", "s2"])],
    )
    result = with_this_payment(stored, pd.Series([50_000]), pd.Series(["s2"]))
    assert result.loc[0, "payments_now"] == 4
    assert result.loc[0, "amount_now"] == 450_000
    assert result.loc[0, "amount"] == 50_000
    assert result.loc[0, "times_usual"] == 1.0
    assert result.loc[0, "known_shop"] == 1


def test_zero_payments_leave_times_usual_missing() -> None:
    stored = stored_frame(payments_30d=[0], amount_30d=[0], shops_30d=[("s1",)])
    result = with_this_payment(stored, 10_000, "s1")
    assert pd.isna(result.loc[0, "times_usual"])
    assert result.loc[0, "known_shop"] == 1


def test_learning_matches_payment_id_not_row_order() -> None:
    paid_at = datetime(2026, 11, 1, 10, 0, tzinfo=UTC)
    payments = pd.DataFrame(
        {
            "payment_id": ["p2", "p1"],
            "card_id": ["c2", "c1"],
            "shop_id": ["s2", "s1"],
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
                "payments_30d": [2, pd.NA],
                "amount_30d": [40_000, pd.NA],
                "shops_30d": [np.array(["s1"]), None],
            }
        )
    )
    result = for_learning(store, payments)
    assert store.asked
    assert list(store.asked[0]["event_timestamp"]) == [
        paid_at - STORE_DELAY,
        paid_at - STORE_DELAY,
    ]
    assert result.index.tolist() == [11, 4]
    assert result["payments_now"].tolist() == [1, 2]
    assert result["amount_now"].tolist() == [80_000, 40_000]
    assert result["amount"].tolist() == [80_000, 20_000]
    assert pd.isna(result.loc[11, "times_usual"])
    assert result.loc[4, "times_usual"] == 1.0
    assert result["known_shop"].tolist() == [0, 1]


def test_learning_in_pieces_keeps_order(monkeypatch: pytest.MonkeyPatch) -> None:
    paid_at = datetime(2026, 11, 1, 10, 0, tzinfo=UTC)
    payments = pd.DataFrame(
        {
            "payment_id": ["p3", "p1", "p2"],
            "card_id": ["c3", "c1", "c2"],
            "shop_id": ["s3", "s1", "s2"],
            "amount": [30_000, 10_000, 20_000],
            "paid_at": [paid_at, paid_at, paid_at],
        },
        index=pd.Index([9, 2, 5]),
    )
    rows = pd.DataFrame(
        {
            "payment_id": ["p1", "p2", "p3"],
            "payments_1h": [1, 2, 3],
            "amount_1h": [10_000, 20_000, 30_000],
            "payments_30d": [1, 2, 3],
            "amount_30d": [10_000, 40_000, 90_000],
            "shops_30d": [np.array(["s1"]), np.array(["s9"]), np.array(["s3"])],
        }
    )
    whole = for_learning(History(rows), payments)
    monkeypatch.setattr("card_now.PIECE", 1)
    pieces = for_learning(History(rows), payments)
    pd.testing.assert_frame_equal(whole, pieces)
    assert pieces.index.tolist() == [9, 2, 5]
    assert pieces["amount"].tolist() == [30_000, 10_000, 20_000]


def online_row(
    seen: datetime,
    habits: datetime | None,
    payments_30d: int | None = 4,
    shops: list[str] | None = None,
) -> dict[str, list[Any]]:
    stamp = None if habits is None else int(habits.timestamp())
    return {
        "payments_1h": [2],
        "amount_1h": [300_000],
        "payments_1h__ts": [int(seen.timestamp())],
        "amount_1h__ts": [int(seen.timestamp())],
        "payments_30d": [payments_30d],
        "amount_30d": [None if payments_30d is None else 200_000],
        "shops_30d": [None if shops is None else shops],
        "payments_30d__ts": [stamp],
        "amount_30d__ts": [stamp],
        "shops_30d__ts": [stamp],
    }


def test_look_up_keeps_a_fresh_count() -> None:
    paid_at = datetime(2026, 11, 1, 12, 0, tzinfo=UTC)
    seen = paid_at - STORE_DELAY - timedelta(minutes=10)
    store = OnlineStore(online_row(seen, seen, shops=["s1", "s2"]))
    found = look_up(store, "c1", paid_at)
    assert store.features is not None
    assert "card_30d:shops_30d" in store.features
    assert found.payments_1h == 2
    assert found.amount_1h == 300_000
    assert found.counted_at == seen
    assert found.expired is False
    assert found.payments_30d == 4
    assert found.shops_30d == ("s1", "s2")
    assert found.habits_at == seen
    result = numbers(found, 40_000, "s2")
    assert len(result) == 1
    assert result.loc[0, "payments_now"] == 3
    assert result.loc[0, "amount_now"] == 340_000
    assert result.loc[0, "amount"] == 40_000
    assert result.loc[0, "times_usual"] == 0.8
    assert result.loc[0, "known_shop"] == 1


def test_look_up_marks_a_count_older_than_an_hour() -> None:
    paid_at = datetime(2026, 11, 1, 12, 0, tzinfo=UTC)
    seen = paid_at - STORE_DELAY - card_1h.ttl - timedelta(seconds=1)
    habits = paid_at - STORE_DELAY - timedelta(days=1)
    store = OnlineStore(online_row(seen, habits, shops=["s1"]))
    found = look_up(store, "c1", paid_at)
    assert found.payments_1h == 2
    assert found.expired is True
    result = numbers(found, 40_000, "s1")
    assert result.loc[0, "payments_now"] == 1
    assert result.loc[0, "amount_now"] == 40_000
    assert result.loc[0, "times_usual"] == 0.8
    assert result.loc[0, "known_shop"] == 1


def test_expired_habits_count_as_missing() -> None:
    paid_at = datetime(2026, 11, 1, 12, 0, tzinfo=UTC)
    seen = paid_at - STORE_DELAY - timedelta(minutes=10)
    habits = paid_at - STORE_DELAY - card_30d.ttl - timedelta(seconds=1)
    store = OnlineStore(online_row(seen, habits, shops=["s1"]))
    found = look_up(store, "c1", paid_at)
    assert found.expired is False
    assert found.payments_30d is None
    assert found.amount_30d is None
    assert found.shops_30d is None
    assert found.habits_at is None
    result = numbers(found, 40_000, "s1")
    assert pd.isna(result.loc[0, "times_usual"])
    assert result.loc[0, "known_shop"] == 0


def test_look_up_unknown_card() -> None:
    paid_at = datetime(2026, 11, 1, 12, 0, tzinfo=UTC)
    store = OnlineStore(
        {
            "payments_1h": [None],
            "amount_1h": [None],
            "payments_1h__ts": [None],
            "amount_1h__ts": [None],
            "payments_30d": [None],
            "amount_30d": [None],
            "shops_30d": [None],
            "payments_30d__ts": [None],
            "amount_30d__ts": [None],
            "shops_30d__ts": [None],
        }
    )
    found = look_up(store, "nobody", paid_at)
    assert found.payments_1h is None
    assert found.amount_1h is None
    assert found.counted_at is None
    assert found.expired is False
    assert found.payments_30d is None
    result = numbers(found, 40_000, None)
    assert result.loc[0, "payments_now"] == 1
    assert result.loc[0, "amount_now"] == 40_000
    assert result.loc[0, "amount"] == 40_000
    assert pd.isna(result.loc[0, "times_usual"])
    assert result.loc[0, "known_shop"] == 0


def test_learning_and_answering_agree() -> None:
    paid_at = datetime(2026, 11, 1, 12, 0, tzinfo=UTC)
    seen = paid_at - STORE_DELAY - timedelta(minutes=10)
    stored = stored_frame(
        payments_1h=[2],
        amount_1h=[300_000],
        payments_30d=[4],
        amount_30d=[200_000],
        shops_30d=[np.array(["s1", "s2"])],
    )
    learned = with_this_payment(stored, 50_000, "s2")
    answered = numbers(
        look_up(OnlineStore(online_row(seen, seen, shops=["s1", "s2"])), "c1", paid_at),
        50_000,
        "s2",
    )
    pd.testing.assert_series_equal(
        learned.loc[0, FEATURES], answered.loc[0, FEATURES], check_names=False
    )


def test_features_are_the_served_columns() -> None:
    assert FEATURES == [
        "payments_now",
        "amount_now",
        "amount",
        "times_usual",
        "known_shop",
    ]

from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from unittest.mock import Mock

import pandas as pd
import pyarrow as pa
import pytest
from pyiceberg.catalog import Catalog, load_catalog
from pyiceberg.schema import Schema
from pyiceberg.table import Table
from pyiceberg.types import LongType, NestedField, StringType, TimestamptzType

import habits
from lake import habits_table
from split import VIETNAM, midnight

PAYMENTS = Schema(
    NestedField(1, "card_id", StringType(), required=False),
    NestedField(2, "shop_id", StringType(), required=False),
    NestedField(3, "amount", LongType(), required=False),
    NestedField(4, "paid_at", TimestamptzType(), required=False),
)
PAYMENT_ARROW = pa.schema(
    [
        pa.field("card_id", pa.string()),
        pa.field("shop_id", pa.string()),
        pa.field("amount", pa.int64()),
        pa.field("paid_at", pa.timestamp("us", tz="UTC")),
    ]
)


def catalog_at(folder: Path) -> Catalog:
    catalog = load_catalog(
        "habits",
        type="in-memory",
        warehouse=folder.as_uri(),
    )
    catalog.create_namespace("fraud")
    return catalog


def write_payments(catalog: Catalog, rows: pd.DataFrame) -> None:
    table = catalog.create_table("fraud.payments", PAYMENTS)
    table.append(pa.Table.from_pandas(rows, schema=PAYMENT_ARROW, preserve_index=False))


def read_habits(table: Table) -> pd.DataFrame:
    return table.scan().to_pandas()


def payment(
    card_id: str, shop_id: str, amount: int, paid_at: datetime
) -> dict[str, object]:
    return {
        "card_id": card_id,
        "shop_id": shop_id,
        "amount": amount,
        "paid_at": paid_at,
    }


def frame(rows: list[dict[str, object]]) -> pd.DataFrame:
    table = pd.DataFrame(rows)
    table["paid_at"] = pd.to_datetime(table["paid_at"], utc=True)
    return table


def test_window_uses_vietnam_days_and_ignores_the_rest() -> None:
    day = date(2026, 10, 5)
    rows = frame(
        [
            payment("c1", "s2", 10, midnight(day) - timedelta(minutes=1)),
            payment("c1", "s1", 20, midnight(day) + timedelta(minutes=1)),
            payment("c1", "s3", 40, midnight(day - timedelta(days=30))),
            payment(
                "c1",
                "s4",
                80,
                midnight(day - timedelta(days=30)) - timedelta(minutes=1),
            ),
            payment("c2", "s1", 5, midnight(day - timedelta(days=1))),
        ]
    )
    found = habits.habits(rows, day).set_index("card_id")
    assert found.loc["c1", "payments_30d"] == 2
    assert found.loc["c1", "amount_30d"] == 50
    assert found.loc["c1", "shops_30d"] == ["s2", "s3"]
    assert found.loc["c2", "payments_30d"] == 1
    assert "c1" in found.index


def test_shops_are_sorted_without_repeats() -> None:
    day = date(2026, 9, 10)
    rows = frame(
        [
            payment("c1", "s9", 1, midnight(day - timedelta(days=1))),
            payment("c1", "s2", 1, midnight(day - timedelta(days=2))),
            payment("c1", "s9", 1, midnight(day - timedelta(days=3))),
        ]
    )
    found = habits.habits(rows, day)
    assert found.loc[0, "shops_30d"] == ["s2", "s9"]


def test_count_heals_missing_nights_and_does_not_double(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    catalog = catalog_at(tmp_path)
    start = date(2026, 9, 1)
    rows = []
    for offset in range(8):
        day = start + timedelta(days=offset)
        rows.append(payment("c1", "s1", 100, midnight(day) + timedelta(hours=12)))
        rows.append(payment("c2", "s2", 50, midnight(day) + timedelta(hours=13)))
    write_payments(catalog, frame(rows))
    monkeypatch.setattr(habits, "open_catalog", lambda: catalog)
    monkeypatch.setattr(habits, "today", lambda: date(2026, 9, 20))

    habits.count(date(2026, 9, 3))
    table = habits_table(catalog)
    first = read_habits(table)
    assert set(pd.to_datetime(first["day"]).dt.date) == {
        date(2026, 9, 2),
        date(2026, 9, 3),
    }
    kept = first.loc[pd.to_datetime(first["day"]).dt.date == date(2026, 9, 2)].copy()

    habits.count(date(2026, 9, 5))
    healed = read_habits(catalog.load_table("fraud.card_30d"))
    days = set(pd.to_datetime(healed["day"]).dt.date)
    assert days == {
        date(2026, 9, 2),
        date(2026, 9, 3),
        date(2026, 9, 4),
        date(2026, 9, 5),
    }
    again = healed.loc[pd.to_datetime(healed["day"]).dt.date == date(2026, 9, 2)]
    pd.testing.assert_frame_equal(
        kept.sort_values("card_id").reset_index(drop=True),
        again.sort_values("card_id").reset_index(drop=True),
        check_dtype=False,
    )

    habits.count(date(2026, 9, 5))
    second = read_habits(catalog.load_table("fraud.card_30d"))
    assert len(second) == len(healed)
    assert "nights" in capsys.readouterr().out


def test_today_needs_a_payment_from_today(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    catalog = catalog_at(tmp_path)
    write_payments(
        catalog,
        frame(
            [
                payment(
                    "c1",
                    "s1",
                    100,
                    midnight(date(2026, 9, 1)) + timedelta(hours=1),
                )
            ]
        ),
    )
    monkeypatch.setattr(habits, "open_catalog", lambda: catalog)
    monkeypatch.setattr(habits, "today", lambda: date(2026, 9, 2))
    with pytest.raises(RuntimeError, match="only until 2026-09-01 01:00"):
        habits.count(date(2026, 9, 2))


def test_a_second_count_keeps_when_today_was_known(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    catalog = catalog_at(tmp_path)
    write_payments(
        catalog,
        frame(
            [
                payment(
                    "c1", "s1", 100, midnight(date(2026, 9, 1)) + timedelta(hours=1)
                ),
                payment(
                    "c1", "s1", 100, midnight(date(2026, 9, 2)) + timedelta(hours=1)
                ),
            ]
        ),
    )
    monkeypatch.setattr(habits, "open_catalog", lambda: catalog)
    monkeypatch.setattr(habits, "today", lambda: date(2026, 9, 2))
    first_now = datetime(2026, 9, 1, 18, 0, tzinfo=UTC)
    monkeypatch.setattr(habits, "now", lambda: first_now)
    habits.count(date(2026, 9, 2))
    later = datetime(2026, 9, 1, 19, 0, tzinfo=UTC)
    monkeypatch.setattr(habits, "now", lambda: later)
    habits.count(date(2026, 9, 2))
    rows = read_habits(habits_table(catalog))
    assert len(rows) == 1
    known_at = pd.to_datetime(rows["known_at"], utc=True)
    assert known_at.iloc[0].to_pydatetime() == first_now


def test_copy_skips_an_older_night(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    catalog = catalog_at(tmp_path)
    write_payments(
        catalog,
        frame(
            [
                payment(
                    "c1", "s1", 100, midnight(date(2026, 9, 1)) + timedelta(hours=1)
                ),
                payment(
                    "c1", "s2", 50, midnight(date(2026, 9, 2)) + timedelta(hours=1)
                ),
            ]
        ),
    )
    monkeypatch.setattr(habits, "open_catalog", lambda: catalog)
    monkeypatch.setattr(habits, "today", lambda: date(2026, 9, 20))
    habits.count(date(2026, 9, 3))
    store = Mock()
    monkeypatch.setattr(habits, "open_store", lambda: store)
    habits.copy(date(2026, 9, 2))
    store.materialize.assert_not_called()
    assert "already holds 2026-09-03" in capsys.readouterr().out
    habits.copy(date(2026, 9, 3))
    stamp = midnight(date(2026, 9, 3)) + timedelta(minutes=30)
    store.materialize.assert_called_once_with(stamp, stamp, feature_views=["card_30d"])


def test_copy_fails_when_the_night_is_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    catalog = catalog_at(tmp_path)
    write_payments(
        catalog,
        frame(
            [payment("c1", "s1", 100, midnight(date(2026, 9, 1)) + timedelta(hours=1))]
        ),
    )
    monkeypatch.setattr(habits, "open_catalog", lambda: catalog)
    monkeypatch.setattr(habits, "today", lambda: date(2026, 9, 20))
    habits.count(date(2026, 9, 2))
    with pytest.raises(RuntimeError, match="2026-09-03 is not in fraud.card_30d"):
        habits.copy(date(2026, 9, 3))


def test_known_at_is_half_past_midnight() -> None:
    assert habits.known_at(date(2026, 9, 2)) == midnight(date(2026, 9, 2)) + timedelta(
        minutes=30
    )
    assert habits.known_at(date(2026, 9, 2)).tzinfo == VIETNAM

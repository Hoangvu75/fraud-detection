import pandas as pd
import pytest

from live import rows_to_send


def script() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "payment_id": ["p1", "p2", "p3", "p4", "p5"],
            "card_id": ["c0", "c1", "c0", "c1", "c0"],
            "partition": [0, 1, 0, 1, 0],
        }
    )


def test_nothing_sent_before() -> None:
    rows = script()
    left = rows_to_send(rows, {})
    pd.testing.assert_frame_equal(left, rows)


def test_two_partitions_at_different_positions() -> None:
    rows = script()
    left = rows_to_send(rows, {0: "p1", 1: "p4"})
    assert list(left["payment_id"]) == ["p3", "p5"]


def test_everything_sent() -> None:
    rows = script()
    left = rows_to_send(rows, {0: "p5", 1: "p4"})
    assert left.empty
    assert list(left.columns) == list(rows.columns)


def test_unknown_payment_raises() -> None:
    with pytest.raises(RuntimeError, match="unknown payment_id"):
        rows_to_send(script(), {0: "missing"})

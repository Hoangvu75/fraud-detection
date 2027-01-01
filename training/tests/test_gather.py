from datetime import date, datetime, timedelta
from io import BytesIO
from unittest.mock import Mock

import boto3
import pandas as pd
import pytest

import files
import gather
import lake
from split import VIETNAM


def source(rows: pd.DataFrame, snapshot: int) -> Mock:
    def scan(window: str, fields: tuple[str, ...], snapshot_id: int) -> Mock:
        assert snapshot_id == snapshot
        result = Mock()
        result.to_pandas.return_value = rows.query(window)[list(fields)]
        return result

    table = Mock()
    table.current_snapshot.return_value.snapshot_id = snapshot
    table.scan.side_effect = scan
    return table


def test_gather_uses_only_complaints_and_replies_known_at_each_cutoff(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    night = date(2026, 12, 30)
    start = datetime(2026, 9, 1, tzinfo=VIETNAM)
    exam = datetime(2026, 11, 1, tzinfo=VIETNAM)
    cutoff = datetime(2026, 12, 30, tzinfo=VIETNAM)
    second = timedelta(seconds=1)
    payments = pd.DataFrame(
        {
            "payment_id": list("acbdfeg"),
            "card_id": "card",
            "shop_id": "s1",
            "amount": [10, 20, 30, 10, 20, 30, 40],
            "paid_at": [start + second, start, start, exam + second, exam, exam, exam],
        }
    )
    complaints = pd.DataFrame(
        {
            "payment_id": list("abde"),
            "reported_at": [exam, exam - second, cutoff, cutoff - second],
        }
    )
    decisions = pd.DataFrame(
        {
            "payment_id": list("cdefg"),
            "decided_at": [start] + [exam + second] * 4,
            "answer": ["ask", "ask", "ask", "block", "block"],
            "decided_by": "model",
            "points": 0.8,
            "block_above": 0.27,
            "ask_one_in": [20, 20, 20, 20, None],
        }
    )
    replies = pd.DataFrame(
        {
            "payment_id": list("ccde"),
            "answered_at": [exam - second, exam, cutoff, cutoff - second],
            "confirmed": [True, False, False, True],
        }
    )
    tables = {
        "fraud.payments": source(payments, 1),
        "fraud.card_1h": source(pd.DataFrame(), 2),
        "fraud.card_30d": source(pd.DataFrame(), 6),
        "fraud.complaints": source(complaints, 3),
        "fraud.decisions": source(decisions, 4),
        "fraud.confirmations": source(replies, 5),
    }
    catalog = Mock()
    catalog.load_table.side_effect = tables.__getitem__
    monkeypatch.setattr(lake, "open_catalog", lambda: catalog)
    store = Mock()
    history = store.get_historical_features.return_value.to_df
    history.side_effect = [
        pd.DataFrame(
            {
                "payment_id": list("abc"),
                "payments_1h": [0, 1, 2],
                "amount_1h": [0, 5, 7],
                "payments_30d": [pd.NA, pd.NA, pd.NA],
                "amount_30d": [pd.NA, pd.NA, pd.NA],
                "shops_30d": [None, None, None],
            }
        ),
        pd.DataFrame(
            {
                "payment_id": list("defg"),
                "payments_1h": [3, 2, 1, 0],
                "amount_1h": [90, 60, 40, 0],
                "payments_30d": [pd.NA, pd.NA, pd.NA, pd.NA],
                "amount_30d": [pd.NA, pd.NA, pd.NA, pd.NA],
                "shops_30d": [None, None, None, None],
            }
        ),
    ] * 2
    monkeypatch.setattr(gather, "open_store", lambda: store)
    objects: dict[tuple[str, str], bytes] = {}
    client = Mock()
    client.put_object.side_effect = lambda Bucket, Key, Body: objects.update(
        {(Bucket, Key): Body}
    )
    client.get_object.side_effect = lambda Bucket, Key: {
        "Body": BytesIO(objects[Bucket, Key])
    }
    monkeypatch.setattr(boto3, "client", lambda service: client)

    gather.gather(night)
    first_run = objects.copy()
    gather.gather(night)
    assert objects == first_run
    for period in ("learn", "exam"):
        name = f"{period}/payments.parquet"
        assert ("fraud-lake", f"nightly/{night}/{name}") in objects
        table = files.read_table(night, name)
        assert list(table) == [
            "payment_id",
            "paid_at",
            "payments_now",
            "amount_now",
            "amount",
            "times_usual",
            "known_shop",
            "fraud",
            "weight",
        ]
        if period == "learn":
            assert table["payment_id"].tolist() == ["b", "c", "a"]
            assert table["fraud"].tolist() == [True, False, False]
            assert table["payments_now"].tolist() == [2, 3, 1]
            assert table["amount_now"].tolist() == [35, 27, 10]
            assert table["weight"].tolist() == [1, 20, 1]
        else:
            assert table["payment_id"].tolist() == ["e"]
            assert table["fraud"].tolist() == [True]
            assert table["weight"].tolist() == [20]
            assert table["payments_now"].tolist() == [3]
            assert table["amount_now"].tolist() == [90]
    assert "would_block=3, asked_instead=2" in capsys.readouterr().out
    assert files.read_json(night, "gathered.json") == {
        "as_of": "2026-12-30T00:00:00+07:00",
        "learn_from": "2026-09-01",
        "learn_to": "2026-10-03",
        "exam_from": "2026-11-01",
        "exam_to": "2026-12-01",
        "payments_snapshot": "1",
        "card_1h_snapshot": "2",
        "card_30d_snapshot": "6",
        "complaints_snapshot": "3",
        "decisions_snapshot": "4",
        "confirmations_snapshot": "5",
        "learn_would_block": 1,
        "learn_asked_instead": 1,
        "learn_expected_asked_instead": 0.05,
        "learn_no_reply": 0,
        "learn_blocked_unknown": 0,
        "exam_would_block": 3,
        "exam_asked_instead": 2,
        "exam_expected_asked_instead": pytest.approx(0.15),
        "exam_no_reply": 1,
        "exam_blocked_unknown": 1,
    }

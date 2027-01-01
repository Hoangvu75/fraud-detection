from datetime import date, datetime, timedelta
from io import BytesIO
from unittest.mock import Mock

import boto3
import pandas as pd
import pytest

import files
import gather
from split import VIETNAM


class Lake:
    def payments_between(
        self, start: datetime, end: datetime, as_of: datetime
    ) -> pd.DataFrame:
        exam = datetime(2026, 11, 1, tzinfo=VIETNAM)
        night = datetime(2026, 12, 30, tzinfo=VIETNAM)
        if start == datetime(2026, 9, 1, tzinfo=VIETNAM):
            assert end == datetime(2026, 10, 3, tzinfo=VIETNAM)
            cutoff = exam
        else:
            assert start == exam and end == datetime(2026, 12, 1, tzinfo=VIETNAM)
            cutoff = night
        second = timedelta(seconds=1)
        reports = [cutoff, cutoff + second, cutoff - second]
        return pd.DataFrame(
            {
                "payment_id": ["a", "c", "b"],
                "card_id": "card",
                "amount": [10, 20, 30],
                "paid_at": [start + second, start, start],
                "fraud": [reported < as_of for reported in reports],
            }
        )

    def snapshots(self) -> dict[str, str]:
        return {"fraud.payments": "1", "fraud.card_1h": "2", "fraud.complaints": "3"}


def test_gather_uses_only_complaints_known_at_each_cutoff(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    night = date(2026, 12, 30)
    monkeypatch.setattr(gather, "Lake", Lake)
    store = Mock()
    store.get_historical_features.return_value.to_df.return_value = pd.DataFrame(
        {
            "payment_id": ["a", "b", "c"],
            "payments_1h": [0, 1, 2],
            "amount_1h": [0, 5, 7],
        }
    )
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
            "fraud",
        ]
        assert table["payment_id"].tolist() == ["b", "c", "a"]
        assert table["fraud"].tolist() == [True, False, False]
        assert table["payments_now"].tolist() == [2, 3, 1]
        assert table["amount_now"].tolist() == [35, 27, 10]
    assert files.read_json(night, "gathered.json") == {
        "as_of": "2026-12-30T00:00:00+07:00",
        "learn_from": "2026-09-01",
        "learn_to": "2026-10-03",
        "exam_from": "2026-11-01",
        "exam_to": "2026-12-01",
        "payments_snapshot": "1",
        "card_1h_snapshot": "2",
        "complaints_snapshot": "3",
    }

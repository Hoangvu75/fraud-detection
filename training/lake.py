import os
from datetime import datetime

import pandas as pd
from pyiceberg.catalog import Catalog, load_catalog
from pyiceberg.table import Table

WAREHOUSE = "s3://fraud-lake/warehouse"
TABLES = (
    "fraud.payments",
    "fraud.card_1h",
    "fraud.complaints",
    "fraud.decisions",
    "fraud.confirmations",
)


def endpoint() -> str:
    value = os.environ.get("AWS_ENDPOINT_URL")
    if not value:
        raise RuntimeError("AWS_ENDPOINT_URL is missing")
    return value


def open_catalog() -> Catalog:
    address = endpoint()
    return load_catalog(
        "fraud",
        **{
            "type": "glue",
            "warehouse": WAREHOUSE,
            # Without a region the library asks the real AWS where the bucket is
            "client.region": "us-east-1",
            "glue.endpoint": address,
            "s3.endpoint": address,
        },
    )


class Lake:
    def __init__(self) -> None:
        catalog = open_catalog()
        self._tables: dict[str, Table] = {
            name: catalog.load_table(name) for name in TABLES
        }
        self._snapshots: dict[str, int] = {}
        for name, table in self._tables.items():
            snapshot = table.current_snapshot()
            if snapshot is None:
                raise RuntimeError(f"{name} has no snapshot")
            self._snapshots[name] = snapshot.snapshot_id

    def snapshots(self) -> dict[str, str]:
        return {name: str(snapshot) for name, snapshot in self._snapshots.items()}

    def _rows(
        self, name: str, row_filter: str, fields: tuple[str, ...]
    ) -> pd.DataFrame:
        return (
            self._tables[name]
            .scan(row_filter, fields, snapshot_id=self._snapshots[name])
            .to_pandas()
        )

    def payments_between(self, start: datetime, end: datetime) -> pd.DataFrame:
        window = f"paid_at >= '{start.isoformat()}' and paid_at < '{end.isoformat()}'"
        return self._rows(
            "fraud.payments",
            window,
            ("payment_id", "card_id", "amount", "paid_at"),
        )

    def complaints_before(self, as_of: datetime) -> pd.DataFrame:
        # Never read simulator.truth: a bank has no such table.
        return self._rows(
            "fraud.complaints",
            f"reported_at < '{as_of.isoformat()}'",
            ("payment_id", "reported_at"),
        )

    def decisions_between(self, start: datetime, as_of: datetime) -> pd.DataFrame:
        # A payment just before midnight can get its decision the next day.
        return self._rows(
            "fraud.decisions",
            f"decided_at >= '{start.isoformat()}' and decided_at < '{as_of.isoformat()}'",
            (
                "payment_id",
                "decided_at",
                "answer",
                "decided_by",
                "points",
                "block_above",
                "ask_one_in",
            ),
        )

    def confirmations_before(self, as_of: datetime) -> pd.DataFrame:
        return self._rows(
            "fraud.confirmations",
            f"answered_at < '{as_of.isoformat()}'",
            ("payment_id", "answered_at", "confirmed"),
        )

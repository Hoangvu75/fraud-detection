import os
from datetime import datetime

import pandas as pd
from pyiceberg.catalog import Catalog, load_catalog
from pyiceberg.table import Table

WAREHOUSE = "s3://fraud-lake/warehouse"
TABLES = ("fraud.payments", "fraud.card_1h", "fraud.complaints")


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

    def payments_between(
        self, start: datetime, end: datetime, as_of: datetime
    ) -> pd.DataFrame:
        window = f"paid_at >= '{start.isoformat()}' and paid_at < '{end.isoformat()}'"
        payments = self._rows(
            "fraud.payments",
            window,
            ("payment_id", "card_id", "shop_id", "amount", "paid_at"),
        )
        counts = self._rows(
            "fraud.card_1h", window, ("payment_id", "payments_1h", "amount_1h")
        )
        joined = payments.merge(counts, on="payment_id", how="left")
        if (
            not counts["payment_id"].is_unique
            or len(joined) != len(payments)
            or bool(joined["payments_1h"].isna().any())
        ):
            raise ValueError("every payment must have exactly one count")
        # Never read simulator.truth: a bank has no such table.
        complaints = self._rows(
            "fraud.complaints",
            f"reported_at < '{as_of.isoformat()}'",
            ("payment_id",),
        )
        joined["fraud"] = joined["payment_id"].isin(complaints["payment_id"])
        return joined

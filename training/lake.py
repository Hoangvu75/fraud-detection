import os
from datetime import date, datetime

import pandas as pd
import pyarrow as pa
from pyiceberg.catalog import Catalog, load_catalog
from pyiceberg.schema import Schema
from pyiceberg.table import Table
from pyiceberg.types import (
    DateType,
    ListType,
    LongType,
    NestedField,
    StringType,
    TimestamptzType,
)

WAREHOUSE = "s3://fraud-lake/warehouse"
HABITS = "fraud.card_30d"
TABLES = (
    "fraud.payments",
    "fraud.card_1h",
    "fraud.card_30d",
    "fraud.complaints",
    "fraud.decisions",
    "fraud.confirmations",
)
HABITS_SCHEMA = Schema(
    NestedField(1, "card_id", StringType(), required=False),
    NestedField(2, "day", DateType(), required=False),
    NestedField(3, "known_at", TimestamptzType(), required=False),
    NestedField(4, "payments_30d", LongType(), required=False),
    NestedField(5, "amount_30d", LongType(), required=False),
    NestedField(
        6,
        "shops_30d",
        ListType(element_id=7, element_type=StringType(), element_required=False),
        required=False,
    ),
)
HABITS_ARROW = pa.schema(
    [
        pa.field("card_id", pa.string()),
        pa.field("day", pa.date32()),
        pa.field("known_at", pa.timestamp("us", tz="UTC")),
        pa.field("payments_30d", pa.int64()),
        pa.field("amount_30d", pa.int64()),
        pa.field("shops_30d", pa.list_(pa.string())),
    ]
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


def habits_table(catalog: Catalog) -> Table:
    return catalog.create_table_if_not_exists(HABITS, HABITS_SCHEMA)


def known_nights(table: Table) -> dict[date, datetime]:
    # Without the lists of shops, which would fill the memory.
    rows = table.scan(selected_fields=("day", "known_at")).to_arrow()
    return dict(zip(rows["day"].to_pylist(), rows["known_at"].to_pylist()))


def write_habits(table: Table, rows: pd.DataFrame, days: list[date]) -> None:
    payload = pa.Table.from_pandas(
        rows.loc[:, HABITS_ARROW.names], schema=HABITS_ARROW, preserve_index=False
    )
    listed = ", ".join(f"'{day.isoformat()}'" for day in days)
    table.overwrite(payload, overwrite_filter=f"day in ({listed})")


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
            ("payment_id", "card_id", "shop_id", "amount", "paid_at"),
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

import os
from datetime import datetime

import pandas as pd
import pyarrow as pa  # type: ignore[import-untyped]
from pyiceberg.catalog import Catalog, load_catalog
from pyiceberg.exceptions import NoSuchTableError

from world import World

WAREHOUSE = "s3://fraud-lake/warehouse"

# Flink commits every five minutes, and each commit writes a metadata file that lists all the others
KEEP_FEW_METADATA_FILES = {
    "write.metadata.delete-after-commit.enabled": "true",
    "write.metadata.previous-versions-max": "20",
}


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
            # Path-style calls are what the local AWS stand-in accepts.
            "s3.path-style-access": "true",
        },
    )


def as_arrow(frame: pd.DataFrame) -> pa.Table:
    table = pa.Table.from_pandas(frame, preserve_index=False)
    arrays: list[pa.ChunkedArray] = []
    names: list[str] = []
    for name in table.column_names:
        column = table[name]
        if pa.types.is_timestamp(column.type):
            # Iceberg stores microseconds; finer pandas clocks must be cut first.
            column = column.cast(pa.timestamp("us", tz="UTC"), safe=False)
        elif pa.types.is_integer(column.type):
            column = column.cast(pa.int64())
        elif pa.types.is_string(column.type) or pa.types.is_large_string(column.type):
            column = column.cast(pa.string())
        arrays.append(column)
        names.append(name)
    return pa.Table.from_arrays(arrays, names=names)


def write_table(
    catalog: Catalog, namespace: str, name: str, frame: pd.DataFrame
) -> None:
    catalog.create_namespace_if_not_exists(namespace)
    identifier = f"{namespace}.{name}"
    arrow = as_arrow(frame)
    try:
        table = catalog.load_table(identifier)
    except NoSuchTableError:
        table = catalog.create_table(
            identifier, schema=arrow.schema, properties=KEEP_FEW_METADATA_FILES
        )
    table.overwrite(arrow)


def holds_payments_from(moment: datetime) -> bool:
    try:
        table = open_catalog().load_table("fraud.payments")
    except NoSuchTableError:
        return False
    later = f"paid_at >= '{moment.isoformat()}'"
    return len(table.scan(later, ("payment_id",), limit=1).to_arrow()) > 0


def write_world(world: World) -> None:
    catalog = open_catalog()
    write_table(catalog, "fraud", "cards", world.cards)
    write_table(catalog, "fraud", "shops", world.shops)
    write_table(catalog, "fraud", "payments", world.payments)
    write_table(catalog, "fraud", "complaints", world.complaints)
    write_table(catalog, "simulator", "truth", world.truth)

from datetime import timedelta

from feast import Entity, FeatureView, Field, PushSource
from feast.infra.data_sources.contrib.iceberg_catalog.iceberg_source import (
    IcebergSource,
)
from feast.types import Int64

card = Entity(name="card", join_keys=["card_id"])

# This is saved in the registry, which programs in different places read. So it must not hold the
# address of S3: that one comes from the variable PYICEBERG_CATALOG__FRAUD__S3__ENDPOINT.
card_1h_batch = IcebergSource(
    catalog_type="glue",
    catalog_name="fraud",
    warehouse="s3://fraud-lake/warehouse",
    namespace="fraud",
    table="card_1h",
    timestamp_field="paid_at",
    # Without a region the library asks the real AWS where the bucket is
    catalog_properties={"client.region": "us-east-1"},
)

card_1h_push = PushSource(name="card_1h_push", batch_source=card_1h_batch)

card_1h = FeatureView(
    name="card_1h",
    entities=[card],
    ttl=timedelta(hours=1),
    online=True,
    schema=[
        Field(name="payments_1h", dtype=Int64),
        Field(name="amount_1h", dtype=Int64),
    ],
    source=card_1h_push,
)

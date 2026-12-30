import os
from datetime import timedelta

from feast import Entity, FeatureView, Field, FileSource, PushSource
from feast.types import Float64, Int64

card = Entity(name="card", join_keys=["card_id"])

card_1h_batch = FileSource(
    path="s3://fraud-lake/feast/card_1h.parquet",
    timestamp_field="paid_at",
    # Arrow would ask the real AWS otherwise
    s3_endpoint_override=os.environ["AWS_ENDPOINT_URL"],
)

card_1h_push = PushSource(name="card_1h", batch_source=card_1h_batch)

card_1h = FeatureView(
    name="card_1h",
    entities=[card],
    ttl=timedelta(hours=1),
    online=True,
    schema=[
        Field(name="payments_1h", dtype=Int64),
        Field(name="amount_1h", dtype=Float64),
    ],
    source=card_1h_push,
)

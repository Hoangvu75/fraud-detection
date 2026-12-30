CREATE CATALOG lake WITH (
  'type' = 'iceberg',
  'catalog-impl' = 'org.apache.iceberg.aws.glue.GlueCatalog',
  'io-impl' = 'org.apache.iceberg.aws.s3.S3FileIO',
  'warehouse' = '${WAREHOUSE}',
  's3.endpoint' = '${AWS_ENDPOINT_URL}',
  'glue.endpoint' = '${AWS_ENDPOINT_URL}',
  's3.path-style-access' = 'true',
  'client.region' = 'us-east-1'
);

CREATE TABLE IF NOT EXISTS lake.fraud.card_1h (
  payment_id STRING,
  card_id STRING,
  paid_at TIMESTAMP_LTZ(6),
  payments_1h BIGINT,
  amount_1h BIGINT
) WITH (
  'write.metadata.delete-after-commit.enabled' = 'true',
  'write.metadata.previous-versions-max' = '20'
);

-- Every checkpoint makes new files in the lake, so not too often. The Kafka output does not wait for it.
SET 'execution.checkpointing.interval' = '5 min';

CREATE TABLE payments (
  payment_id STRING,
  card_id STRING,
  shop_id STRING,
  amount BIGINT,
  paid_at TIMESTAMP_LTZ(3),
  WATERMARK FOR paid_at AS paid_at - INTERVAL '5' SECOND
) WITH (
  'connector' = 'kafka',
  'topic' = 'payments',
  'properties.bootstrap.servers' = '${KAFKA}',
  'properties.group.id' = 'card_1h',
  'scan.startup.mode' = 'earliest-offset',
  'format' = 'json',
  'json.timestamp-format.standard' = 'ISO-8601',
  'scan.watermark.idle-timeout' = '5 s'
);

CREATE TABLE complaints (
  payment_id STRING,
  reported_at TIMESTAMP_LTZ(6)
) WITH (
  'connector' = 'kafka',
  'topic' = 'complaints',
  'properties.bootstrap.servers' = '${KAFKA}',
  'properties.group.id' = 'card_1h',
  'scan.startup.mode' = 'earliest-offset',
  'format' = 'json',
  'json.timestamp-format.standard' = 'ISO-8601'
);

-- With the card as the key, all counts of one card stay in one partition and in order.
CREATE TABLE card_1h (
  payment_id STRING,
  card_id STRING,
  paid_at TIMESTAMP_LTZ(3),
  payments_1h BIGINT,
  amount_1h BIGINT
) WITH (
  'connector' = 'kafka',
  'topic' = 'card_1h',
  'properties.bootstrap.servers' = '${KAFKA}',
  'key.format' = 'raw',
  'key.fields' = 'card_id',
  'format' = 'json',
  'json.timestamp-format.standard' = 'ISO-8601'
);

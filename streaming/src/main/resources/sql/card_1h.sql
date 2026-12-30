SET 'execution.checkpointing.interval' = '10 s';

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
  'format' = 'json',
  'json.timestamp-format.standard' = 'ISO-8601'
);

INSERT INTO card_1h
SELECT
  payment_id,
  card_id,
  paid_at,
  COUNT(*) OVER last_hour AS payments_1h,
  SUM(amount) OVER last_hour AS amount_1h
FROM payments
WINDOW last_hour AS (
  PARTITION BY card_id
  ORDER BY paid_at
  RANGE BETWEEN INTERVAL '1' HOUR PRECEDING AND CURRENT ROW
);

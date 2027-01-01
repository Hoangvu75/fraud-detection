-- A separate job, because the live job restores its state from the shape of its plan.

-- Every checkpoint makes new files in the lake, so not too often.
SET 'execution.checkpointing.interval' = '5 min';

CREATE TABLE decisions (
  payment_id STRING,
  card_id STRING,
  decided_at TIMESTAMP_LTZ(3),
  answer STRING,
  decided_by STRING,
  why_rule STRING,
  payments_now BIGINT,
  amount_now BIGINT,
  amount BIGINT,
  points DOUBLE,
  model_version STRING,
  ask_above DOUBLE,
  block_above DOUBLE,
  total_ms BIGINT,
  ask_one_in INT,
  times_usual DOUBLE,
  known_shop INT
) WITH (
  'connector' = 'kafka',
  'topic' = 'decisions',
  'properties.bootstrap.servers' = '${KAFKA}',
  'properties.group.id' = 'decisions',
  'scan.startup.mode' = 'earliest-offset',
  'format' = 'json',
  'json.timestamp-format.standard' = 'ISO-8601'
);

CREATE TABLE confirmations (
  payment_id STRING,
  card_id STRING,
  confirmed BOOLEAN,
  answered_at TIMESTAMP_LTZ(3)
) WITH (
  'connector' = 'kafka',
  'topic' = 'confirmations',
  'properties.bootstrap.servers' = '${KAFKA}',
  'properties.group.id' = 'decisions',
  'scan.startup.mode' = 'earliest-offset',
  'format' = 'json',
  'json.timestamp-format.standard' = 'ISO-8601'
);

CREATE TABLE IF NOT EXISTS lake.fraud.decisions (
  payment_id STRING,
  card_id STRING,
  decided_at TIMESTAMP_LTZ(6),
  answer STRING,
  decided_by STRING,
  why_rule STRING,
  payments_now BIGINT,
  amount_now BIGINT,
  amount BIGINT,
  points DOUBLE,
  model_version STRING,
  ask_above DOUBLE,
  block_above DOUBLE,
  total_ms BIGINT,
  ask_one_in INT,
  times_usual DOUBLE,
  known_shop INT
) WITH (
  'write.metadata.delete-after-commit.enabled' = 'true',
  'write.metadata.previous-versions-max' = '20'
);

CREATE TABLE IF NOT EXISTS lake.fraud.confirmations (
  payment_id STRING,
  card_id STRING,
  confirmed BOOLEAN,
  answered_at TIMESTAMP_LTZ(6)
) WITH (
  'write.metadata.delete-after-commit.enabled' = 'true',
  'write.metadata.previous-versions-max' = '20'
);

EXECUTE STATEMENT SET
BEGIN
INSERT INTO lake.fraud.decisions
SELECT
  payment_id,
  card_id,
  decided_at,
  answer,
  decided_by,
  why_rule,
  payments_now,
  amount_now,
  amount,
  points,
  model_version,
  ask_above,
  block_above,
  total_ms,
  ask_one_in,
  times_usual,
  known_shop
FROM decisions;

INSERT INTO lake.fraud.confirmations
SELECT payment_id, card_id, confirmed, answered_at
FROM confirmations;
END;

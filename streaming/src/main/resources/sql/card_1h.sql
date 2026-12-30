CREATE TEMPORARY VIEW card_1h_counts AS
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

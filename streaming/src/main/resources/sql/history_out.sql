INSERT OVERWRITE lake.fraud.card_1h
SELECT payment_id, card_id, paid_at, payments_1h, amount_1h
FROM card_1h_counts
WHERE paid_at < TO_TIMESTAMP_LTZ(${LAKE_FROM}, 3);

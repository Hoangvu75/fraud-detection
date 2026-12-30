-- The lake already holds everything before LAKE_FROM. The topic starts one hour earlier, so that the
-- first counts are complete.
EXECUTE STATEMENT SET
BEGIN
INSERT INTO card_1h
SELECT payment_id, card_id, paid_at, payments_1h, amount_1h
FROM card_1h_counts;

INSERT INTO lake.fraud.payments
SELECT payment_id, card_id, shop_id, amount, paid_at
FROM payments
WHERE paid_at >= TO_TIMESTAMP_LTZ(${LAKE_FROM}, 3);

INSERT INTO lake.fraud.complaints
SELECT payment_id, reported_at
FROM complaints
WHERE reported_at >= TO_TIMESTAMP_LTZ(${LAKE_FROM}, 3);

INSERT INTO lake.fraud.card_1h
SELECT payment_id, card_id, paid_at, payments_1h, amount_1h
FROM card_1h_counts
WHERE paid_at >= TO_TIMESTAMP_LTZ(${LAKE_FROM}, 3);
END;

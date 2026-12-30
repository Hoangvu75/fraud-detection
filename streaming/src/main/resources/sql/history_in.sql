-- Without this the program ends, and the job with it, before the counts are written.
SET 'table.dml-sync' = 'true';

CREATE TEMPORARY VIEW payments AS
SELECT payment_id, card_id, shop_id, amount, paid_at
FROM lake.fraud.payments;

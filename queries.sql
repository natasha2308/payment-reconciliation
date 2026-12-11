-- One row per reference on the bank side, so duplicates don't double up the joins
CREATE VIEW bank_by_ref AS
SELECT ref, COUNT(*) AS times, MIN(credited_on) AS credited_on,
       MIN(amount_paise) AS amount_paise, SUM(amount_paise) AS total_paise
FROM bank GROUP BY ref;

CREATE VIEW exceptions AS
SELECT g.ref, 'Missing in bank' AS issue, g.amount_paise - g.fee_paise AS at_risk_paise
FROM gateway g LEFT JOIN bank_by_ref b ON b.ref = g.ref
WHERE g.status = 'success' AND b.ref IS NULL

UNION ALL
SELECT g.ref, 'Wrong amount', ABS(g.amount_paise - g.fee_paise - b.amount_paise)
FROM gateway g JOIN bank_by_ref b ON b.ref = g.ref
WHERE g.status = 'success' AND b.amount_paise <> g.amount_paise - g.fee_paise

UNION ALL
SELECT g.ref, 'Late settlement', b.amount_paise
FROM gateway g JOIN bank_by_ref b ON b.ref = g.ref
WHERE g.status = 'success' AND julianday(b.credited_on) - julianday(g.paid_on) > 3

UNION ALL
SELECT ref, 'Duplicate credit', total_paise - amount_paise
FROM bank_by_ref WHERE times > 1

UNION ALL
SELECT b.ref, 'Unknown credit', b.total_paise
FROM bank_by_ref b LEFT JOIN gateway g ON g.ref = b.ref
WHERE g.ref IS NULL

UNION ALL
SELECT g.ref, 'Failed payment but money received', b.total_paise
FROM gateway g JOIN bank_by_ref b ON b.ref = g.ref
WHERE g.status = 'failed';

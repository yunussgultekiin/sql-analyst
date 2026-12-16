WITH receipt_value AS (
    SELECT r.receipt_id,
           r.issued_at,
           s.store_type,
           count(*) AS line_count,
           sum(rl.quantity * rl.unit_price - rl.discount_amount) AS net_amount
    FROM retail.receipt AS r
    JOIN retail.store AS s ON s.store_id = r.store_id
    JOIN retail.receipt_line AS rl ON rl.receipt_id = r.receipt_id
    GROUP BY r.receipt_id, r.issued_at, s.store_type
),
monthly_revenue AS (
    SELECT extract(MONTH FROM issued_at)::integer AS month, sum(net_amount) AS revenue
    FROM receipt_value
    GROUP BY 1
),
payment_detail AS (
    SELECT p.receipt_id, p.amount, p.installment_count, p.is_contactless, pm.code, s.store_type
    FROM retail.payment AS p
    JOIN retail.payment_method AS pm ON pm.payment_method_id = p.payment_method_id
    JOIN retail.receipt AS r ON r.receipt_id = p.receipt_id
    JOIN retail.store AS s ON s.store_id = r.store_id
),
category_units AS (
    SELECT c.name AS category_name,
           sum(rl.quantity) FILTER (WHERE extract(MONTH FROM r.issued_at) IN (6, 7, 8)) AS summer_units,
           sum(rl.quantity) FILTER (WHERE extract(MONTH FROM r.issued_at) IN (12, 1, 2)) AS winter_units
    FROM retail.receipt_line AS rl
    JOIN retail.receipt AS r ON r.receipt_id = rl.receipt_id
    JOIN retail.product AS p ON p.product_id = rl.product_id
    JOIN retail.category AS c ON c.category_id = p.category_id
    WHERE c.name IN ('Klima', 'Isıtıcı')
    GROUP BY c.name
),
product_sales AS (
    SELECT p.product_id, p.list_price, count(rl.product_id) AS line_count
    FROM retail.product AS p
    LEFT JOIN retail.receipt_line AS rl ON rl.product_id = p.product_id
    GROUP BY p.product_id, p.list_price
),
store_days AS (
    SELECT sum(DATE '2025-12-31' - greatest(s.opened_on, DATE '2025-01-01') + 1) AS open_days
    FROM retail.store AS s
    WHERE s.store_type = 'physical'
),
checks (check_name, actual_value, minimum_value, maximum_value) AS (
    SELECT 'credit_card_payment_share', avg((code = 'KK')::integer)::numeric, 0.45, 0.75
    FROM payment_detail
    UNION ALL
    SELECT 'credit_card_installment_share', avg((installment_count > 1)::integer)::numeric, 0.10, 0.45
    FROM payment_detail WHERE code = 'KK'
    UNION ALL
    SELECT 'in_store_contactless_card_share', avg(is_contactless::integer)::numeric, 0.35, 0.90
    FROM payment_detail WHERE store_type = 'physical' AND code IN ('KK', 'BK')
    UNION ALL
    SELECT 'least_used_payment_method_count', min(usage.payment_count)::numeric, 1, 1000000
    FROM (SELECT pm.payment_method_id, count(p.payment_id) AS payment_count FROM retail.payment_method AS pm LEFT JOIN retail.payment AS p ON p.payment_method_id = pm.payment_method_id GROUP BY pm.payment_method_id) AS usage
    UNION ALL
    SELECT 'least_used_campaign_receipt_count', min(usage.receipt_count)::numeric, 1, 1000000
    FROM (SELECT c.campaign_id, count(r.receipt_id) AS receipt_count FROM retail.campaign AS c LEFT JOIN retail.receipt AS r ON r.campaign_id = c.campaign_id GROUP BY c.campaign_id) AS usage
    UNION ALL
    SELECT 'payments_per_receipt', (SELECT count(*) FROM retail.payment)::numeric / (SELECT count(*) FROM retail.receipt), 1.01, 1.15
    UNION ALL
    SELECT 'receipts_with_unbalanced_payments', count(*)::numeric, 0, 0
    FROM receipt_value AS rv
    LEFT JOIN (SELECT receipt_id, sum(amount) AS paid_amount FROM retail.payment GROUP BY receipt_id) AS paid ON paid.receipt_id = rv.receipt_id
    WHERE paid.paid_amount IS DISTINCT FROM rv.net_amount
    UNION ALL
    SELECT 'november_is_peak_revenue_month', (max(revenue) = max(revenue) FILTER (WHERE month = 11))::integer::numeric, 1, 1
    FROM monthly_revenue
    UNION ALL
    SELECT 'november_to_average_month_revenue', (max(revenue) FILTER (WHERE month = 11) / avg(revenue))::numeric, 1.25, 2.50
    FROM monthly_revenue
    UNION ALL
    SELECT 'online_receipt_share', avg((store_type = 'online')::integer)::numeric, 0.25, 0.35
    FROM receipt_value
    UNION ALL
    SELECT 'lines_per_receipt', avg(line_count)::numeric, 2.0, 2.8
    FROM receipt_value
    UNION ALL
    SELECT 'in_store_receipts_per_store_day', (SELECT count(*) FROM receipt_value WHERE store_type = 'physical')::numeric / (SELECT open_days FROM store_days), 7, 11
    UNION ALL
    SELECT 'returned_line_share', (SELECT count(*) FROM retail.product_return)::numeric / (SELECT count(*) FROM retail.receipt_line), 0.02, 0.08
    UNION ALL
    SELECT 'air_conditioner_summer_to_winter_units', (summer_units::numeric / nullif(winter_units, 0)), 3, 1000
    FROM category_units WHERE category_name = 'Klima'
    UNION ALL
    SELECT 'heater_winter_to_summer_units', (winter_units::numeric / nullif(summer_units, 0)), 3, 1000
    FROM category_units WHERE category_name = 'Isıtıcı'
    UNION ALL
    SELECT 'price_to_popularity_correlation', corr(ln(list_price), ln(line_count))::numeric, -1, -0.2
    FROM product_sales WHERE line_count > 0
    UNION ALL
    SELECT 'receipts_paid_twice_with_same_method', count(*)::numeric, 0, 0
    FROM (SELECT receipt_id, payment_method_id FROM retail.payment GROUP BY receipt_id, payment_method_id HAVING count(*) > 1) AS repeated
)
SELECT check_name,
       round(actual_value, 4) AS actual_value,
       minimum_value,
       maximum_value,
       coalesce(actual_value BETWEEN minimum_value AND maximum_value, false) AS passed
FROM checks
ORDER BY check_name;

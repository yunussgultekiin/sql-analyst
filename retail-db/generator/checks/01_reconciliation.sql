WITH comparison (table_name, truth_rows, retail_rows, missing_rows, extra_rows) AS (
    SELECT 'region',
           (SELECT count(*) FROM reconciliation.region),
           (SELECT count(*) FROM retail.region),
           (SELECT count(*) FROM (SELECT * FROM reconciliation.region EXCEPT ALL SELECT * FROM retail.region) AS difference),
           (SELECT count(*) FROM (SELECT * FROM retail.region EXCEPT ALL SELECT * FROM reconciliation.region) AS difference)
    UNION ALL
    SELECT 'city',
           (SELECT count(*) FROM reconciliation.city),
           (SELECT count(*) FROM retail.city),
           (SELECT count(*) FROM (SELECT * FROM reconciliation.city EXCEPT ALL SELECT * FROM retail.city) AS difference),
           (SELECT count(*) FROM (SELECT * FROM retail.city EXCEPT ALL SELECT * FROM reconciliation.city) AS difference)
    UNION ALL
    SELECT 'store',
           (SELECT count(*) FROM reconciliation.store),
           (SELECT count(*) FROM retail.store),
           (SELECT count(*) FROM (SELECT * FROM reconciliation.store EXCEPT ALL SELECT * FROM retail.store) AS difference),
           (SELECT count(*) FROM (SELECT * FROM retail.store EXCEPT ALL SELECT * FROM reconciliation.store) AS difference)
    UNION ALL
    SELECT 'category',
           (SELECT count(*) FROM reconciliation.category),
           (SELECT count(*) FROM retail.category),
           (SELECT count(*) FROM (SELECT * FROM reconciliation.category EXCEPT ALL SELECT * FROM retail.category) AS difference),
           (SELECT count(*) FROM (SELECT * FROM retail.category EXCEPT ALL SELECT * FROM reconciliation.category) AS difference)
    UNION ALL
    SELECT 'brand',
           (SELECT count(*) FROM reconciliation.brand),
           (SELECT count(*) FROM retail.brand),
           (SELECT count(*) FROM (SELECT * FROM reconciliation.brand EXCEPT ALL SELECT * FROM retail.brand) AS difference),
           (SELECT count(*) FROM (SELECT * FROM retail.brand EXCEPT ALL SELECT * FROM reconciliation.brand) AS difference)
    UNION ALL
    SELECT 'product',
           (SELECT count(*) FROM reconciliation.product),
           (SELECT count(*) FROM retail.product),
           (SELECT count(*) FROM (SELECT * FROM reconciliation.product EXCEPT ALL SELECT * FROM retail.product) AS difference),
           (SELECT count(*) FROM (SELECT * FROM retail.product EXCEPT ALL SELECT * FROM reconciliation.product) AS difference)
    UNION ALL
    SELECT 'customer',
           (SELECT count(*) FROM reconciliation.customer),
           (SELECT count(*) FROM retail.customer),
           (SELECT count(*) FROM (SELECT * FROM reconciliation.customer EXCEPT ALL SELECT * FROM retail.customer) AS difference),
           (SELECT count(*) FROM (SELECT * FROM retail.customer EXCEPT ALL SELECT * FROM reconciliation.customer) AS difference)
    UNION ALL
    SELECT 'campaign',
           (SELECT count(*) FROM reconciliation.campaign),
           (SELECT count(*) FROM retail.campaign),
           (SELECT count(*) FROM (SELECT * FROM reconciliation.campaign EXCEPT ALL SELECT * FROM retail.campaign) AS difference),
           (SELECT count(*) FROM (SELECT * FROM retail.campaign EXCEPT ALL SELECT * FROM reconciliation.campaign) AS difference)
    UNION ALL
    SELECT 'payment_method',
           (SELECT count(*) FROM reconciliation.payment_method),
           (SELECT count(*) FROM retail.payment_method),
           (SELECT count(*) FROM (SELECT * FROM reconciliation.payment_method EXCEPT ALL SELECT * FROM retail.payment_method) AS difference),
           (SELECT count(*) FROM (SELECT * FROM retail.payment_method EXCEPT ALL SELECT * FROM reconciliation.payment_method) AS difference)
    UNION ALL
    SELECT 'receipt',
           (SELECT count(*) FROM reconciliation.receipt),
           (SELECT count(*) FROM retail.receipt),
           (SELECT count(*) FROM (SELECT * FROM reconciliation.receipt EXCEPT ALL SELECT * FROM retail.receipt) AS difference),
           (SELECT count(*) FROM (SELECT * FROM retail.receipt EXCEPT ALL SELECT * FROM reconciliation.receipt) AS difference)
    UNION ALL
    SELECT 'receipt_line',
           (SELECT count(*) FROM reconciliation.receipt_line),
           (SELECT count(*) FROM retail.receipt_line),
           (SELECT count(*) FROM (SELECT * FROM reconciliation.receipt_line EXCEPT ALL SELECT * FROM retail.receipt_line) AS difference),
           (SELECT count(*) FROM (SELECT * FROM retail.receipt_line EXCEPT ALL SELECT * FROM reconciliation.receipt_line) AS difference)
    UNION ALL
    SELECT 'payment',
           (SELECT count(*) FROM reconciliation.payment),
           (SELECT count(*) FROM retail.payment),
           (SELECT count(*) FROM (SELECT * FROM reconciliation.payment EXCEPT ALL SELECT * FROM retail.payment) AS difference),
           (SELECT count(*) FROM (SELECT * FROM retail.payment EXCEPT ALL SELECT * FROM reconciliation.payment) AS difference)
    UNION ALL
    SELECT 'product_return',
           (SELECT count(*) FROM reconciliation.product_return),
           (SELECT count(*) FROM retail.product_return),
           (SELECT count(*) FROM (SELECT * FROM reconciliation.product_return EXCEPT ALL SELECT * FROM retail.product_return) AS difference),
           (SELECT count(*) FROM (SELECT * FROM retail.product_return EXCEPT ALL SELECT * FROM reconciliation.product_return) AS difference)
)
SELECT table_name, truth_rows, retail_rows, missing_rows, extra_rows
FROM comparison;

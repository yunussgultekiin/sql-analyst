REVOKE ALL ON SCHEMA raw, nf1, nf2, retail FROM PUBLIC;
REVOKE ALL ON ALL TABLES IN SCHEMA raw, nf1, nf2, retail FROM PUBLIC;

GRANT USAGE ON SCHEMA retail TO analyst, nl2sql_agent;

GRANT SELECT ON ALL TABLES IN SCHEMA retail TO analyst;

GRANT SELECT ON
    retail.region,
    retail.city,
    retail.store,
    retail.category,
    retail.brand,
    retail.product,
    retail.campaign,
    retail.payment_method,
    retail.receipt,
    retail.receipt_line,
    retail.payment,
    retail.product_return
TO nl2sql_agent;

GRANT SELECT (customer_id, city_id, full_name, segment, registered_on) ON retail.customer TO nl2sql_agent;

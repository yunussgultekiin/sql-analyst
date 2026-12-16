CREATE SCHEMA nf1;

COMMENT ON SCHEMA nf1 IS 'First normal form: atomic values, no duplicated rows, a primary key on every table.';

CREATE TABLE nf1.store_registry AS
SELECT DISTINCT store_no, store_name, store_type, city_name, region_name, opened_on, floor_area_m2
FROM raw.store_registry;

ALTER TABLE nf1.store_registry
    ALTER COLUMN store_name SET NOT NULL,
    ALTER COLUMN store_type SET NOT NULL,
    ALTER COLUMN city_name SET NOT NULL,
    ALTER COLUMN region_name SET NOT NULL,
    ALTER COLUMN opened_on SET NOT NULL,
    ADD CONSTRAINT pk_store_registry PRIMARY KEY (store_no);

CREATE TABLE nf1.product_catalog AS
SELECT DISTINCT product_no, product_name, category_name, brand_name, brand_origin_country, list_price, launched_on
FROM raw.product_catalog;

ALTER TABLE nf1.product_catalog
    ALTER COLUMN product_name SET NOT NULL,
    ALTER COLUMN category_name SET NOT NULL,
    ALTER COLUMN brand_name SET NOT NULL,
    ALTER COLUMN brand_origin_country SET NOT NULL,
    ALTER COLUMN list_price SET NOT NULL,
    ALTER COLUMN launched_on SET NOT NULL,
    ADD CONSTRAINT pk_product_catalog PRIMARY KEY (product_no);

CREATE TABLE nf1.customer_registry AS
SELECT DISTINCT customer_no, full_name, email, phone, segment, city_name, region_name, registered_on
FROM raw.customer_registry;

ALTER TABLE nf1.customer_registry
    ALTER COLUMN full_name SET NOT NULL,
    ALTER COLUMN email SET NOT NULL,
    ALTER COLUMN phone SET NOT NULL,
    ALTER COLUMN segment SET NOT NULL,
    ALTER COLUMN city_name SET NOT NULL,
    ALTER COLUMN region_name SET NOT NULL,
    ALTER COLUMN registered_on SET NOT NULL,
    ADD CONSTRAINT pk_customer_registry PRIMARY KEY (customer_no);

CREATE TABLE nf1.campaign_calendar AS
SELECT DISTINCT campaign_name, discount_rate, starts_on, ends_on, category_name
FROM raw.campaign_calendar;

ALTER TABLE nf1.campaign_calendar
    ALTER COLUMN discount_rate SET NOT NULL,
    ALTER COLUMN starts_on SET NOT NULL,
    ALTER COLUMN ends_on SET NOT NULL,
    ADD CONSTRAINT pk_campaign_calendar PRIMARY KEY (campaign_name);

CREATE TABLE nf1.payment_method_list AS
SELECT DISTINCT payment_code, payment_name
FROM raw.payment_method_list;

ALTER TABLE nf1.payment_method_list
    ALTER COLUMN payment_name SET NOT NULL,
    ADD CONSTRAINT pk_payment_method_list PRIMARY KEY (payment_code);

CREATE TABLE nf1.sales_line AS
SELECT DISTINCT
    receipt_no, issued_at, store_no, store_name, store_type, city_name, region_name, customer_no, customer_name, customer_phone,
    campaign_name, campaign_discount_rate, line_number, product_no, product_name, category_name, brand_name, brand_origin_country,
    list_price, quantity, unit_price, discount_amount
FROM raw.sales_line;

ALTER TABLE nf1.sales_line
    ALTER COLUMN issued_at SET NOT NULL,
    ALTER COLUMN store_no SET NOT NULL,
    ALTER COLUMN store_name SET NOT NULL,
    ALTER COLUMN store_type SET NOT NULL,
    ALTER COLUMN city_name SET NOT NULL,
    ALTER COLUMN region_name SET NOT NULL,
    ALTER COLUMN line_number SET NOT NULL,
    ALTER COLUMN product_name SET NOT NULL,
    ALTER COLUMN category_name SET NOT NULL,
    ALTER COLUMN brand_name SET NOT NULL,
    ALTER COLUMN brand_origin_country SET NOT NULL,
    ALTER COLUMN list_price SET NOT NULL,
    ALTER COLUMN quantity SET NOT NULL,
    ALTER COLUMN unit_price SET NOT NULL,
    ALTER COLUMN discount_amount SET NOT NULL,
    ADD CONSTRAINT pk_sales_line PRIMARY KEY (receipt_no, product_no),
    ADD CONSTRAINT uq_sales_line_receipt_line UNIQUE (receipt_no, line_number),
    ADD CONSTRAINT fk_sales_line_store_registry FOREIGN KEY (store_no) REFERENCES nf1.store_registry (store_no),
    ADD CONSTRAINT fk_sales_line_customer_registry FOREIGN KEY (customer_no) REFERENCES nf1.customer_registry (customer_no),
    ADD CONSTRAINT fk_sales_line_campaign_calendar FOREIGN KEY (campaign_name) REFERENCES nf1.campaign_calendar (campaign_name),
    ADD CONSTRAINT fk_sales_line_product_catalog FOREIGN KEY (product_no) REFERENCES nf1.product_catalog (product_no);

CREATE TABLE nf1.receipt_payment AS
SELECT
    receipt.receipt_no,
    token.payment_seq::integer AS payment_seq,
    part.value[1] AS payment_code,
    part.value[3]::numeric(12, 2) AS amount,
    COALESCE(part.value[4]::integer, 1) AS installment_count,
    part.value[2] IS NOT NULL AS is_contactless
FROM (SELECT DISTINCT receipt_no, payments FROM raw.sales_line) AS receipt
CROSS JOIN LATERAL unnest(string_to_array(receipt.payments, ';')) WITH ORDINALITY AS token (value, payment_seq)
CROSS JOIN LATERAL regexp_match(token.value, '^([A-Z]+)(\+T)?:([0-9]+\.[0-9]{2})(?:x([0-9]+))?$') AS part (value);

ALTER TABLE nf1.receipt_payment
    ALTER COLUMN payment_code SET NOT NULL,
    ALTER COLUMN amount SET NOT NULL,
    ALTER COLUMN installment_count SET NOT NULL,
    ALTER COLUMN is_contactless SET NOT NULL,
    ADD CONSTRAINT pk_receipt_payment PRIMARY KEY (receipt_no, payment_seq),
    ADD CONSTRAINT fk_receipt_payment_payment_method_list FOREIGN KEY (payment_code) REFERENCES nf1.payment_method_list (payment_code);

CREATE TABLE nf1.product_return_log AS
SELECT DISTINCT receipt_no, line_number, product_no, product_name, returned_at, quantity, reason
FROM raw.product_return_log;

ALTER TABLE nf1.product_return_log
    ALTER COLUMN product_no SET NOT NULL,
    ALTER COLUMN product_name SET NOT NULL,
    ALTER COLUMN returned_at SET NOT NULL,
    ALTER COLUMN quantity SET NOT NULL,
    ALTER COLUMN reason SET NOT NULL,
    ADD CONSTRAINT pk_product_return_log PRIMARY KEY (receipt_no, line_number),
    ADD CONSTRAINT fk_product_return_log_sales_line FOREIGN KEY (receipt_no, line_number) REFERENCES nf1.sales_line (receipt_no, line_number);

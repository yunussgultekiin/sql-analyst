CREATE SCHEMA nf2;

COMMENT ON SCHEMA nf2 IS 'Second normal form: attributes that depend on only part of the sales line key (receipt_no, product_no) move to receipt and product.';

CREATE TABLE nf2.store AS
SELECT store_no, store_name, store_type, city_name, region_name, opened_on, floor_area_m2
FROM nf1.store_registry;

ALTER TABLE nf2.store
    ALTER COLUMN store_name SET NOT NULL,
    ALTER COLUMN store_type SET NOT NULL,
    ALTER COLUMN city_name SET NOT NULL,
    ALTER COLUMN region_name SET NOT NULL,
    ALTER COLUMN opened_on SET NOT NULL,
    ADD CONSTRAINT pk_store PRIMARY KEY (store_no);

CREATE TABLE nf2.product AS
SELECT product_no, product_name, category_name, brand_name, brand_origin_country, list_price, launched_on
FROM nf1.product_catalog;

ALTER TABLE nf2.product
    ALTER COLUMN product_name SET NOT NULL,
    ALTER COLUMN category_name SET NOT NULL,
    ALTER COLUMN brand_name SET NOT NULL,
    ALTER COLUMN brand_origin_country SET NOT NULL,
    ALTER COLUMN list_price SET NOT NULL,
    ALTER COLUMN launched_on SET NOT NULL,
    ADD CONSTRAINT pk_product PRIMARY KEY (product_no);

CREATE TABLE nf2.customer AS
SELECT customer_no, full_name, email, phone, segment, city_name, region_name, registered_on
FROM nf1.customer_registry;

ALTER TABLE nf2.customer
    ALTER COLUMN full_name SET NOT NULL,
    ALTER COLUMN email SET NOT NULL,
    ALTER COLUMN phone SET NOT NULL,
    ALTER COLUMN segment SET NOT NULL,
    ALTER COLUMN city_name SET NOT NULL,
    ALTER COLUMN region_name SET NOT NULL,
    ALTER COLUMN registered_on SET NOT NULL,
    ADD CONSTRAINT pk_customer PRIMARY KEY (customer_no);

CREATE TABLE nf2.campaign AS
SELECT campaign_name, discount_rate, starts_on, ends_on, category_name
FROM nf1.campaign_calendar;

ALTER TABLE nf2.campaign
    ALTER COLUMN discount_rate SET NOT NULL,
    ALTER COLUMN starts_on SET NOT NULL,
    ALTER COLUMN ends_on SET NOT NULL,
    ADD CONSTRAINT pk_campaign PRIMARY KEY (campaign_name);

CREATE TABLE nf2.payment_method AS
SELECT payment_code, payment_name
FROM nf1.payment_method_list;

ALTER TABLE nf2.payment_method
    ALTER COLUMN payment_name SET NOT NULL,
    ADD CONSTRAINT pk_payment_method PRIMARY KEY (payment_code);

CREATE TABLE nf2.receipt AS
SELECT DISTINCT
    receipt_no, issued_at, store_no, store_name, store_type, city_name, region_name,
    customer_no, customer_name, customer_phone, campaign_name, campaign_discount_rate
FROM nf1.sales_line;

ALTER TABLE nf2.receipt
    ALTER COLUMN issued_at SET NOT NULL,
    ALTER COLUMN store_no SET NOT NULL,
    ALTER COLUMN store_name SET NOT NULL,
    ALTER COLUMN store_type SET NOT NULL,
    ALTER COLUMN city_name SET NOT NULL,
    ALTER COLUMN region_name SET NOT NULL,
    ADD CONSTRAINT pk_receipt PRIMARY KEY (receipt_no),
    ADD CONSTRAINT fk_receipt_store FOREIGN KEY (store_no) REFERENCES nf2.store (store_no),
    ADD CONSTRAINT fk_receipt_customer FOREIGN KEY (customer_no) REFERENCES nf2.customer (customer_no),
    ADD CONSTRAINT fk_receipt_campaign FOREIGN KEY (campaign_name) REFERENCES nf2.campaign (campaign_name);

CREATE TABLE nf2.receipt_line AS
SELECT receipt_no, product_no, line_number, quantity, unit_price, discount_amount
FROM nf1.sales_line;

ALTER TABLE nf2.receipt_line
    ALTER COLUMN line_number SET NOT NULL,
    ALTER COLUMN quantity SET NOT NULL,
    ALTER COLUMN unit_price SET NOT NULL,
    ALTER COLUMN discount_amount SET NOT NULL,
    ADD CONSTRAINT pk_receipt_line PRIMARY KEY (receipt_no, product_no),
    ADD CONSTRAINT uq_receipt_line_receipt_line_number UNIQUE (receipt_no, line_number),
    ADD CONSTRAINT fk_receipt_line_receipt FOREIGN KEY (receipt_no) REFERENCES nf2.receipt (receipt_no),
    ADD CONSTRAINT fk_receipt_line_product FOREIGN KEY (product_no) REFERENCES nf2.product (product_no);

CREATE TABLE nf2.receipt_payment AS
SELECT receipt_no, payment_seq, payment_code, amount, installment_count, is_contactless
FROM nf1.receipt_payment;

ALTER TABLE nf2.receipt_payment
    ALTER COLUMN payment_code SET NOT NULL,
    ALTER COLUMN amount SET NOT NULL,
    ALTER COLUMN installment_count SET NOT NULL,
    ALTER COLUMN is_contactless SET NOT NULL,
    ADD CONSTRAINT pk_receipt_payment PRIMARY KEY (receipt_no, payment_seq),
    ADD CONSTRAINT fk_receipt_payment_receipt FOREIGN KEY (receipt_no) REFERENCES nf2.receipt (receipt_no),
    ADD CONSTRAINT fk_receipt_payment_payment_method FOREIGN KEY (payment_code) REFERENCES nf2.payment_method (payment_code);

CREATE TABLE nf2.product_return AS
SELECT receipt_no, line_number, product_no, product_name, returned_at, quantity, reason
FROM nf1.product_return_log;

ALTER TABLE nf2.product_return
    ALTER COLUMN product_no SET NOT NULL,
    ALTER COLUMN product_name SET NOT NULL,
    ALTER COLUMN returned_at SET NOT NULL,
    ALTER COLUMN quantity SET NOT NULL,
    ALTER COLUMN reason SET NOT NULL,
    ADD CONSTRAINT pk_product_return PRIMARY KEY (receipt_no, line_number),
    ADD CONSTRAINT fk_product_return_receipt_line FOREIGN KEY (receipt_no, line_number) REFERENCES nf2.receipt_line (receipt_no, line_number);

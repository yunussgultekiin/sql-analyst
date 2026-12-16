CREATE SCHEMA retail;

COMMENT ON SCHEMA retail IS 'Third normal form: transitive dependencies (store -> city -> region, product -> brand -> origin country, receipt -> customer and campaign attributes) are split into their own tables.';

CREATE TABLE retail.region (
    region_id integer NOT NULL,
    name text NOT NULL
);

INSERT INTO retail.region (region_id, name)
SELECT ROW_NUMBER() OVER (ORDER BY region_name COLLATE "C"), region_name
FROM (
    SELECT region_name FROM nf2.store
    UNION
    SELECT region_name FROM nf2.customer
) AS source;

CREATE TABLE retail.city (
    city_id integer NOT NULL,
    region_id integer NOT NULL,
    name text NOT NULL
);

INSERT INTO retail.city (city_id, region_id, name)
SELECT ROW_NUMBER() OVER (ORDER BY source.city_name COLLATE "C"), region.region_id, source.city_name
FROM (
    SELECT city_name, region_name FROM nf2.store
    UNION
    SELECT city_name, region_name FROM nf2.customer
) AS source
JOIN retail.region AS region ON region.name = source.region_name;

CREATE TABLE retail.store (
    store_id integer NOT NULL,
    city_id integer NOT NULL,
    name text NOT NULL,
    store_type text NOT NULL,
    opened_on date NOT NULL,
    floor_area_m2 integer
);

INSERT INTO retail.store (store_id, city_id, name, store_type, opened_on, floor_area_m2)
SELECT s.store_no, city.city_id, s.store_name, s.store_type, s.opened_on, s.floor_area_m2
FROM nf2.store AS s
JOIN retail.city AS city ON city.name = s.city_name;

CREATE TABLE retail.category (
    category_id integer NOT NULL,
    name text NOT NULL
);

INSERT INTO retail.category (category_id, name)
SELECT ROW_NUMBER() OVER (ORDER BY category_name COLLATE "C"), category_name
FROM (
    SELECT category_name FROM nf2.product
    UNION
    SELECT category_name FROM nf2.campaign WHERE category_name IS NOT NULL
) AS source;

CREATE TABLE retail.brand (
    brand_id integer NOT NULL,
    name text NOT NULL,
    origin_country text NOT NULL
);

INSERT INTO retail.brand (brand_id, name, origin_country)
SELECT ROW_NUMBER() OVER (ORDER BY brand_name COLLATE "C"), brand_name, brand_origin_country
FROM (SELECT DISTINCT brand_name, brand_origin_country FROM nf2.product) AS source;

CREATE TABLE retail.product (
    product_id integer NOT NULL,
    category_id integer NOT NULL,
    brand_id integer NOT NULL,
    name text NOT NULL,
    list_price numeric(12, 2) NOT NULL,
    launched_on date NOT NULL
);

INSERT INTO retail.product (product_id, category_id, brand_id, name, list_price, launched_on)
SELECT p.product_no, category.category_id, brand.brand_id, p.product_name, p.list_price, p.launched_on
FROM nf2.product AS p
JOIN retail.category AS category ON category.name = p.category_name
JOIN retail.brand AS brand ON brand.name = p.brand_name;

CREATE TABLE retail.customer (
    customer_id integer NOT NULL,
    city_id integer NOT NULL,
    full_name text NOT NULL,
    email text NOT NULL,
    phone text NOT NULL,
    segment text NOT NULL,
    registered_on date NOT NULL
);

INSERT INTO retail.customer (customer_id, city_id, full_name, email, phone, segment, registered_on)
SELECT c.customer_no, city.city_id, c.full_name, c.email, c.phone, c.segment, c.registered_on
FROM nf2.customer AS c
JOIN retail.city AS city ON city.name = c.city_name;

CREATE TABLE retail.campaign (
    campaign_id integer NOT NULL,
    category_id integer,
    name text NOT NULL,
    discount_rate numeric(4, 3) NOT NULL,
    starts_on date NOT NULL,
    ends_on date NOT NULL
);

INSERT INTO retail.campaign (campaign_id, category_id, name, discount_rate, starts_on, ends_on)
SELECT ROW_NUMBER() OVER (ORDER BY c.starts_on, c.campaign_name COLLATE "C"), category.category_id, c.campaign_name, c.discount_rate, c.starts_on, c.ends_on
FROM nf2.campaign AS c
LEFT JOIN retail.category AS category ON category.name = c.category_name;

CREATE TABLE retail.payment_method (
    payment_method_id integer NOT NULL,
    code text NOT NULL,
    name text NOT NULL
);

INSERT INTO retail.payment_method (payment_method_id, code, name)
SELECT ROW_NUMBER() OVER (ORDER BY payment_code COLLATE "C"), payment_code, payment_name
FROM nf2.payment_method;

CREATE TABLE retail.receipt (
    receipt_id integer NOT NULL,
    store_id integer NOT NULL,
    customer_id integer,
    campaign_id integer,
    issued_at timestamp(0) NOT NULL
);

INSERT INTO retail.receipt (receipt_id, store_id, customer_id, campaign_id, issued_at)
SELECT r.receipt_no, r.store_no, r.customer_no, campaign.campaign_id, r.issued_at
FROM nf2.receipt AS r
LEFT JOIN retail.campaign AS campaign ON campaign.name = r.campaign_name;

CREATE TABLE retail.receipt_line (
    receipt_id integer NOT NULL,
    line_number integer NOT NULL,
    product_id integer NOT NULL,
    quantity integer NOT NULL,
    unit_price numeric(12, 2) NOT NULL,
    discount_amount numeric(12, 2) NOT NULL
);

INSERT INTO retail.receipt_line (receipt_id, line_number, product_id, quantity, unit_price, discount_amount)
SELECT receipt_no, line_number, product_no, quantity, unit_price, discount_amount
FROM nf2.receipt_line;

CREATE TABLE retail.payment (
    payment_id integer NOT NULL,
    receipt_id integer NOT NULL,
    payment_method_id integer NOT NULL,
    amount numeric(12, 2) NOT NULL,
    installment_count integer NOT NULL,
    is_contactless boolean NOT NULL
);

INSERT INTO retail.payment (payment_id, receipt_id, payment_method_id, amount, installment_count, is_contactless)
SELECT ROW_NUMBER() OVER (ORDER BY p.receipt_no, p.payment_seq), p.receipt_no, method.payment_method_id, p.amount, p.installment_count, p.is_contactless
FROM nf2.receipt_payment AS p
JOIN retail.payment_method AS method ON method.code = p.payment_code;

CREATE TABLE retail.product_return (
    product_return_id integer NOT NULL,
    receipt_id integer NOT NULL,
    line_number integer NOT NULL,
    returned_at timestamp(0) NOT NULL,
    quantity integer NOT NULL,
    reason text NOT NULL
);

INSERT INTO retail.product_return (product_return_id, receipt_id, line_number, returned_at, quantity, reason)
SELECT ROW_NUMBER() OVER (ORDER BY receipt_no, line_number), receipt_no, line_number, returned_at, quantity, reason
FROM nf2.product_return;

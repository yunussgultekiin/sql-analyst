CREATE SCHEMA raw;

COMMENT ON SCHEMA raw IS 'Unnormalized exports of the source systems exactly as delivered, including duplicates, multi-valued cells and inconsistent spellings.';

CREATE TABLE raw.store_registry (
    store_no integer,
    store_name text,
    store_type text,
    city_name text,
    region_name text,
    opened_on date,
    floor_area_m2 integer
);

CREATE TABLE raw.product_catalog (
    product_no integer,
    product_name text,
    category_name text,
    brand_name text,
    brand_origin_country text,
    list_price numeric(12, 2),
    launched_on date
);

CREATE TABLE raw.customer_registry (
    customer_no integer,
    full_name text,
    email text,
    phone text,
    segment text,
    city_name text,
    region_name text,
    registered_on date
);

CREATE TABLE raw.campaign_calendar (
    campaign_name text,
    discount_rate numeric(4, 3),
    starts_on date,
    ends_on date,
    category_name text
);

CREATE TABLE raw.payment_method_list (
    payment_code text,
    payment_name text
);

CREATE TABLE raw.sales_line (
    receipt_no integer,
    issued_at timestamp(0),
    store_no integer,
    store_name text,
    store_type text,
    city_name text,
    region_name text,
    customer_no integer,
    customer_name text,
    customer_phone text,
    campaign_name text,
    campaign_discount_rate numeric(4, 3),
    line_number integer,
    product_no integer,
    product_name text,
    category_name text,
    brand_name text,
    brand_origin_country text,
    list_price numeric(12, 2),
    quantity integer,
    unit_price numeric(12, 2),
    discount_amount numeric(12, 2),
    payments text
);

CREATE TABLE raw.product_return_log (
    receipt_no integer,
    line_number integer,
    product_no integer,
    product_name text,
    returned_at timestamp(0),
    quantity integer,
    reason text
);

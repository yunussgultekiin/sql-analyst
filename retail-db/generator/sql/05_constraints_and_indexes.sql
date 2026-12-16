ALTER TABLE retail.region
    ADD CONSTRAINT pk_region PRIMARY KEY (region_id),
    ADD CONSTRAINT uq_region_name UNIQUE (name);

ALTER TABLE retail.city
    ADD CONSTRAINT pk_city PRIMARY KEY (city_id),
    ADD CONSTRAINT uq_city_name UNIQUE (name),
    ADD CONSTRAINT fk_city_region FOREIGN KEY (region_id) REFERENCES retail.region (region_id);

ALTER TABLE retail.store
    ADD CONSTRAINT pk_store PRIMARY KEY (store_id),
    ADD CONSTRAINT uq_store_name UNIQUE (name),
    ADD CONSTRAINT fk_store_city FOREIGN KEY (city_id) REFERENCES retail.city (city_id),
    ADD CONSTRAINT ck_store_store_type CHECK (store_type IN ('physical', 'online')),
    ADD CONSTRAINT ck_store_floor_area_m2 CHECK ((store_type = 'physical' AND floor_area_m2 > 0) OR (store_type = 'online' AND floor_area_m2 IS NULL));

ALTER TABLE retail.category
    ADD CONSTRAINT pk_category PRIMARY KEY (category_id),
    ADD CONSTRAINT uq_category_name UNIQUE (name);

ALTER TABLE retail.brand
    ADD CONSTRAINT pk_brand PRIMARY KEY (brand_id),
    ADD CONSTRAINT uq_brand_name UNIQUE (name);

ALTER TABLE retail.product
    ADD CONSTRAINT pk_product PRIMARY KEY (product_id),
    ADD CONSTRAINT uq_product_name UNIQUE (name),
    ADD CONSTRAINT fk_product_category FOREIGN KEY (category_id) REFERENCES retail.category (category_id),
    ADD CONSTRAINT fk_product_brand FOREIGN KEY (brand_id) REFERENCES retail.brand (brand_id),
    ADD CONSTRAINT ck_product_list_price CHECK (list_price > 0);

ALTER TABLE retail.customer
    ADD CONSTRAINT pk_customer PRIMARY KEY (customer_id),
    ADD CONSTRAINT uq_customer_email UNIQUE (email),
    ADD CONSTRAINT uq_customer_phone UNIQUE (phone),
    ADD CONSTRAINT fk_customer_city FOREIGN KEY (city_id) REFERENCES retail.city (city_id),
    ADD CONSTRAINT ck_customer_segment CHECK (segment IN ('Bireysel', 'Premium', 'Kurumsal')),
    ADD CONSTRAINT ck_customer_email CHECK (email ~ '^[a-z0-9.]+@example\.(com|org)$'),
    ADD CONSTRAINT ck_customer_phone CHECK (phone ~ '^\+90 000 [0-9]{3} [0-9]{2} [0-9]{2}$');

ALTER TABLE retail.campaign
    ADD CONSTRAINT pk_campaign PRIMARY KEY (campaign_id),
    ADD CONSTRAINT uq_campaign_name UNIQUE (name),
    ADD CONSTRAINT fk_campaign_category FOREIGN KEY (category_id) REFERENCES retail.category (category_id),
    ADD CONSTRAINT ck_campaign_discount_rate CHECK (discount_rate > 0 AND discount_rate < 1),
    ADD CONSTRAINT ck_campaign_period CHECK (ends_on >= starts_on);

ALTER TABLE retail.payment_method
    ADD CONSTRAINT pk_payment_method PRIMARY KEY (payment_method_id),
    ADD CONSTRAINT uq_payment_method_code UNIQUE (code),
    ADD CONSTRAINT uq_payment_method_name UNIQUE (name);

ALTER TABLE retail.receipt
    ADD CONSTRAINT pk_receipt PRIMARY KEY (receipt_id),
    ADD CONSTRAINT fk_receipt_store FOREIGN KEY (store_id) REFERENCES retail.store (store_id),
    ADD CONSTRAINT fk_receipt_customer FOREIGN KEY (customer_id) REFERENCES retail.customer (customer_id),
    ADD CONSTRAINT fk_receipt_campaign FOREIGN KEY (campaign_id) REFERENCES retail.campaign (campaign_id);

ALTER TABLE retail.receipt_line
    ADD CONSTRAINT pk_receipt_line PRIMARY KEY (receipt_id, line_number),
    ADD CONSTRAINT uq_receipt_line_receipt_product UNIQUE (receipt_id, product_id),
    ADD CONSTRAINT fk_receipt_line_receipt FOREIGN KEY (receipt_id) REFERENCES retail.receipt (receipt_id),
    ADD CONSTRAINT fk_receipt_line_product FOREIGN KEY (product_id) REFERENCES retail.product (product_id),
    ADD CONSTRAINT ck_receipt_line_line_number CHECK (line_number > 0),
    ADD CONSTRAINT ck_receipt_line_quantity CHECK (quantity > 0),
    ADD CONSTRAINT ck_receipt_line_unit_price CHECK (unit_price > 0),
    ADD CONSTRAINT ck_receipt_line_discount_amount CHECK (discount_amount >= 0 AND discount_amount <= quantity * unit_price);

ALTER TABLE retail.payment
    ADD CONSTRAINT pk_payment PRIMARY KEY (payment_id),
    ADD CONSTRAINT fk_payment_receipt FOREIGN KEY (receipt_id) REFERENCES retail.receipt (receipt_id),
    ADD CONSTRAINT fk_payment_payment_method FOREIGN KEY (payment_method_id) REFERENCES retail.payment_method (payment_method_id),
    ADD CONSTRAINT ck_payment_amount CHECK (amount > 0),
    ADD CONSTRAINT ck_payment_installment_count CHECK (installment_count BETWEEN 1 AND 36);

ALTER TABLE retail.product_return
    ADD CONSTRAINT pk_product_return PRIMARY KEY (product_return_id),
    ADD CONSTRAINT uq_product_return_receipt_line UNIQUE (receipt_id, line_number),
    ADD CONSTRAINT fk_product_return_receipt_line FOREIGN KEY (receipt_id, line_number) REFERENCES retail.receipt_line (receipt_id, line_number),
    ADD CONSTRAINT ck_product_return_quantity CHECK (quantity > 0),
    ADD CONSTRAINT ck_product_return_reason CHECK (reason IN ('Arızalı ürün', 'Fikir değişikliği', 'Beklentiyi karşılamadı', 'Hasarlı teslimat', 'Yanlış ürün gönderimi'));

CREATE INDEX ix_city_region_id ON retail.city (region_id);
CREATE INDEX ix_store_city_id ON retail.store (city_id);
CREATE INDEX ix_product_category_id ON retail.product (category_id);
CREATE INDEX ix_product_brand_id ON retail.product (brand_id);
CREATE INDEX ix_customer_city_id ON retail.customer (city_id);
CREATE INDEX ix_campaign_category_id ON retail.campaign (category_id);
CREATE INDEX ix_receipt_store_id ON retail.receipt (store_id);
CREATE INDEX ix_receipt_customer_id ON retail.receipt (customer_id);
CREATE INDEX ix_receipt_campaign_id ON retail.receipt (campaign_id);
CREATE INDEX ix_receipt_issued_at ON retail.receipt (issued_at);
CREATE INDEX ix_receipt_line_product_id ON retail.receipt_line (product_id);
CREATE INDEX ix_payment_receipt_id ON retail.payment (receipt_id);
CREATE INDEX ix_payment_payment_method_id ON retail.payment (payment_method_id);
CREATE INDEX ix_product_return_returned_at ON retail.product_return (returned_at);

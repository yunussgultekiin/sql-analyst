CREATE TABLE region (
    region_id INT NOT NULL,
    name VARCHAR(50) NOT NULL,
    CONSTRAINT pk_region PRIMARY KEY (region_id)
);

CREATE TABLE city (
    city_id INT NOT NULL,
    region_id INT NOT NULL,
    name VARCHAR(50) NOT NULL,
    CONSTRAINT pk_city PRIMARY KEY (city_id),
    CONSTRAINT fk_city_region FOREIGN KEY (region_id) REFERENCES region (region_id)
);

CREATE TABLE customer (
    customer_id INT NOT NULL,
    city_id INT NOT NULL,
    full_name VARCHAR(100) NOT NULL,
    email VARCHAR(100) NOT NULL,
    segment VARCHAR(20) NOT NULL,
    CONSTRAINT pk_customer PRIMARY KEY (customer_id),
    CONSTRAINT uq_customer_email UNIQUE (email),
    CONSTRAINT fk_customer_city FOREIGN KEY (city_id) REFERENCES city (city_id)
);

CREATE TABLE tag (
    tag_id INT NOT NULL,
    name VARCHAR(30) NOT NULL,
    CONSTRAINT pk_tag PRIMARY KEY (tag_id)
);

CREATE TABLE customer_tag (
    customer_id INT NOT NULL,
    tag_id INT NOT NULL,
    CONSTRAINT pk_customer_tag PRIMARY KEY (customer_id, tag_id),
    CONSTRAINT fk_customer_tag_customer FOREIGN KEY (customer_id) REFERENCES customer (customer_id),
    CONSTRAINT fk_customer_tag_tag FOREIGN KEY (tag_id) REFERENCES tag (tag_id)
);

INSERT INTO region (region_id, name) VALUES (1, 'Marmara'), (2, 'Ege'), (3, 'Akdeniz');

INSERT INTO city (city_id, region_id, name) VALUES
    (1, 1, 'İstanbul'), (2, 1, 'Bursa'), (3, 2, 'İzmir'), (4, 2, 'Aydın'), (5, 3, 'Antalya'), (6, 3, 'Mersin');

INSERT INTO customer (customer_id, city_id, full_name, email, segment) VALUES
    (1, 1, 'Ada Yılmaz', 'ada@example.test', 'Bireysel'),
    (2, 1, 'Bora Kaya', 'bora@example.test', 'Kurumsal'),
    (3, 2, 'Cem Demir', 'cem@example.test', 'Bireysel'),
    (4, 3, 'Deniz Şahin', 'deniz@example.test', 'Premium'),
    (5, 3, 'Ece Çelik', 'ece@example.test', 'Bireysel'),
    (6, 4, 'Fırat Arslan', 'firat@example.test', 'Kurumsal'),
    (7, 5, 'Gül Doğan', 'gul@example.test', 'Premium'),
    (8, 6, 'Hakan Kılıç', 'hakan@example.test', 'Bireysel');

INSERT INTO tag (tag_id, name) VALUES (1, 'loyal'), (2, 'new'), (3, 'wholesale');

INSERT INTO customer_tag (customer_id, tag_id) VALUES (1, 1), (1, 2), (2, 3), (4, 1), (5, 2), (6, 3), (7, 1), (8, 2);

CREATE USER 'smoke_reader'@'%' IDENTIFIED BY 'Smoke_Reader_Pass1';
GRANT SELECT ON smoke.* TO 'smoke_reader'@'%';

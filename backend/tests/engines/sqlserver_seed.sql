IF DB_ID(N'smoke') IS NULL CREATE DATABASE smoke;
GO

IF SUSER_ID(N'smoke_reader') IS NULL CREATE LOGIN smoke_reader WITH PASSWORD = N'Smoke_Reader_Pass1', CHECK_POLICY = OFF;
GO

USE smoke;
GO

IF OBJECT_ID(N'dbo.customer_tag', N'U') IS NULL
BEGIN
    CREATE TABLE dbo.region (
        region_id INT NOT NULL,
        name NVARCHAR(50) NOT NULL,
        CONSTRAINT pk_region PRIMARY KEY (region_id)
    );

    CREATE TABLE dbo.city (
        city_id INT NOT NULL,
        region_id INT NOT NULL,
        name NVARCHAR(50) NOT NULL,
        CONSTRAINT pk_city PRIMARY KEY (city_id),
        CONSTRAINT fk_city_region FOREIGN KEY (region_id) REFERENCES dbo.region (region_id)
    );

    CREATE TABLE dbo.customer (
        customer_id INT NOT NULL,
        city_id INT NOT NULL,
        full_name NVARCHAR(100) NOT NULL,
        email NVARCHAR(100) NOT NULL,
        segment NVARCHAR(20) NOT NULL,
        CONSTRAINT pk_customer PRIMARY KEY (customer_id),
        CONSTRAINT uq_customer_email UNIQUE (email),
        CONSTRAINT fk_customer_city FOREIGN KEY (city_id) REFERENCES dbo.city (city_id)
    );

    CREATE TABLE dbo.tag (
        tag_id INT NOT NULL,
        name NVARCHAR(30) NOT NULL,
        CONSTRAINT pk_tag PRIMARY KEY (tag_id)
    );

    CREATE TABLE dbo.customer_tag (
        customer_id INT NOT NULL,
        tag_id INT NOT NULL,
        CONSTRAINT pk_customer_tag PRIMARY KEY (customer_id, tag_id),
        CONSTRAINT fk_customer_tag_customer FOREIGN KEY (customer_id) REFERENCES dbo.customer (customer_id),
        CONSTRAINT fk_customer_tag_tag FOREIGN KEY (tag_id) REFERENCES dbo.tag (tag_id)
    );

    INSERT INTO dbo.region (region_id, name) VALUES (1, N'Marmara'), (2, N'Ege'), (3, N'Akdeniz');

    INSERT INTO dbo.city (city_id, region_id, name) VALUES
        (1, 1, N'İstanbul'), (2, 1, N'Bursa'), (3, 2, N'İzmir'), (4, 2, N'Aydın'), (5, 3, N'Antalya'), (6, 3, N'Mersin');

    INSERT INTO dbo.customer (customer_id, city_id, full_name, email, segment) VALUES
        (1, 1, N'Ada Yılmaz', N'ada@example.test', N'Bireysel'),
        (2, 1, N'Bora Kaya', N'bora@example.test', N'Kurumsal'),
        (3, 2, N'Cem Demir', N'cem@example.test', N'Bireysel'),
        (4, 3, N'Deniz Şahin', N'deniz@example.test', N'Premium'),
        (5, 3, N'Ece Çelik', N'ece@example.test', N'Bireysel'),
        (6, 4, N'Fırat Arslan', N'firat@example.test', N'Kurumsal'),
        (7, 5, N'Gül Doğan', N'gul@example.test', N'Premium'),
        (8, 6, N'Hakan Kılıç', N'hakan@example.test', N'Bireysel');

    INSERT INTO dbo.tag (tag_id, name) VALUES (1, N'loyal'), (2, N'new'), (3, N'wholesale');

    INSERT INTO dbo.customer_tag (customer_id, tag_id) VALUES (1, 1), (1, 2), (2, 3), (4, 1), (5, 2), (6, 3), (7, 1), (8, 2);
END;
GO

IF USER_ID(N'smoke_reader') IS NULL CREATE USER smoke_reader FOR LOGIN smoke_reader;
GO

ALTER ROLE db_datareader ADD MEMBER smoke_reader;
GO

GRANT SHOWPLAN TO smoke_reader;
GO

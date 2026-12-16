\getenv app_db_name APP_DB_NAME
\getenv admin_user APP_DB_ADMIN_USER
\connect :"app_db_name"

SET ROLE :"admin_user";

INSERT INTO app.database_type (code, display_name, default_port, sql_dialect) VALUES
    ('postgresql', 'PostgreSQL', 5432, 'postgres'),
    ('mysql', 'MySQL', 3306, 'mysql'),
    ('mariadb', 'MariaDB', 3306, 'mysql'),
    ('sqlite', 'SQLite', NULL, 'sqlite'),
    ('sqlserver', 'Microsoft SQL Server', 1433, 'tsql');

RESET ROLE;

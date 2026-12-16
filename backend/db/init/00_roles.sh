#!/usr/bin/env bash
set -euo pipefail

psql --variable=ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres \
    --set=app_db_name="$APP_DB_NAME" \
    --set=admin_user="$APP_DB_ADMIN_USER" \
    --set=admin_password="$APP_DB_ADMIN_PASSWORD" \
    --set=backend_user="$APP_DB_BACKEND_USER" \
    --set=backend_password="$APP_DB_BACKEND_PASSWORD" \
    --set=agent_user="$APP_DB_AGENT_USER" \
    --set=agent_password="$APP_DB_AGENT_PASSWORD" <<'SQL'
CREATE ROLE :"admin_user" LOGIN PASSWORD :'admin_password';
CREATE ROLE :"backend_user" LOGIN PASSWORD :'backend_password' CONNECTION LIMIT 20;
CREATE ROLE :"agent_user" LOGIN PASSWORD :'agent_password' CONNECTION LIMIT 10;

ALTER ROLE :"agent_user" SET default_transaction_read_only = on;
ALTER ROLE :"agent_user" SET statement_timeout = '15s';
ALTER ROLE :"agent_user" SET idle_in_transaction_session_timeout = '30s';

CREATE DATABASE :"app_db_name" OWNER :"admin_user";
REVOKE ALL ON DATABASE :"app_db_name" FROM PUBLIC;
GRANT CONNECT ON DATABASE :"app_db_name" TO :"backend_user", :"agent_user";

\connect :"app_db_name"

CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA public;

REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO :"admin_user", :"backend_user", :"agent_user";

CREATE SCHEMA app AUTHORIZATION :"admin_user";
REVOKE ALL ON SCHEMA app FROM PUBLIC;
GRANT USAGE ON SCHEMA app TO :"backend_user", :"agent_user";

ALTER DEFAULT PRIVILEGES FOR ROLE :"admin_user" IN SCHEMA app REVOKE ALL ON TABLES FROM PUBLIC;
ALTER DEFAULT PRIVILEGES FOR ROLE :"admin_user" IN SCHEMA app GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO :"backend_user";
ALTER DEFAULT PRIVILEGES FOR ROLE :"admin_user" IN SCHEMA app GRANT USAGE, SELECT ON SEQUENCES TO :"backend_user";
SQL

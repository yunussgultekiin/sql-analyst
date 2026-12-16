#!/usr/bin/env bash
set -euo pipefail

psql --variable=ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
    --set=database_name="$POSTGRES_DB" \
    --set=admin_password="$RETAIL_DB_ADMIN_PASSWORD" \
    --set=analyst_password="$RETAIL_DB_ANALYST_PASSWORD" \
    --set=agent_password="$RETAIL_DB_NL2SQL_AGENT_PASSWORD" <<'SQL'
CREATE ROLE db_admin LOGIN PASSWORD :'admin_password';
CREATE ROLE analyst LOGIN PASSWORD :'analyst_password';
CREATE ROLE nl2sql_agent LOGIN PASSWORD :'agent_password' CONNECTION LIMIT 5;

ALTER ROLE nl2sql_agent SET statement_timeout = '15s';
ALTER ROLE nl2sql_agent SET idle_in_transaction_session_timeout = '30s';
ALTER ROLE nl2sql_agent SET default_transaction_read_only = on;

ALTER DATABASE :"database_name" OWNER TO db_admin;
REVOKE ALL ON DATABASE :"database_name" FROM PUBLIC;
GRANT CONNECT ON DATABASE :"database_name" TO analyst, nl2sql_agent;

REVOKE ALL ON SCHEMA public FROM PUBLIC;
SQL

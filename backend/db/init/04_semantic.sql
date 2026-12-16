\getenv app_db_name APP_DB_NAME
\getenv admin_user APP_DB_ADMIN_USER
\connect :"app_db_name"

SET ROLE :"admin_user";

ALTER TABLE app.table_card
    ADD COLUMN IF NOT EXISTS source text NOT NULL DEFAULT 'manual' CONSTRAINT ck_table_card_source CHECK (source IN ('manual', 'generated'));

ALTER TABLE app.sensitive_column
    ADD COLUMN IF NOT EXISTS source text NOT NULL DEFAULT 'manual' CONSTRAINT ck_sensitive_column_source CHECK (source IN ('manual', 'detected'));

ALTER TABLE app.connection_profile
    ADD COLUMN IF NOT EXISTS semantic_synced_at timestamptz;

RESET ROLE;

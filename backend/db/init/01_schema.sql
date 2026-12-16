\getenv app_db_name APP_DB_NAME
\getenv admin_user APP_DB_ADMIN_USER
\getenv agent_user APP_DB_AGENT_USER
\connect :"app_db_name"

SET ROLE :"admin_user";

CREATE TABLE app.database_type (
    database_type_id smallint GENERATED ALWAYS AS IDENTITY,
    code text NOT NULL,
    display_name text NOT NULL,
    default_port integer,
    sql_dialect text NOT NULL,
    CONSTRAINT pk_database_type PRIMARY KEY (database_type_id),
    CONSTRAINT uq_database_type_code UNIQUE (code),
    CONSTRAINT uq_database_type_display_name UNIQUE (display_name),
    CONSTRAINT ck_database_type_code CHECK (code IN ('postgresql', 'mysql', 'mariadb', 'sqlite', 'sqlserver')),
    CONSTRAINT ck_database_type_default_port CHECK (default_port BETWEEN 1 AND 65535)
);

CREATE TABLE app.connection_profile (
    connection_profile_id integer GENERATED ALWAYS AS IDENTITY,
    database_type_id smallint NOT NULL,
    name text NOT NULL,
    host text,
    port integer,
    database_name text NOT NULL,
    username text,
    encrypted_password bytea,
    is_read_only boolean NOT NULL DEFAULT true,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT pk_connection_profile PRIMARY KEY (connection_profile_id),
    CONSTRAINT fk_connection_profile_database_type FOREIGN KEY (database_type_id) REFERENCES app.database_type (database_type_id),
    CONSTRAINT uq_connection_profile_name UNIQUE (name),
    CONSTRAINT ck_connection_profile_port CHECK (port BETWEEN 1 AND 65535),
    CONSTRAINT ck_connection_profile_host_port CHECK ((host IS NULL) = (port IS NULL)),
    CONSTRAINT ck_connection_profile_updated_at CHECK (updated_at >= created_at)
);

CREATE TABLE app.query_history (
    query_history_id bigint GENERATED ALWAYS AS IDENTITY,
    connection_profile_id integer NOT NULL,
    source text NOT NULL,
    question text,
    sql_text text NOT NULL,
    status text NOT NULL,
    row_count integer,
    duration_ms integer,
    error_message text,
    executed_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT pk_query_history PRIMARY KEY (query_history_id),
    CONSTRAINT fk_query_history_connection_profile FOREIGN KEY (connection_profile_id) REFERENCES app.connection_profile (connection_profile_id) ON DELETE CASCADE,
    CONSTRAINT ck_query_history_source CHECK (source IN ('manual', 'agent')),
    CONSTRAINT ck_query_history_status CHECK (status IN ('succeeded', 'failed', 'rejected', 'timed_out')),
    CONSTRAINT ck_query_history_question CHECK (source = 'manual' OR question IS NOT NULL),
    CONSTRAINT ck_query_history_row_count CHECK (row_count >= 0),
    CONSTRAINT ck_query_history_duration_ms CHECK (duration_ms >= 0),
    CONSTRAINT ck_query_history_error_message CHECK ((status = 'succeeded') = (error_message IS NULL))
);

CREATE INDEX ix_query_history_connection_profile_executed_at ON app.query_history (connection_profile_id, executed_at DESC);

CREATE TABLE app.validation_result (
    validation_result_id bigint GENERATED ALWAYS AS IDENTITY,
    query_history_id bigint NOT NULL,
    rule_code text NOT NULL,
    passed boolean NOT NULL,
    message text NOT NULL,
    CONSTRAINT pk_validation_result PRIMARY KEY (validation_result_id),
    CONSTRAINT fk_validation_result_query_history FOREIGN KEY (query_history_id) REFERENCES app.query_history (query_history_id) ON DELETE CASCADE,
    CONSTRAINT uq_validation_result_query_history_rule UNIQUE (query_history_id, rule_code),
    CONSTRAINT ck_validation_result_rule_code CHECK (rule_code IN ('single_statement', 'read_only', 'known_objects', 'sensitive_columns', 'row_limit', 'explain_cost'))
);

CREATE TABLE app.table_card (
    table_card_id integer GENERATED ALWAYS AS IDENTITY,
    connection_profile_id integer NOT NULL,
    schema_name text NOT NULL,
    table_name text NOT NULL,
    summary text NOT NULL,
    grain text NOT NULL,
    estimated_row_count bigint,
    CONSTRAINT pk_table_card PRIMARY KEY (table_card_id),
    CONSTRAINT fk_table_card_connection_profile FOREIGN KEY (connection_profile_id) REFERENCES app.connection_profile (connection_profile_id) ON DELETE CASCADE,
    CONSTRAINT uq_table_card_profile_table UNIQUE (connection_profile_id, schema_name, table_name),
    CONSTRAINT ck_table_card_estimated_row_count CHECK (estimated_row_count >= 0)
);

CREATE TABLE app.glossary_term (
    glossary_term_id integer GENERATED ALWAYS AS IDENTITY,
    connection_profile_id integer NOT NULL,
    term text NOT NULL,
    definition text NOT NULL,
    sql_expression text,
    CONSTRAINT pk_glossary_term PRIMARY KEY (glossary_term_id),
    CONSTRAINT fk_glossary_term_connection_profile FOREIGN KEY (connection_profile_id) REFERENCES app.connection_profile (connection_profile_id) ON DELETE CASCADE,
    CONSTRAINT uq_glossary_term_profile_term UNIQUE (connection_profile_id, term)
);

CREATE TABLE app.example_query (
    example_query_id integer GENERATED ALWAYS AS IDENTITY,
    connection_profile_id integer NOT NULL,
    question text NOT NULL,
    sql_text text NOT NULL,
    CONSTRAINT pk_example_query PRIMARY KEY (example_query_id),
    CONSTRAINT fk_example_query_connection_profile FOREIGN KEY (connection_profile_id) REFERENCES app.connection_profile (connection_profile_id) ON DELETE CASCADE,
    CONSTRAINT uq_example_query_profile_question UNIQUE (connection_profile_id, question)
);

CREATE TABLE app.sensitive_column (
    sensitive_column_id integer GENERATED ALWAYS AS IDENTITY,
    table_card_id integer NOT NULL,
    column_name text NOT NULL,
    sensitivity text NOT NULL,
    reason text NOT NULL,
    CONSTRAINT pk_sensitive_column PRIMARY KEY (sensitive_column_id),
    CONSTRAINT fk_sensitive_column_table_card FOREIGN KEY (table_card_id) REFERENCES app.table_card (table_card_id) ON DELETE CASCADE,
    CONSTRAINT uq_sensitive_column_table_column UNIQUE (table_card_id, column_name),
    CONSTRAINT ck_sensitive_column_sensitivity CHECK (sensitivity IN ('personal_data', 'confidential'))
);

CREATE TABLE app.embedding_model (
    embedding_model_id smallint GENERATED ALWAYS AS IDENTITY,
    provider text NOT NULL,
    name text NOT NULL,
    dimensions integer NOT NULL,
    distance_metric text NOT NULL,
    CONSTRAINT pk_embedding_model PRIMARY KEY (embedding_model_id),
    CONSTRAINT uq_embedding_model_provider_name UNIQUE (provider, name),
    CONSTRAINT ck_embedding_model_dimensions CHECK (dimensions = 1024),
    CONSTRAINT ck_embedding_model_distance_metric CHECK (distance_metric = 'cosine')
);

CREATE TABLE app.table_card_embedding (
    table_card_id integer NOT NULL,
    embedding_model_id smallint NOT NULL,
    embedding vector(1024) NOT NULL,
    embedded_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT pk_table_card_embedding PRIMARY KEY (table_card_id, embedding_model_id),
    CONSTRAINT fk_table_card_embedding_table_card FOREIGN KEY (table_card_id) REFERENCES app.table_card (table_card_id) ON DELETE CASCADE,
    CONSTRAINT fk_table_card_embedding_embedding_model FOREIGN KEY (embedding_model_id) REFERENCES app.embedding_model (embedding_model_id)
);

CREATE TABLE app.glossary_term_embedding (
    glossary_term_id integer NOT NULL,
    embedding_model_id smallint NOT NULL,
    embedding vector(1024) NOT NULL,
    embedded_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT pk_glossary_term_embedding PRIMARY KEY (glossary_term_id, embedding_model_id),
    CONSTRAINT fk_glossary_term_embedding_glossary_term FOREIGN KEY (glossary_term_id) REFERENCES app.glossary_term (glossary_term_id) ON DELETE CASCADE,
    CONSTRAINT fk_glossary_term_embedding_embedding_model FOREIGN KEY (embedding_model_id) REFERENCES app.embedding_model (embedding_model_id)
);

CREATE TABLE app.example_query_embedding (
    example_query_id integer NOT NULL,
    embedding_model_id smallint NOT NULL,
    embedding vector(1024) NOT NULL,
    embedded_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT pk_example_query_embedding PRIMARY KEY (example_query_id, embedding_model_id),
    CONSTRAINT fk_example_query_embedding_example_query FOREIGN KEY (example_query_id) REFERENCES app.example_query (example_query_id) ON DELETE CASCADE,
    CONSTRAINT fk_example_query_embedding_embedding_model FOREIGN KEY (embedding_model_id) REFERENCES app.embedding_model (embedding_model_id)
);

CREATE INDEX ix_connection_profile_database_type ON app.connection_profile (database_type_id);
CREATE INDEX ix_table_card_connection_profile ON app.table_card (connection_profile_id);
CREATE INDEX ix_glossary_term_connection_profile ON app.glossary_term (connection_profile_id);
CREATE INDEX ix_example_query_connection_profile ON app.example_query (connection_profile_id);
CREATE INDEX ix_table_card_embedding_embedding_model ON app.table_card_embedding (embedding_model_id);
CREATE INDEX ix_glossary_term_embedding_embedding_model ON app.glossary_term_embedding (embedding_model_id);
CREATE INDEX ix_example_query_embedding_embedding_model ON app.example_query_embedding (embedding_model_id);

CREATE INDEX ix_table_card_embedding_hnsw ON app.table_card_embedding USING hnsw (embedding vector_cosine_ops);
CREATE INDEX ix_glossary_term_embedding_hnsw ON app.glossary_term_embedding USING hnsw (embedding vector_cosine_ops);
CREATE INDEX ix_example_query_embedding_hnsw ON app.example_query_embedding USING hnsw (embedding vector_cosine_ops);

GRANT SELECT ON
    app.table_card,
    app.glossary_term,
    app.example_query,
    app.sensitive_column,
    app.embedding_model,
    app.table_card_embedding,
    app.glossary_term_embedding,
    app.example_query_embedding
TO :"agent_user";

RESET ROLE;

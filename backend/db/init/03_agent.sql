\getenv app_db_name APP_DB_NAME
\getenv admin_user APP_DB_ADMIN_USER
\connect :"app_db_name"

SET ROLE :"admin_user";

CREATE TABLE IF NOT EXISTS app.agent_run (
    agent_run_id bigint GENERATED ALWAYS AS IDENTITY,
    connection_profile_id integer NOT NULL,
    question text NOT NULL,
    outcome text NOT NULL,
    provider text NOT NULL,
    model text NOT NULL,
    prompt_tokens integer NOT NULL,
    completion_tokens integer NOT NULL,
    latency_ms integer NOT NULL,
    attempts smallint NOT NULL,
    query_history_id bigint,
    created_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT pk_agent_run PRIMARY KEY (agent_run_id),
    CONSTRAINT fk_agent_run_connection_profile FOREIGN KEY (connection_profile_id) REFERENCES app.connection_profile (connection_profile_id) ON DELETE CASCADE,
    CONSTRAINT fk_agent_run_query_history FOREIGN KEY (query_history_id) REFERENCES app.query_history (query_history_id) ON DELETE SET NULL,
    CONSTRAINT uq_agent_run_query_history UNIQUE (query_history_id),
    CONSTRAINT ck_agent_run_outcome CHECK (outcome IN ('sql', 'clarification', 'refusal', 'error')),
    CONSTRAINT ck_agent_run_prompt_tokens CHECK (prompt_tokens >= 0),
    CONSTRAINT ck_agent_run_completion_tokens CHECK (completion_tokens >= 0),
    CONSTRAINT ck_agent_run_latency_ms CHECK (latency_ms >= 0),
    CONSTRAINT ck_agent_run_attempts CHECK (attempts >= 0)
);

CREATE INDEX IF NOT EXISTS ix_agent_run_connection_profile_created_at ON app.agent_run (connection_profile_id, created_at DESC);

RESET ROLE;

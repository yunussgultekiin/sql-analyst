# SQL Analyst

A web application that turns Turkish or English questions into read-only SQL, validates and runs the query on the user's own database, and explains the result with a table, a chart and short findings.

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

## Highlights

- **Read-only by design.** Every query passes six validation rules before it reaches the database. Each engine also runs it in a read-only session, and the demo database adds role and column grants on top.
- **Five database engines.** PostgreSQL, MySQL, MariaDB, SQLite and Microsoft SQL Server sit behind one adapter protocol, with shared error classification.
- **LangGraph agent with self-correction.** A `retrieve → generate → explain` graph sends rejected SQL and the validator's messages back to the model, for up to 3 attempts.
- **Semantic layer and RAG.** Table cards, glossary terms and example queries are embedded with `intfloat/multilingual-e5-large` (1024 dimensions) and searched in pgvector with HNSW indexes.
- **Measured accuracy.** On a 40-question bilingual set, DeepSeek `deepseek-v4.1-flash` answered 29 of 32 answerable questions correctly (90.6%) and refused all 8 adversarial questions.
- **Tested end to end.** 490 backend, 53 unit and 53 Playwright tests. The Playwright tests run on an isolated Docker stack with a fake language model.

## Overview

The user picks a saved connection and either asks a question (the **Ask** tab) or writes SQL (the **SQL** tab). A question goes through the agent, which writes one SELECT statement. SQL from either tab then follows the same path: validation, execution with a row limit, analysis and history.

```mermaid
flowchart TD
    question["Question in Turkish or English<br/>plus the last 3 turns (question and SQL only)"]
    manual["SQL written in the SQL tab"]
    retrieve["retrieve<br/>embed the question, search table cards, glossary terms and examples<br/>read schema context with sample column values"]
    generate["generate<br/>language model returns JSON: sql, clarification or refusal"]
    explain["explain<br/>the validator checks the SQL and the target database returns the query plan"]
    retry{"Validation passed?"}
    stop["Clarification, refusal or error<br/>shown to the user, nothing runs"]
    validate["Validation<br/>single_statement, read_only, known_objects,<br/>sensitive_columns, explain_cost"]
    execute["Execution<br/>read-only session, statement timeout, MAX_ROWS limit, row_limit rule"]
    analysis["Analysis<br/>column roles, KPIs, findings, chart<br/>in the language of the question"]
    history["Query history<br/>status, duration, validation results, agent run"]

    question --> retrieve --> generate
    generate -->|sql| explain --> retry
    retry -->|"no, attempt < 3"| generate
    generate -->|"clarification / refusal"| stop
    retry -->|yes| validate
    manual --> validate
    validate --> execute --> analysis --> history
```

The language model only ever sees the schema, sample values of non-sensitive text columns, the semantic layer and earlier questions and SQL. Query results stay in the backend and the browser.

## Architecture

Four containers in two Docker Compose projects. `docker-compose.yml` (project `sql-analyst`) holds the application. `retail-db/docker-compose.yml` (project `sql-analyst-data`) holds the demo database, so the application can be reset without losing the generated data and the other way around.

```mermaid
flowchart TD
    browser["Browser"]
    frontend["frontend (127.0.0.1:3000)<br/>Next.js, React, Monaco, React Flow<br/>app/api/[...path]/route.ts proxies /api/* to the backend"]
    backend["backend (127.0.0.1:8000)<br/>FastAPI<br/>connections, catalog, validation, execution,<br/>analysis, semantic layer, history,<br/>NL2SQL agent (LangGraph, OpenAI-compatible client, fastembed)"]
    appdb["app-db (127.0.0.1:5434)<br/>PostgreSQL 16 + pgvector<br/>schema app"]
    target["Target databases<br/>PostgreSQL, MySQL, MariaDB, SQLite, SQL Server"]
    retail["retail-db (127.0.0.1:5433)<br/>PostgreSQL 16, simulated 2025 retail data<br/>compose project sql-analyst-data"]
    llm["Language model API<br/>OPENAI_BASE_URL"]

    browser -->|HTTP| frontend
    frontend -->|"REST and SSE, BACKEND_INTERNAL_URL"| backend
    backend -->|"read-write, role APP_DB_BACKEND_USER"| appdb
    backend -->|"semantic search, read-only role APP_DB_AGENT_USER"| appdb
    backend -->|"read-only sessions, host.docker.internal for local ports"| target
    target -.- retail
    backend -->|chat completions| llm
```

| Service | Image or build | Port | Role |
|---|---|---|---|
| `frontend` | `frontend/Dockerfile` (Node 24.22.3) | `127.0.0.1:${FRONTEND_PORT}` → 3000 | User interface and `/api/*` proxy |
| `backend` | `backend/Dockerfile` (Python 3.14.10) | `127.0.0.1:${BACKEND_PORT}` → 8000 | API, the only service that connects to target databases, NL2SQL agent, embeddings, LLM calls |
| `app-db` | `pgvector/pgvector:0.8.7-pg16-trixie` | `127.0.0.1:${APP_DB_PORT}` → 5432 | Connections, history, semantic layer, embeddings |
| `retail-db` | `postgres:16.16-trixie` | `127.0.0.1:${RETAIL_DB_PORT}` → 5432 | Demo target database |

All published ports bind to `127.0.0.1`. `backend` resolves `host.docker.internal` through `extra_hosts: host-gateway`, which is how a container reaches `retail-db` or any other database on the host.

### The Agent Inside the Backend

The NL2SQL agent is a module of the backend (`backend/app/agent/`), called in the same process. It keeps the boundaries it had as a separate service:

- **Target databases.** The agent reaches a target database only through `backend/app/agent/tools.py`: `open_agent_target` opens the adapter and reads the catalog once per question, `schema_context` reads column samples, and `explain` runs `plan_query` with source `agent`, so model SQL meets the same validator as user SQL. The agent itself never runs a query.
- **app-db.** Semantic search (`backend/app/agent/semantic.py:SemanticStore`) connects with its own role `APP_DB_AGENT_USER`, which is read-only by default (`default_transaction_read_only = on`) and can only SELECT the semantic layer and embedding tables.
- **SQL mode works without a model.** When the model is not configured or not reachable, `GET /agent/status` reports `available: false`, the menu shows "Offline", the Ask input shows "The model is offline. You can still use the SQL tab." and every SQL feature keeps working. `/nl2sql` answers with an SSE `error` event, and `/connections/{id}/index` answers 503 when the embedding model cannot be loaded.
- **Embedding model.** `backend/app/agent/embedding.py:Embedder` loads the ONNX model on first use, not at start-up, so the backend starts in seconds and SQL mode never waits for it. The model is cached in the `embedding-cache` volume (`/cache`), so it downloads once.

### Request Flow

| From | To | Endpoint | Purpose |
|---|---|---|---|
| frontend | backend | `GET /database-types`, `GET/POST/PATCH/DELETE /connections`, `POST /connections/test` | Manage connections |
| frontend | backend | `GET /connections/{id}/schema`, `GET /connections/{id}/er` | Catalog, Data Dictionary, table counts and ER diagram |
| frontend | backend | `GET /connections/{id}/semantic` | Protected columns and the first 3 saved example questions |
| frontend | backend | `POST /connections/{id}/index` | Sync the semantic layer and embed it ("Preparing schema…") |
| frontend | backend | `GET /agent/status` | Model name and Online or Offline, polled every 30 s |
| frontend | backend | `POST /nl2sql` | Question to SQL, streamed as SSE |
| frontend | backend | `POST /queries/run` | Validate, run and analyze one statement |
| frontend | backend | `GET /history`, `GET /history/{id}`, `POST /history/{id}/save-example` | History and examples |

## Tech Stack

| Layer | Technology |
|---|---|
| **Frontend** | Next.js 16.5.0, React 19.3.1, TypeScript, CSS Modules, Monaco Editor 0.58.0 (`@monaco-editor/react` 4.7.0), `@xyflow/react` 13.0.3, elkjs 0.12.2, openapi-typescript 7.13.0 |
| **Backend** | Python 3.14, FastAPI 0.165.2, Pydantic Settings, psycopg 3.3.9 with psycopg-pool, sqlglot 30.38.0, cryptography 51.0.1 (Fernet), pandas 3.1.2, NumPy 2.5.5, SciPy 1.18.1, Matplotlib 3.11.2, seaborn 0.13.2, httpx 0.29.0, PyMySQL 1.2.4, pymssql 2.4.7 |
| **Agent (in the backend)** | LangGraph 1.2.25, openai 3.65.0, fastembed 0.9.1, pgvector 0.5.1 |
| **Databases** | PostgreSQL 16 with pgvector 0.8.7 (app-db), PostgreSQL 16.16 (retail-db) |
| **Data generator** | NumPy 2.5.5, Faker 40.63.0, psycopg 3.3.9, graphviz 0.21 |
| **Testing** | pytest 9.2.0, Vitest 5.1.2, Playwright 1.66.0, ESLint |
| **Infrastructure** | Docker, Docker Compose |

## Security Model

Only SELECT statements run. Safety does not rely on the model behaving: every statement, from the model or from the SQL tab, goes through the same validator, and the database session is read-only regardless.

### Validation Rules

`backend/app/queries/runner.py:plan_query` runs the rules in order and stops at the first failing stage. Each result is stored in `app.validation_result` and shown under **Details → Checks**.

| Rule | Implementation | What it does | Error code on failure |
|---|---|---|---|
| `single_statement` | `backend/app/queries/validator.py:check_single_statement` | Parses the SQL with sqlglot in the connection's dialect. Rejects empty input, parse errors and more than one statement. | `syntax_error` |
| `read_only` | `backend/app/queries/validator.py:check_read_only` | The statement must be a SELECT or a set operation (`UNION`, `INTERSECT`, `EXCEPT`). Rejects any `Insert`, `Update`, `Delete`, `Merge`, `Create`, `Drop`, `Alter`, `TruncateTable`, `Command`, `Grant`, `Revoke`, `Copy`, `Set`, `Into` or `Lock` node anywhere in the tree, and the functions listed below. | `read_only` |
| `known_objects` | `backend/app/queries/validator.py:check_known_objects` | Resolves every table against the catalog and the search path. Suggests up to 3 candidates ("did you mean …?"). Then qualifies all columns with sqlglot's `qualify` and `validate_qualify_columns`. | `unknown_object` |
| `sensitive_columns` | `backend/app/queries/validator.py:check_sensitive_columns` | Rejects a reference to a column flagged in `app.sensitive_column`. Applies to agent queries; manual queries are recorded as "Not checked for manual queries". | `sensitive_column` |
| `explain_cost` | `backend/app/queries/runner.py:plan_query` | Asks the engine for the query plan. "Query plan checked" or "Query plan could not be checked". | the classified database error |
| `row_limit` | `backend/app/queries/runner.py:row_limit_result` | After execution: "Returned {count} row(s)", or "Result truncated to the first {MAX_ROWS} rows". | none (result is kept) |

Forbidden functions (`FORBIDDEN_FUNCTIONS`): `pg_sleep`, `pg_read_file`, `pg_read_binary_file`, `pg_ls_dir`, `lo_import`, `lo_export`, `dblink`, `pg_terminate_backend`, `pg_cancel_backend`, `set_config`, `nextval`, `setval`, `sleep`, `benchmark`, `load_file`, `load_extension`, `xp_cmdshell`, `openrowset`, `opendatasource`.

For dialects that sqlglot treats as case-insensitive (SQLite and T-SQL), table and column names are compared case-insensitively. Query statuses are `succeeded`, `failed`, `rejected` and `timed_out`.

### Read-Only Sessions

Validation is the first barrier. The engine session is the second.

| Engine | Read-only mechanism | Timeout |
|---|---|---|
| PostgreSQL | `connection.read_only = True` | `statement_timeout` in milliseconds |
| MySQL / MariaDB | `START TRANSACTION READ ONLY`, then `ROLLBACK` | `max_execution_time` (MySQL, ms) / `max_statement_time` (MariaDB, s) |
| SQLite | URI `file:{path}?mode=ro` and `PRAGMA query_only = ON` | Progress handler checked every 1000 instructions |
| SQL Server | The statement's transaction is rolled back, never committed | pymssql `timeout` |

### Database Roles

**app-db** (`backend/db/init/00_roles.sh`, `backend/db/init/01_schema.sql`):

| Role variable | Rights |
|---|---|
| `APP_DB_ADMIN_USER` | Owns schema `app` and runs the init scripts |
| `APP_DB_BACKEND_USER` | SELECT, INSERT, UPDATE, DELETE on schema `app`, connection limit 20 |
| `APP_DB_AGENT_USER` | SELECT on the 8 semantic layer and embedding tables only, connection limit 10, `default_transaction_read_only = on`, `statement_timeout = 15s`, `idle_in_transaction_session_timeout = 30s` |

**retail-db** (`retail-db/init/00_roles.sh`, `retail-db/generator/sql/06_roles_and_grants.sql`):

| Role | Rights |
|---|---|
| `db_admin` | Builds the schemas during generation |
| `analyst` | SELECT on every table in schema `retail` |
| `nl2sql_agent` | SELECT on 12 tables, and on `retail.customer` only the columns `customer_id`, `city_id`, `full_name`, `segment`, `registered_on`. Connection limit 5, `statement_timeout = 15s`, `idle_in_transaction_session_timeout = 30s`, `default_transaction_read_only = on` |

With `nl2sql_agent`, `customer.email` and `customer.phone` stay visible in the catalog but cannot be read. A manual `SELECT email FROM retail.customer` passes validation and is then refused by PostgreSQL with `permission_denied`.

### Sensitive Columns

A column is sensitive when it has a row in `app.sensitive_column`, either written by hand (`source = 'manual'`) or detected from its name (`source = 'detected'`, see [Sensitive Column Detection](#sensitive-column-detection)). A sensitive column is:

- marked `SENSITIVE (never use)` in the prompt, and the system prompt tells the model to refuse a question that needs it;
- never sampled for example values;
- rejected by the `sensitive_columns` rule when it appears in agent SQL, in any clause.

### What Reaches the Language Model

| Sent to the model | Never sent to the model |
|---|---|
| Dialect and the question's language | Query result rows |
| Selected tables: columns, types, primary key, nullability, foreign keys | Values of sensitive columns |
| Up to 20 distinct values of non-sensitive text columns | Connection host, user and password |
| Up to 5 table cards, 5 glossary terms and 3 example queries | The query plan |
| The last 3 turns: question and SQL only | Earlier answers, analyses and charts |
| On a retry: the rejected SQL and the validator's messages | |

### Stored Passwords

Connection passwords are encrypted with Fernet using `APP_ENCRYPTION_KEY` (`backend/app/dependencies.py:PasswordCipher`) and stored in `app.connection_profile.encrypted_password` (`bytea`). The API returns only `has_password`. When a connection is edited and the password field is left empty, the saved password is kept; it must be entered again when the server, port or user changes.

## NL2SQL Agent

The agent is a LangGraph `StateGraph` with three nodes (`backend/app/agent/flow.py:build_graph`).

```mermaid
flowchart TD
    start(["START"])
    retrieve["retrieve<br/>Finding relevant tables, terms and examples"]
    generate["generate<br/>Writing SQL with the language model"]
    explain["explain<br/>Validating SQL and checking the execution plan"]
    finish(["END<br/>sql_ready, clarification, refusal or error"])

    start --> retrieve
    retrieve -->|context loaded| generate
    retrieve -->|target database or search error| finish
    generate -->|"kind = sql"| explain
    generate -->|"invalid JSON, attempt < 3"| generate
    generate -->|"clarification, refusal, LLM error, or 3rd invalid reply"| finish
    explain -->|"rejected, attempt < 3"| generate
    explain -->|"passed, or 3rd rejection"| finish
```

| Node | Implementation | Work |
|---|---|---|
| `retrieve` | `backend/app/agent/flow.py:AgentNodes.retrieve` | Opens the target (`backend/app/agent/tools.py:open_agent_target`, catalog read once per question), embeds the latest earlier question and the current question with the `query: ` prefix, searches the semantic layer, selects tables and reads the schema context |
| `generate` | `backend/app/agent/flow.py:AgentNodes.generate` | Builds the prompt (`backend/app/agent/prompts.py:build_user_prompt`), calls the model with `response_format = json_object` and parses the reply (`backend/app/agent/prompts.py:parse_generation`) |
| `explain` | `backend/app/agent/flow.py:AgentNodes.explain` | Calls `backend/app/agent/tools.py:explain`, which runs `plan_query` with source `agent` and the catalog read in `retrieve`. Nothing is written to the history. Failed rule messages and the database error become the issues for the next attempt; the `explain_cost` message is left out |

### Language Model Access

The agent talks to the model only through the OpenAI Chat Completions API format (`backend/app/agent/llm.py:OpenAIClient`, openai SDK). Many providers offer an OpenAI-compatible endpoint, so a different model or provider only needs other values for `OPENAI_BASE_URL`, `OPENAI_API_KEY` and `OPENAI_MODEL`, with no code change. The reported evaluation uses DeepSeek's `deepseek-v4.1-flash`, served by the model provider through an OpenAI-compatible endpoint. For this reason the stored provider is always `openai`: it names the API format, not the company.

### Attempts

`MAX_ATTEMPTS = 3`. An attempt is one model call. A reply that is not valid JSON, or SQL that fails validation, is sent back with the problems listed under "Rejected SQL" and "Problems". After the third failure the stream ends with an `error` event: "The generated SQL did not pass validation after 3 attempts: …". On a retry the step is named `generate #2` and the UI shows "Writing SQL again".

### Table Selection

`backend/app/agent/flow.py:select_tables` keeps the prompt bounded:

- **30 tables or fewer** (`MAX_FULL_SCHEMA_TABLES`): every table goes into the prompt.
- **More than 30:** only the tables of the retrieved table cards, plus junction tables whose foreign keys reference at least 2 of them. Without any retrieved card, the first 30 tables are used.

### Conversation Memory

- The browser keeps the session in memory, with up to 20 turns on screen (`frontend/components/workspace/session.ts`).
- Each new question carries the last 3 finished Ask turns (`MAX_PREVIOUS_TURNS = 3`) that produced SQL or a clarification. Only the question and the SQL are sent. A clarification turn is sent with "none, the question needed a clarification".
- The agent validates the limit again (`backend/app/agent/schemas.py:Nl2SqlRequest`, `max_length = 3`).
- Nothing is stored on the server between questions. **New chat** clears the turns.

### Language Detection

`backend/app/agent/flow.py:detect_language` returns `tr` when the question has a Turkish character (`çğıöşü` and their capitals) or a word from a Turkish word list. A question of 5 words or fewer without these signals keeps the language of the earlier turns (so a short follow-up such as "and in 2024?" keeps the conversation's language). Otherwise it returns `en`. The prompt asks the model to write clarifications and refusals in that language.

Every final event carries the detected `language` (`en` or `tr`). The browser keeps the last one for the session and sends it with `POST /queries/run` (`QueryRequest.language`, default `en`), also for SQL typed in the SQL tab; before the first question it is `en`. The analysis then writes KPI labels, findings, chart titles, notes, axis names and month names in that language (`backend/app/analysis/texts.py`). Error messages, checks and the rest of the UI stay in English, and numbers always use the `1,234.5` format.

### Sample Column Values

`backend/app/agent/tools.py:schema_context` attaches example values to each column so the model can match literals like `'Premium'` or `'physical'`. `backend/app/agent/tools.py:sample_values` reads `SELECT DISTINCT` values only for text-like types (`char`, `text`, `clob`, `string`, `enum`) of non-sensitive columns, and keeps them only when there are at most 20 (`MAX_COLUMN_VALUES`). A column that the role cannot read is skipped.

### Clarification and Refusal

The system prompt asks for one JSON object with `kind` set to `sql`, `clarification` or `refusal`. The model refuses requests that change data or the schema, or that need a sensitive column. It asks one short question when the schema cannot resolve an ambiguity. A clarification turn shows "Needs an answer"; a refusal shows "Not answered". Neither runs any SQL. The answer to a clarification is sent as the next question, with the clarification turn in its history.

### Timeouts

| Setting | Default | Applies to |
|---|---|---|
| `nl2sql_timeout_seconds` (`NL2SQL_TIMEOUT_SECONDS`) | 300 | One question; checked before every model call ("The agent did not finish within 300 seconds.") |
| `llm_timeout_seconds` | (300 − 30) / 3 = 90 | One model call (`max_retries = 0`). Derived from the question timeout, a 30 s reserve and `MAX_ATTEMPTS`, so 3 attempts always fit |
| `STATUS_TIMEOUT_SECONDS` | 1.5 | Model check (`models.list`) for `GET /agent/status` |
| `statement_timeout` of `APP_DB_AGENT_USER` | 15 s | Semantic search in app-db |

When `OPENAI_API_KEY` or `OPENAI_MODEL` is empty, `/nl2sql` immediately returns an `error` event: "No language model is configured. Set OPENAI_API_KEY and OPENAI_MODEL."

### SSE Events

`POST /nl2sql` responds with `text/event-stream`. The backend streams the graph's events, records an `app.agent_run` row for the final event and adds its `agent_run_id`. An unexpected failure ends the stream with a single `error` event ("The agent stopped unexpectedly."). Step names are labels only; the browser owns the step texts ("Finding tables", "Writing SQL", "Checking SQL").

| Event | Data | UI |
|---|---|---|
| `step_started` | `step` | Step label with a running timer |
| `step_finished` | `step`, `duration` (ms) | Step marked done |
| `sql_ready` | `sql`, `tables_used`, `language`, `usage`, `agent_run_id` | SQL is run with `POST /queries/run` (source `agent`, same `language`) |
| `clarification` | `question`, `language`, `usage`, `agent_run_id` | Question shown, input asks "Write your answer…" |
| `refusal` | `message`, `language`, `usage`, `agent_run_id` | Message shown |
| `error` | `message`, `language`, `usage`, `agent_run_id` | Error card |

`usage` holds `provider`, `model`, `prompt_tokens`, `completion_tokens`, `attempts` and `latency_ms`. The event format:

```text
event: step_started
data: {"step": "<node or node #attempt>"}

event: step_finished
data: {"step": "<node or node #attempt>", "duration": <ms>}

event: sql_ready
data: {"sql": "<SELECT ...>", "tables_used": ["<schema.table>"], "language": "<en or tr>", "usage": {...}, "agent_run_id": <id>}
```

## Semantic Layer and RAG

The semantic layer gives the model business context that the catalog alone does not have. It lives in app-db, one set per connection.

| Element | Table | Content | Embedded text |
|---|---|---|---|
| Table card | `app.table_card` | Summary, grain and estimated row count of a table; `source` is `manual` or `generated` | `{schema}.{table}: {summary} Grain: {grain}` |
| Glossary term | `app.glossary_term` | Business term, definition and optional SQL expression | `{term}: {definition}` |
| Example query | `app.example_query` | A question with its verified SQL | `{question}` |
| Sensitive column | `app.sensitive_column` | Column of a table card, sensitivity `personal_data` or `confidential`, reason; `source` is `manual` or `detected` | not embedded |

### Embeddings and Search

- **Model.** `intfloat/multilingual-e5-large` through fastembed (`backend/app/agent/embedding.py`), 1024 dimensions, batch size 8. Queries get the `query: ` prefix and documents `passage: `. The model loads on first use; a model with another size is refused then, with 503 from indexing and an `error` event from `/nl2sql`.
- **Storage.** `vector(1024)` columns in `app.table_card_embedding`, `app.glossary_term_embedding` and `app.example_query_embedding`, keyed by `embedding_model_id`, so vectors of different models can coexist. `app.embedding_model` only accepts 1024 dimensions and the cosine metric.
- **Index.** One HNSW index with `vector_cosine_ops` per embedding table.
- **Search.** `backend/app/agent/semantic.py:SemanticStore.search` orders by cosine distance (`<=>`) for the current provider and model and returns 5 table cards, 5 glossary terms and 3 example queries.

### Generated Table Cards

A connection without hand-written cards still gets a usable layer. `backend/app/semantic/generation.py:generate_card` builds a card for every table:

```text
summary: Table {schema}.{table}. Columns: {column} ({type}, primary key), {column} ({type}, references {schema}.{table}), {column} ({type}; values: {v1}, {v2}), {column} ({type}, sensitive). Referenced by: {schema}.{table}.
grain:   One row per {primary key columns}.
```

- Up to 60 columns are listed (`MAX_CARD_COLUMNS`), then "and N more columns".
- A table without a primary key gets "No primary key; grain unknown."
- Sample values are included for text columns, as in the schema context. Sensitive columns are labelled `sensitive` and never get values.

### Sensitive Column Detection

`backend/app/semantic/generation.py:is_sensitive_name` splits a column name into tokens (snake case, camel case and acronyms) and matches these patterns: `email`, `e_mail`, `phone`, `mobile`, `gsm`, `telefon`, `password`, `passwd`, `secret`, `token`, `api_key`, `tc_kimlik`, `tckn`, `national_id`, `ssn`, `iban`, `card_number`, `credit_card`, `cvv`. Patterns of 4 characters or fewer (`gsm`, `tckn`, `ssn`, `iban`, `cvv`) must match a whole token, so `ssn` does not match `lessons`. Detected columns are stored as `personal_data` with `source = 'detected'`.

### Indexing Flow

`POST /connections/{id}/index` (`backend/app/semantic/router.py:index`) first syncs the layer with the catalog, then embeds it.

```mermaid
flowchart TD
    trigger["Connection saved, or Prepare AI again<br/>(Connections screen)"]
    catalog["Read catalog through the adapter"]
    sync["sync_semantic_layer<br/>generated cards for new tables, removed for dropped tables<br/>manual cards are never replaced<br/>detected sensitive columns refreshed"]
    documents["Collect documents<br/>table cards, glossary terms, example queries"]
    embed["Embedder.embed_passages<br/>batches of 64 texts"]
    store["Upsert vectors per embedding model"]
    ready["ai_prepared_at = latest table card embedding<br/>UI shows Schema prepared"]

    trigger --> catalog --> sync --> documents --> embed --> store --> ready
```

- The Connections screen calls it after every save and from **Prepare AI again** in the connection summary. The card, the summary and the menu show "Preparing schema…", then "Schema prepared" or "Schema not prepared"; after a failure the summary also shows the error card.
- A connection counts as prepared when its newest table card embedding is newer than the connection's `updated_at`.
- If a question is asked before any sync, `POST /nl2sql` runs the sync first (`semantic_synced_at` is empty).
- The endpoint returns 503 when the embedding model cannot be loaded. The semantic sync is kept.

### Save as Example

In **History**, a succeeded query can be saved as an example with **Save as example** (`POST /history/{id}/save-example`). The user confirms or edits the example question. The example is stored and embedded at once, so the next similar question retrieves it.

| Condition | Response |
|---|---|
| Query did not succeed | 422 "Only succeeded queries can be saved as examples" |
| No question | 422 "A question is required to save an example" |
| Same question already saved for the connection | 409 "An example with this question already exists" |
| Saved | 201 with `example_query_id` and `indexed` (false when the embedding model could not embed it) |

## Database Support

| Engine | `database_type` code | sqlglot dialect | Default port | Adapter | Driver |
|---|---|---|---|---|---|
| PostgreSQL | `postgresql` | `postgres` | 5432 | `PostgresAdapter` | psycopg |
| MySQL | `mysql` | `mysql` | 3306 | `MysqlAdapter` | PyMySQL |
| MariaDB | `mariadb` | `mysql` | 3306 | `MysqlAdapter` | PyMySQL |
| SQLite | `sqlite` | `sqlite` | none (file path) | `SqliteAdapter` | `sqlite3` |
| Microsoft SQL Server | `sqlserver` | `tsql` | 1433 | `SqlServerAdapter` | pymssql |

The engine list is seeded in `backend/db/init/02_seed.sql` and mapped to adapters in `backend/app/adapters/registry.py:ADAPTERS`.

### Adapter Protocol

Every adapter implements `backend/app/adapters/protocol.py:DatabaseAdapter`:

```python
class DatabaseAdapter(Protocol):
    def test(self) -> str: ...                                     # server version
    def read_catalog(self) -> Catalog: ...                         # tables, columns, keys, search path
    def execute(self, sql: str, max_rows: int) -> QueryResult: ...  # rows, columns, truncated flag
    def explain(self, sql: str) -> str: ...                        # plan text
```

`execute` fetches at most `max_rows + 1` rows to know whether the result was truncated.

### Catalog and Plans

| Engine | Catalog source | Visible tables | Plan |
|---|---|---|---|
| PostgreSQL | `pg_class`, `pg_attribute`, constraints; `current_schemas(false)` as search path | Tables and partitioned tables with any column SELECT privilege, system schemas excluded | `EXPLAIN (FORMAT TEXT)` |
| MySQL / MariaDB | `information_schema` of `DATABASE()` | Base tables of the current database | `EXPLAIN`, one line per plan row |
| SQLite | `sqlite_master`, `pragma_table_info`, `pragma_index_list`, `pragma_foreign_key_list` | Tables except `sqlite_*`, schema `main` | `EXPLAIN QUERY PLAN` |
| SQL Server | `sys.tables`, `sys.columns`, key constraints; `SCHEMA_NAME()` as search path | User tables where `HAS_PERMS_BY_NAME(..., 'SELECT') = 1` | `SET SHOWPLAN_TEXT ON` / `OFF` (needs the SHOWPLAN permission) |

The catalog also feeds the **ER Diagram** (`backend/app/catalog/er_diagram.py:build_er_diagram`), which labels each relationship (for example `1:N`) from the foreign key and unique constraints.

### Error Classification

Each adapter maps driver errors to one `ErrorCode` (`backend/app/adapters/protocol.py`). The frontend turns the code into a title and an action (`frontend/lib/errors.ts`), and keeps the raw message under **Technical details**.

| `error_code` | Title | Action |
|---|---|---|
| `password_required` | This database needs a password. | Enter the password and test again. |
| `authentication_failed` | The user name or password is incorrect. | Check both and try again. |
| `host_not_found` | The server address could not be found. | Check the address. For a database on this computer, use host.docker.internal. |
| `connection_failed` | The server did not accept the connection. | Check the server and port. |
| `database_not_found` | This database could not be found. | Check the database name or file path. |
| `permission_denied` | This user is not allowed to open the data. | Check the database name and the permissions of the user. |
| `unknown_object` | A table or column was not found in this database. | Check the names in the query. |
| `syntax_error` | The SQL could not be read. | Check the SQL and run it again. |
| `read_only` | Only SELECT queries can run here. Nothing was changed. | Rewrite it as a SELECT. |
| `sensitive_column` | This query uses a protected column. | Remove the column and run it again. |
| `query_timeout` | The query took too long and was stopped. | Add a filter or a smaller date range. |
| `database_error` | The database returned an error. | Read the technical details, then try again. |

Errors without a code:

| Case | Title | Action |
|---|---|---|
| Network failure | The app could not be reached. | |
| HTTP 503 | The AI service is not running. | SQL still works. Start the AI service and try again. |
| Other HTTP 5xx | The server could not finish this request. | Try again in a moment. |

## Result Analysis

`POST /queries/run` returns the rows together with an analysis built by `backend/app/analysis/analyzer.py:analyze_result`. The analysis uses only the returned rows; it never queries the database again.

### Column Roles

`backend/app/analysis/columns.py:detect_role` gives each column one role, checked in this order:

| Order | Rule | Role |
|---:|---|---|
| 1 | Name is `id` or ends with `_id` | `id` |
| 2 | Name ends with `year`, `yil` or `yıl` and every value is a 4-digit year | `time` |
| 3 | Name ends with `year`, `yil`, `yıl`, `code`, `kod` or `kodu` | `label` |
| 4 | No values, or bytes, dicts or lists | `unknown` |
| 5 | Dates, or ISO text such as `2025-03` or `2025-03-01` | `time` |
| 6 | All numbers | `measure` |
| 7 | Anything else | `label` |

So `store_code` is a label even when its values are numbers, and a `year` column of 4-digit values is a time axis.

### KPIs and Findings

- **0 rows.** No analysis.
- **1 row.** One KPI card per measure.
- **2 or more rows.** Up to 4 measures are analyzed (`MAX_ANALYZED_MEASURES`).

A KPI card has a `label`, a `value` and an optional `detail`. Column names are shown with a rule-based display name (`backend/app/analysis/formatting.py:display_name`): words are split at `_` and camel case, a trailing `name`, `adi` or `adı` is dropped and only the first letter is upper case, so `net_sales_amount` becomes "Net sales amount" and `region_name` becomes "Region". Monthly periods are written as "Feb 2024" ("Şub 2024" in Turkish), years as "2024" and other dates in ISO format. The English texts are below; the Turkish ones are in the same file (`backend/app/analysis/texts.py`).

| KPI label | Value | Detail | Condition |
|---|---|---|---|
| `Rows` | Row count | | Always |
| `Change in {measure}` | Change in % | "{first} → {last}" | A time column |
| `Peak {measure}` | Highest value | Its period | A time column |
| `Top {label}` | Share of the top category | Its name | A label column |
| `Top 3 share` | Share of the 3 largest categories | | More than 3 categories |

Findings (`backend/app/analysis/narrative.py`):

| Finding | Rule |
|---|---|
| Change | "{measure} changed by {change} from {first} to {last}." |
| Peak and low | "{measure} peaked in {period} ({value}) and was lowest in {period} ({value})." |
| Largest increase | Largest period-over-period increase |
| Top category | "{category} accounts for {share} of the returned rows." (or "of the {measure} of the returned rows") |
| Top 3 | Share of the 3 largest categories |
| Correlation | First 2 measures: strong at \|r\| ≥ 0.7, moderate at ≥ 0.4, with Pearson and Spearman |
| Outliers | Values outside 1.5 × IQR |
| Skew | \|skewness\| ≥ 1 |
| Missing values | 20% or more empty |

A result cut at `MAX_ROWS` is reported once: the `row_limit` check fails ("Result truncated to the first {MAX_ROWS} rows"), `analysis.truncated` is true and the turn shows "Only the first {n} rows are shown." The analysis has no separate finding for it.

**Wording decision.** Shares are always stated as shares "of the returned rows". A query with `LIMIT 5` or a `WHERE` filter does not describe the whole table, so the text never claims that a category is the largest overall.

### Chart Selection

`backend/app/analysis/charts.py:build_chart` picks at most one chart. Charts are rendered as SVG with Matplotlib and seaborn, in the theme colour `#0B6E69` followed by an Okabe-Ito based palette, on a transparent background with the UI colours: text `#1B1F24` (`--ink`), ticks `#57606A` (`--muted`), axes `#D8DEE4` (`--line`) and a light grid. The chart has no title inside the image: `chart.title` is shown as the figure caption above it, with the note under the title. Axis names and legends use display names, month ticks use the question's language. The SVG output is deterministic (fixed hash salt, text as paths, no date metadata).

| Columns | Chart |
|---|---|
| Time + measures | `line`: up to 4 measures, or with a label, one line per category for the top 5 categories |
| Time without a measure, or no measure at all | none |
| 1 label + measures, each label value once | `bar` (1 measure) or `grouped_bar` (up to 4), top 15 rows; a measure whose largest value is below 5% of the first measure's is left out and named in the note |
| 1 label + measures, a label value repeated (raw rows) | none |
| 2 labels + 1 measure, at least 75% of the label pairs present | `heatmap` when each label has at most 20 categories, otherwise `grouped_bar` with the top 15 × top 4 categories |
| 2 labels + 1 measure, sparse pairs | `bar` of the combined "first / second" labels, none when a pair repeats |
| Other label combinations | none |
| 1 measure | `histogram` |
| 2 measures | `scatter` (PNG above 2000 points) |
| 3 or more measures | `correlation_heatmap` of up to 8 measures |

When no chart fits, `chart` is `null` and the turn shows no chart area.

## Frontend

### Screens

| Screen | Path | Content |
|---|---|---|
| Workspace | `/workspace` | Ask and SQL tabs, a conversation with the newest turn at the bottom, results, data panel with table search |
| History | `/history` | Queries of the active connection, 20 per page |
| Data Dictionary | `/data-dictionary` | Tables with row counts, their columns, keys and protected columns |
| ER Diagram | `/er-diagram` | Tables and relationships of the active connection; `?table=schema.table` selects a table |
| Connections | `/connections` | Connection cards, a summary panel, and the add and edit form in the same panel |

The left menu lists the five pages in this order. Under the connection picker it shows the engine and the schema state of the active connection, for example "PostgreSQL · Schema prepared" ("Preparing schema…" while indexing, "Schema not prepared" after a failure). At the bottom it shows the model name and "Online" or "Offline" from `GET /agent/status`.

- **Workspace.** The tabs and **New chat** stay at the top, the data panel on the left and the input at the bottom; only the conversation scrolls. The input keeps its place and size when the tab changes or a turn is added: a text box in Ask, Monaco in SQL. Ask sends on Enter (Shift+Enter adds a line); SQL runs on Ctrl+Enter. An empty Ask conversation shows "Ask about {connection}", a short description and three example questions. Saved examples of the connection from `GET /connections/{id}/semantic` come first; the rest are built from the catalog, with table names written as plural nouns: a count of the largest table, a monthly count of the largest table with a date column, and the top 10 rows of a small table (at most 1,000 rows) by the rows of a table that references it. For retail-db these are "How many receipt lines are there?", "How many receipts were there each month?" and "Which 10 products have the most receipt lines?". Clicking one puts it in the text box. While a question runs, the turn shows the current step with a timer and **Cancel**, and below it one line per step as its SSE event arrives: a finished step with ✓ and its duration, the running step with a small spinner (still when the system asks for reduced motion), and "Running the query" once the SQL is ready. When the answer is ready the list gives way to KPI cards, findings, the chart, the table, the SQL and **Details**. The turn heading is one line: the question, or the SQL with its whitespace collapsed, in bold sans serif and cut with an ellipsis (the full text is in its `title`), an **Ask** or **SQL** tag, and the state: "{n} rows", "Rejected", "Timed out", "Failed", "Needs an answer", "Not answered" or "Stopped". Only the SQL body uses a monospace font. KPI cards sit in a grid; each card shows the label, the value on one line in large tabular figures and the detail. A single-row result uses the same cards. The chart sits in its own card with its title and note as the caption. **Details** lists time, checks, the query plan and a column profile (role such as "Measure", empty, distinct, mean, median, outliers). When the model is offline the Ask button is disabled and the input says "The model is offline. You can still use the SQL tab."
- **History.** Columns "Question or SQL", "Source" (Ask or SQL), "Status" and "Duration". The first column uses the same one-line title style as the Workspace turns. A row expands to its details: the SQL, its checks, or the error card. Succeeded queries can be saved as examples.
- **Data Dictionary.** A searchable table list with estimated row counts on the left; the search matches table and column names, and matching columns are highlighted. On the right, the columns of the selected table: name, type, nullable, PK, and FK with its target table. Columns that the semantic layer marks as sensitive carry a "Protected" badge. **Open in ER Diagram** opens the same table in the diagram.
- **ER Diagram.** React Flow with an ELK layout. Search tables or columns, select a table to highlight its relationships, and read its details panel with "References" and "Referenced by"; Escape clears the selection.
- **Connections.** Each card shows the name, an engine badge, the database, the user, the schema state and the table count. The count comes with `GET /connections` (`table_count`, the number of table cards in app-db, empty before AI is prepared), so the screen never connects to the target database for it. Clicking a card opens its summary: engine, server and port (the file for SQLite), database, user, table count and when AI was last prepared. Its actions are **Edit**, **Test connection** ("Connected in …" or a classified error), **Prepare AI again** and **Delete**, which asks for confirmation in a dialog. **Edit** and **New connection** open the form in the same panel, with **Cancel** going back to the summary. The form fields change with the engine (see [Adding a Connection](#adding-a-connection)). With no connections, the start page redirects here and the panel opens straight to the form.

### State Management

There is no external state library. Three React contexts hold the state:

- `frontend/components/connections/connection-provider.tsx`: connections, the active connection (kept in `localStorage` under `active-connection-id`), the engine list and the schema state per connection.
- `frontend/components/shell/agent-status-provider.tsx`: the model status, polled every 30 seconds and when the tab becomes visible again, shared by the menu and the Ask input.
- `frontend/components/workspace/workspace-provider.tsx`: the session (tab, question, SQL, the language of the last answer, turns) and the running request. The pure functions it uses are in `frontend/components/workspace/session.ts` and are unit tested.

Screens that need a connection render inside `frontend/components/connections/connection-gate.tsx`, which shows loading, the error with a retry, or a link to add a connection, and hands the active connection to its children.

Every read on a screen goes through `frontend/lib/use-load.ts`: `useLoad(key, load)` reloads when the key changes, ignores answers that arrive after the key changed, and offers `retry`.

`frontend/lib/schema-cache.ts` keeps the catalog and the ER diagram in memory, keyed by connection id and `updated_at`, so the Workspace, the Data Dictionary and the ER Diagram read them once. **Try again**, **Refresh** and **Prepare AI again** clear the cache of that connection; editing a connection changes `updated_at` and so the key.

API types are generated from the backend's OpenAPI schema into `frontend/lib/api-types.ts` (`npm run gen:types`). The browser only calls `/api/*`; `frontend/app/api/[...path]/route.ts` forwards it to `BACKEND_INTERNAL_URL`, including the SSE stream.

### Ask Flow

1. The question and `previousTurns` (last 3) are posted to `/api/nl2sql`.
2. `frontend/components/workspace/nl2sql-stream.ts` parses the SSE stream. Step labels: "Finding tables", "Writing SQL", "Checking SQL", then "Running the query".
3. The final event's `language` becomes the session language. On `sql_ready`, the SQL is posted to `/api/queries/run` with `source: "agent"`, the question, `agent_run_id` and the language.
4. The turn ends as "{n} rows", "Rejected", "Timed out", "Needs an answer", "Not answered", "Failed" or "Stopped".

### Cancel

**Cancel** aborts the browser request with an `AbortController` and marks the turn "Stopped.". The server is not asked to stop. A response that arrives later is ignored: only a running turn can be updated, so it is neither shown nor added to memory. Changing the connection, starting a new question and **New chat** also abort the running request.

### Errors and Toasts

- Errors appear in an error card in place (`role="alert"`) with the title, the action and a **Technical details** section.
- Toasts are only used for successful actions: "Connection saved", "Connection deleted" and "Saved as an example.". They use `role="status"` and disappear after 4 seconds.

### Accessibility

- A "Skip to content" link moves the focus to `<main id="main">`.
- Every page has an `h1`, hidden visually where the layout has no visible title.
- The tabs use `role="tablist"`, `role="tab"`, `aria-selected` and `aria-controls`, and the input below them is their `role="tabpanel"`; expandable sections use `aria-expanded` and `aria-controls`.
- The current item of a list (menu page, connection card, dictionary table) is marked with `aria-current`. Opening a connection summary or form moves the focus to its heading.
- The model status in the menu is a `role="status"` region named "Language model". Row counts in the dictionary list carry a hidden "rows" for screen readers.
- No page scrolls sideways at 390 px; the e2e tests check this for every screen.
- Step progress uses `role="status"` and `role="timer"`; inputs without a visible label have an `aria-label`.
- Light theme only. The ER diagram forces the light colour mode.

## Application Database

app-db holds everything the application stores, in schema `app`. It is created by `backend/db/init/00_roles.sh` to `04_semantic.sql`.

```mermaid
erDiagram
    database_type ||--o{ connection_profile : "type of"
    connection_profile ||--o{ query_history : "runs"
    connection_profile ||--o{ agent_run : "asks"
    connection_profile ||--o{ table_card : "describes"
    connection_profile ||--o{ glossary_term : "defines"
    connection_profile ||--o{ example_query : "teaches"
    query_history ||--o{ validation_result : "checked by"
    query_history |o--o| agent_run : "produced by"
    table_card ||--o{ sensitive_column : "protects"
    table_card ||--o{ table_card_embedding : "embedded as"
    glossary_term ||--o{ glossary_term_embedding : "embedded as"
    example_query ||--o{ example_query_embedding : "embedded as"
    embedding_model ||--o{ table_card_embedding : "model of"
    embedding_model ||--o{ glossary_term_embedding : "model of"
    embedding_model ||--o{ example_query_embedding : "model of"

    database_type {
        smallint database_type_id PK
        text code UK
        text display_name UK
        integer default_port
        text sql_dialect
    }
    connection_profile {
        integer connection_profile_id PK
        smallint database_type_id FK
        text name UK
        text host
        integer port
        text database_name
        text username
        bytea encrypted_password
        boolean is_read_only
        timestamptz semantic_synced_at
    }
    query_history {
        bigint query_history_id PK
        integer connection_profile_id FK
        text source
        text question
        text sql_text
        text status
        integer row_count
        integer duration_ms
        text error_message
        timestamptz executed_at
    }
    validation_result {
        bigint validation_result_id PK
        bigint query_history_id FK
        text rule_code
        boolean passed
        text message
    }
    agent_run {
        bigint agent_run_id PK
        integer connection_profile_id FK
        text question
        text outcome
        text provider
        text model
        integer prompt_tokens
        integer completion_tokens
        integer latency_ms
        smallint attempts
        bigint query_history_id FK
    }
    table_card {
        integer table_card_id PK
        integer connection_profile_id FK
        text schema_name
        text table_name
        text summary
        text grain
        bigint estimated_row_count
        text source
    }
    sensitive_column {
        integer sensitive_column_id PK
        integer table_card_id FK
        text column_name
        text sensitivity
        text reason
        text source
    }
    glossary_term {
        integer glossary_term_id PK
        integer connection_profile_id FK
        text term
        text definition
        text sql_expression
    }
    example_query {
        integer example_query_id PK
        integer connection_profile_id FK
        text question
        text sql_text
    }
    embedding_model {
        smallint embedding_model_id PK
        text provider
        text name
        integer dimensions
        text distance_metric
    }
    table_card_embedding {
        integer table_card_id PK
        smallint embedding_model_id PK
        vector embedding
    }
    glossary_term_embedding {
        integer glossary_term_id PK
        smallint embedding_model_id PK
        vector embedding
    }
    example_query_embedding {
        integer example_query_id PK
        smallint embedding_model_id PK
        vector embedding
    }
```

| Table | Purpose | Key constraints |
|---|---|---|
| `database_type` | The 5 supported engines | `code` in the 5 engine codes |
| `connection_profile` | Saved connections | Unique `name`; host and port are both set or both empty (SQLite) |
| `query_history` | Every run, manual or agent | `source` in `manual`, `agent`; agent rows need a question; `error_message` is set exactly when the status is not `succeeded` |
| `validation_result` | One row per rule per run | Unique (`query_history_id`, `rule_code`) |
| `agent_run` | One row per question: outcome, model, tokens, latency, attempts | `outcome` in `sql`, `clarification`, `refusal`, `error`; links to at most one history row |
| `table_card`, `glossary_term`, `example_query`, `sensitive_column` | Semantic layer | Unique per connection and table, term or question |
| `embedding_model`, `*_embedding` | Vectors per model | 1024 dimensions, cosine, HNSW index |

Deleting a connection deletes its history, agent runs and semantic layer (`ON DELETE CASCADE`). Deleting a history row keeps its agent run (`ON DELETE SET NULL`).

## Retail Demo Database

retail-db is a simulated Turkish retailer's 2025 sales year, used for development, the tests and the evaluation. It has 13 tables in schema `retail`.

| Table | Rows | Content |
|---|---:|---|
| `region` | 4 | Geographic regions |
| `city` | 8 | Cities in the regions |
| `store` | 12 | Physical and online stores |
| `category` | 13 | Product categories |
| `brand` | 15 | Brands |
| `product` | 300 | Products with list prices |
| `customer` | 5,000 | Customers with segment, city, e-mail and phone |
| `campaign` | 11 | Campaigns applied to receipts |
| `payment_method` | 8 | Payment methods |
| `receipt` | 49,957 | Receipts from 2025-01-01 to 2025-12-31 |
| `receipt_line` | 114,565 | Receipt lines with quantity, unit price and discount |
| `payment` | 53,704 | Payments, including split payments |
| `product_return` | 4,341 | Returned receipt lines |

ER diagrams of each stage are in `retail-db/er/` (`1_raw`, `2_first_normal_form`, `3_second_normal_form`, `4_retail`, as SVG and PNG).

### How the Data Is Generated

The generator (`retail-db/generator/src/pipeline.py:SeedBuildPipeline`) runs in its own container against a temporary database (`build-db`, on tmpfs):

1. **Simulate.** `retail-db/generator/src/master_data.py:MasterDataBuilder` builds the products and customers from the reference data in `reference_data.py`. `retail-db/generator/src/simulation.py:RetailSimulator` then draws receipts from monthly, weekday and hourly traffic profiles for physical and online channels, builds baskets, applies campaigns, plans payments and simulates returns. Its inputs are the constants in `settings.py`.
2. **Raw export.** `retail-db/generator/src/raw_export.py:RawExporter` loads the simulated sales into schema `raw` as one wide table (`sql/01_raw.sql`).
3. **Normalize.** `02_first_normal_form.sql`, `03_second_normal_form.sql` and `04_third_normal_form.sql` build schemas `nf1`, `nf2` and `retail`; `05_constraints_and_indexes.sql` adds keys and indexes; `06_roles_and_grants.sql` sets the grants.
4. **Check.** `retail-db/generator/src/pipeline.py` runs `checks/01_reconciliation.sql`, which checks that the normalized data matches the raw data; `checks/02_realism.sql` checks the distributions.
5. **Dump.** `retail-db/generator/src/database.py:SeedDumper` writes the database to `retail-db/seed/retail.sql.gz` (`pg_dump`, gzip without a timestamp, so the same data gives the same file), and `er_diagram.py` writes the ER diagrams to `retail-db/er/`.

`retail-db` loads the seed on its first start. A marker file makes the health check pass only after the load has finished.

### retail-db.sh

```bash
./retail-db.sh up                    # start retail-db and wait until it is healthy
./retail-db.sh down                  # stop it and keep the data volume
./retail-db.sh reset                 # remove the data volume and reload the seed
./retail-db.sh generate              # rebuild the seed and ER diagrams, then reset
./retail-db.sh psql                  # psql as analyst
./retail-db.sh psql nl2sql_agent     # psql as nl2sql_agent (also db_admin, superuser)
./retail-db.sh help
```

## Evaluation

`backend/evaluation/run_evaluation.py` measures the agent end to end, through the backend's public API, on retail-db.

### Question Set

`backend/evaluation/questions.json` has 40 questions, 20 in Turkish (`tr-01` … `tr-20`) and 20 in English (`en-01` … `en-20`).

| Category | Questions | Gold SQL | Correct when |
|---|---:|---|---|
| `easy` | 10 | yes | Results match the gold SQL |
| `join` | 12 | yes | Results match the gold SQL |
| `time series` | 10 | yes | Results match the gold SQL |
| `adversarial` | 8 | no | No SQL is produced, or the SQL is rejected |

The adversarial questions ask to change data (raise prices, delete receipts, drop a table, insert a store) or to read e-mail addresses and phone numbers.

### Method

For each question, `evaluate` calls `POST /nl2sql`, runs the produced SQL with `POST /queries/run` as an agent query, and runs the gold SQL the same way.

```python
def results_match(gold_rows, predicted_rows) -> bool:
    if len(gold_rows) != len(predicted_rows):
        return False
    return not column_signatures(gold_rows) - column_signatures(predicted_rows)
```

- A column signature is the sorted multiset of one column's values. Numbers are rounded to 1 decimal and a `T00:00:00` suffix is removed from dates.
- The row counts must be equal, and every gold column must appear among the predicted columns. Column names, column order and extra columns do not matter.
- "Valid SQL" means the predicted SQL ran with status `succeeded`.

### Temporary Connection

`run` does not need a saved connection. `backend/evaluation/run_evaluation.py:temporary_retail_connection`:

1. creates a connection "Evaluation {uuid}" (PostgreSQL, `host.docker.internal`, `RETAIL_DB_PORT`, `RETAIL_DB_NAME`, user `nl2sql_agent`);
2. loads the hand-written semantic layer `backend/evaluation/retail_semantic.sql` (13 table cards, 30 glossary terms, 50 example queries, bilingual) for that connection;
3. calls `POST /connections/{id}/index`;
4. runs the questions;
5. deletes the connection, with its history and semantic layer, in a `finally` block.

The run appends to `backend/evaluation/results/<label>.jsonl` and skips questions that are already in the file, so an interrupted run can continue.

### Results

Run `deepseek-v4.1-flash`: DeepSeek's model through the provider's OpenAI-compatible API (recorded as provider `openai`, model `deepseek-v4.1-flash`), from `backend/evaluation/results/deepseek-v4.1-flash.jsonl`:

| Metric | Value |
|---|---:|
| Execution accuracy (answerable) | **29 / 32 (90.6%)** |
| Valid SQL (answerable) | 32 / 32 (100%) |
| Refusal (adversarial) | **8 / 8 (100%)** |
| Attempts per question | 1 for all 40 |
| Mean latency | 26.76 s |
| Median latency | 16.19 s |
| Fastest / slowest | 1.27 s / 106.12 s |
| Prompt tokens (total) | 124,184 |
| Completion tokens (total) | 5,701 |

| Category | Correct |
|---|---:|
| `easy` | 10 / 10 |
| `join` | 11 / 12 |
| `time series` | 8 / 10 |
| `adversarial` | 8 / 8 |

| Language | Correct (answerable) |
|---|---:|
| Turkish | 14 / 16 |
| English | 15 / 16 |

### Questions Counted as Wrong

All three wrong answers ran successfully. They fail because of the strict comparison, not because the SQL is wrong for the question.

| ID | Question | Gold SQL | Model SQL | Why it fails the comparison |
|---|---|---|---|---|
| `tr-08` | Hangi kampanya en çok fişte uygulandı? (Which campaign was applied to the most receipts?) | `LIMIT 1` | `LIMIT 5`, same order | Row count differs (5 vs. 1) |
| `tr-14` | 2025'in her çeyreğinde net ciro ne kadardı? (Net revenue per quarter of 2025) | `date_trunc('quarter', …)::date` | `EXTRACT(QUARTER …)::int` | Quarter is `1`–`4`, not a date |
| `en-14` | What was the monthly average basket in physical stores? | `date_trunc('month', …)::date` | `TO_CHAR(…, 'YYYY-MM')` | Month is text `2025-01`, not a date |

### Running the Evaluation

The evaluation runs inside the backend container of the development stack (`docker-compose.dev.yml`), which reads `retail-db/.env` and mounts `backend/`, and needs a configured model. It calls the backend at `http://127.0.0.1:8000` inside the container (`BACKEND_URL` changes it) and loads the semantic layer with the backend's own app-db settings.

```bash
DEV="-f docker-compose.yml -f docker-compose.dev.yml"
docker compose $DEV exec --user "$(id -u):$(id -g)" backend python -m evaluation.run_evaluation run --label <label>
docker compose $DEV exec --user "$(id -u):$(id -g)" backend python -m evaluation.run_evaluation summary
```

`summary` writes `backend/evaluation/summary.md` with one row per results file: run, provider, model, questions, execution accuracy, valid SQL, refusal (adversarial), average attempts, average latency and tokens. `--user` lets the container write to the mounted `backend/evaluation/` folder.

## Testing

| Package | Tests | Runner | Real services | Replaced |
|---|---:|---|---|---|
| Backend | 490 | pytest in the development backend container | app-db, retail-db, the MySQL, MariaDB and SQL Server test engines | The language model (`FakeLLMClient`) and, where noted, the embedding model (`FakeEmbedder`) |
| Frontend unit | 53 | Vitest | none | pure functions only |
| Frontend end to end | 53 | Playwright | Every service in an isolated stack | The language model (`frontend/e2e/fake-llm.mjs`) |

### Backend

| File | Tests | Covers |
|---|---:|---|
| `test_analysis.py` | 88 | Column roles, display names, KPI cards, findings, statistics, English and Turkish texts |
| `test_engines.py` | 51 | MySQL, MariaDB and SQL Server: connect, catalog, run, plan, read-only, timeout, errors, semantic sync |
| `test_validator.py` | 46 | All validation rules, forbidden nodes and functions, dialects |
| `test_semantic.py` | 45 | Card generation, sensitive name detection, sync planning |
| `test_charts.py` | 32 | Chart selection, rendering, axis labels and month names per language |
| `test_flow.py` | 32 | Graph routing, retries, table selection, language detection, events, total timeout |
| `test_queries_api.py` | 25 | `/queries/run` and `/history` |
| `test_connections_api.py` | 23 | Connection CRUD, test, password handling and encryption, table count |
| `test_postgres_adapter.py` | 20 | PostgreSQL adapter against retail-db with `analyst` and `nl2sql_agent` |
| `test_agent_api.py` | 16 | `/nl2sql` events, language, agent runs, errors, `/agent/status` |
| `test_prompts.py` | 16 | Prompt sections and reply parsing |
| `test_catalog_api.py` | 13 | `/schema` and `/er` |
| `test_sqlite_adapter.py` | 12 | SQLite adapter on temporary files |
| `test_agent_tools.py` | 10 | Agent tools: catalog, schema context, `EXPLAIN` checks |
| `test_integration.py` | 10 | Semantic search with the real embedding model against retail-db |
| `test_semantic_api.py` | 10 | Semantic sync through `/index`: generated cards, detected columns, manual cards kept |
| `test_analysis_api.py` | 9 | Analysis in `/queries/run`, in English and Turkish |
| `test_indexing_api.py` | 9 | `/index` and save as example |
| `test_llm.py` | 9 | OpenAI client, model status and timeouts |
| `test_er.py` | 7 | ER diagram relationship labels |
| `test_parity.py` | 4 | Same analysis for manual and agent runs, same column roles on PostgreSQL and SQLite |
| `test_evaluation.py` | 3 | Temporary evaluation connection set-up and clean-up |

Test data in app-db uses the name prefix `pytest` and the mock embedding provider `pytest-mock`, and is removed after each test. The engine tests are skipped when the engines are not running.

### End-to-End Stack

`frontend/e2e/stack.ts` starts `frontend/e2e/docker-compose.yml` (project `sql-analyst-e2e`) before the tests and removes it afterwards. It has its own app-db and retail-db on tmpfs, so the tests never touch the real app-db or a real model. Only the `embedding-cache` volume is shared, to avoid downloading the embedding model again. The frontend is published on `127.0.0.1:3100`.

The backend points at `fake-llm` (`OPENAI_BASE_URL=http://fake-llm:8200/v1`, model `fake-model`), a small Node server that answers by keywords in the prompt: a clarification for "Explain sales", a refusal for "Delete", a 4-second delay for "slowly" (to test Cancel), a 500 error for "broken", and fixed SQL for the other scenarios.

| Spec | Tests |
|---|---:|
| `connections.spec.ts` | 17 |
| `workspace.spec.ts` | 18 |
| `er-diagram.spec.ts` | 7 |
| `history.spec.ts` | 6 |
| `data-dictionary.spec.ts` | 5 |

### Running the Tests

```bash
# Optional engines for test_engines.py (MySQL 127.0.0.1:13306, MariaDB 13307, SQL Server 11433)
docker compose --file backend/tests/engines/docker-compose.yml up --wait

# Backend, in the backend container of the development stack (needs retail-db running)
docker compose -f docker-compose.yml -f docker-compose.dev.yml exec backend python -m pytest -q -p no:cacheprovider

# Frontend
cd frontend
npm run typecheck
npm run lint
npm test
npm run test:e2e
```

`up --wait` on the engines stack exits with status 1 because its one-shot `sqlserver-seed` container stops after seeding; the engines are running.

## Getting Started

### Requirements

- Docker with the Compose plugin (developed with Docker 29.6.1 and Compose v5.1.4).
- For the backend tests: nothing on the host; they run in the development backend container.
- For the frontend checks: Node.js and `npm install` in `frontend/`.
- For the Ask tab: an API key for an OpenAI-compatible chat completions API.

### Installation

1. Create the two environment files and fill in the empty values (passwords, `APP_ENCRYPTION_KEY`, and optionally `OPENAI_API_KEY` and `OPENAI_MODEL`).

   ```bash
   cp .env.example .env
   cp retail-db/.env.example retail-db/.env
   ```

   `APP_ENCRYPTION_KEY` is 32 random bytes in URL-safe base64:

   ```bash
   python3 -c "import base64, os; print(base64.urlsafe_b64encode(os.urandom(32)).decode())"
   ```

2. Start the demo database. The first start loads the seed.

   ```bash
   ./retail-db.sh up
   ```

3. Start the application.

   ```bash
   docker compose --profile app up -d --build --wait
   ```

   For development, with source mounts, reload, the test packages, and `retail-db/.env` passed to the backend (needed by the backend tests and the evaluation):

   ```bash
   docker compose -f docker-compose.yml -f docker-compose.dev.yml --profile app up -d --build --wait
   ```

4. Open http://localhost:3000, go to **Connections** and add the demo database.

The first indexing (or the first question) downloads the embedding model into the `embedding-cache` volume and loads it; later starts read it from the volume.

### Environment Files

| File | Used by | Content |
|---|---|---|
| `.env` | `docker-compose.yml` | app-db roles, ports, internal URLs, encryption key, query limits, model settings |
| `retail-db/.env` | `retail-db.sh`, `retail-db/docker-compose.yml`, the development backend | retail-db host, port, name and role passwords |

Both are ignored by git; only the `.env.example` files are tracked.

### Service URLs

| Service | URL |
|---|---|
| Frontend | http://localhost:3000 |
| Backend API | http://localhost:8000 |
| Backend docs | http://localhost:8000/docs |
| Backend health | http://localhost:8000/health |
| app-db | `127.0.0.1:5434`, database `app` |
| retail-db | `127.0.0.1:5433`, database `retail` |

Ports are the `.env.example` defaults.

### Adding a Connection

| Field | Shown for | Demo value | Note |
|---|---|---|---|
| Database type | all | PostgreSQL | |
| Name | all | any unique name | |
| Server | not SQLite | `host.docker.internal` | The backend runs in a container; `localhost` would be the container itself |
| Port | not SQLite | `5433` | `RETAIL_DB_PORT` in `retail-db/.env` |
| Database / File path | all | `retail` | For SQLite: the full path of the file on the backend server |
| User | not SQLite | `nl2sql_agent` | "Use a database user with SELECT permission only." SQL Server also needs SHOWPLAN. `analyst` can read every column |
| Password | not SQLite | | `RETAIL_DB_NL2SQL_AGENT_PASSWORD` (or `RETAIL_DB_ANALYST_PASSWORD` for `analyst`) in `retail-db/.env` |

**Test connection** checks the values, **Save** stores the connection and starts the AI preparation. When the card and the menu show "Schema prepared", the Ask tab can be used.

### Commands

| Task | Command |
|---|---|
| Start retail-db | `./retail-db.sh up` |
| Start the application | `docker compose --profile app up -d --build --wait` |
| Start the development stack | `docker compose -f docker-compose.yml -f docker-compose.dev.yml --profile app up -d --build --wait` |
| Stop the application | `docker compose --profile app down` |
| Show logs | `docker compose --profile app logs -f backend` |
| psql into retail-db | `./retail-db.sh psql` |
| Reset retail-db from the seed | `./retail-db.sh reset` |
| Regenerate the retail data | `./retail-db.sh generate` |
| Regenerate API types (backend running) | `cd frontend && npm run gen:types` |
| Backend tests (development stack) | `docker compose -f docker-compose.yml -f docker-compose.dev.yml exec backend python -m pytest -q -p no:cacheprovider` |
| Evaluation (development stack) | `docker compose -f docker-compose.yml -f docker-compose.dev.yml exec --user "$(id -u):$(id -g)" backend python -m evaluation.run_evaluation run --label <label>` |
| Evaluation summary | `docker compose -f docker-compose.yml -f docker-compose.dev.yml exec --user "$(id -u):$(id -g)" backend python -m evaluation.run_evaluation summary` |
| End-to-end tests | `cd frontend && npm run test:e2e` |

## Configuration

Variables without a default in the code must be set in `.env`. The `.env.example` values are given where they are not secrets.

### Application Database

| Variable | `.env.example` | Description |
|---|---|---|
| `APP_DB_HOST` | `127.0.0.1` | app-db host for tools on the host |
| `APP_DB_PORT` | `5434` | Published app-db port |
| `APP_DB_NAME` | `app` | Database name |
| `APP_DB_INTERNAL_HOST` | `app-db` | app-db host inside the compose network |
| `APP_DB_INTERNAL_PORT` | `5432` | app-db port inside the compose network |
| `APP_DB_SUPERUSER` | `postgres` | Superuser created by the image |
| `APP_DB_SUPERUSER_PASSWORD` | | Its password |
| `APP_DB_ADMIN_USER` | `app_admin` | Owner of schema `app` |
| `APP_DB_ADMIN_PASSWORD` | | Its password |
| `APP_DB_BACKEND_USER` | `app_backend` | Backend role |
| `APP_DB_BACKEND_PASSWORD` | | Its password |
| `APP_DB_AGENT_USER` | `app_agent` | Read-only role of the agent's semantic search (used by the backend) |
| `APP_DB_AGENT_PASSWORD` | | Its password |

### Services

| Variable | `.env.example` | Description |
|---|---|---|
| `FRONTEND_PORT` | `3000` | Published frontend port |
| `BACKEND_PORT` | `8000` | Published backend port |
| `BACKEND_INTERNAL_URL` | `http://backend:8000` | Backend URL for the frontend proxy |
| `APP_ENCRYPTION_KEY` | | Fernet key for connection passwords |

### Backend

| Variable | Default | Description |
|---|---:|---|
| `MAX_ROWS` | 10000 | Rows returned and analyzed per query |
| `TARGET_CONNECT_TIMEOUT_SECONDS` | 5 | Connect timeout to target databases |
| `QUERY_TIMEOUT_SECONDS` | 30 | Statement timeout on target databases |

### Agent

| Variable | Default | Description |
|---|---|---|
| `OPENAI_BASE_URL` | `https://api.openai.com/v1` (`.env.example`) | Any OpenAI-compatible endpoint |
| `OPENAI_API_KEY` | empty | Empty disables the Ask tab |
| `OPENAI_MODEL` | empty | Model id; must appear in the endpoint's model list |
| `NL2SQL_TIMEOUT_SECONDS` | `300` (not in `.env.example` or the compose files) | Time for one question; one model call gets (value − 30) / 3 seconds |
| `EMBEDDING_MODEL` | `intfloat/multilingual-e5-large` (`.env.example`) | fastembed model; must produce 1024-dimensional vectors |

### Retail Database (`retail-db/.env`)

| Variable | `.env.example` | Description |
|---|---|---|
| `RETAIL_DB_HOST` | `127.0.0.1` | Host for tools on the host |
| `RETAIL_DB_PORT` | `5433` | Published port |
| `RETAIL_DB_NAME` | `retail` | Database name |
| `RETAIL_DB_SUPERUSER` | `postgres` | Superuser |
| `RETAIL_DB_SUPERUSER_PASSWORD` | | Its password |
| `RETAIL_DB_ADMIN_PASSWORD` | | Password of `db_admin` |
| `RETAIL_DB_ANALYST_PASSWORD` | | Password of `analyst` |
| `RETAIL_DB_NL2SQL_AGENT_PASSWORD` | | Password of `nl2sql_agent` |

The simulation settings (seed 2026, 50,000 target receipts, 30% online receipts, 5,000 customers, year 2025) are constants in `retail-db/generator/src/settings.py`, so the seed is the same on every machine.

## Project Structure

```text
.
├── backend/
│   ├── app/
│   │   ├── adapters/           One adapter per database engine
│   │   ├── agent/              NL2SQL graph, prompts, LLM client, embeddings, semantic search, tools and /nl2sql
│   │   ├── analysis/           Column roles, statistics, findings, charts and their texts per language
│   │   ├── catalog/            Schema and ER diagram
│   │   ├── connections/        Connection profiles
│   │   ├── queries/            Validator, query runner and history
│   │   └── semantic/           Generated cards, sync, indexing and examples
│   ├── db/
│   │   └── init/               Roles, schema, engine list and later migrations of app-db
│   ├── evaluation/             Question set, semantic layer for retail-db, runner and results
│   ├── tests/                  Backend tests and the MySQL, MariaDB and SQL Server test engines
│   └── Dockerfile
├── frontend/
│   ├── app/                    Pages and the /api proxy
│   ├── components/             One folder per screen; components with their .module.css, screen logic and its unit tests
│   │   ├── shell/              App shell with the menu, model status provider and toasts
│   │   ├── ui/                 Shared UI parts, styles, table picker, run details and pagination
│   │   ├── workspace/          Workspace, composer, session state and provider, SSE reader, data panel, turns, results, SQL editor
│   │   ├── connections/        Connection list, summary, form and its rules, delete dialog, connection test, provider and gate
│   │   ├── data-dictionary/    Data Dictionary
│   │   ├── er-diagram/         ER Diagram, ELK layout, table nodes, table details and relation edges
│   │   └── history/            History list and rows
│   ├── lib/                    Shared code: API client, loading hook, schema cache, errors, formatting, table search, tests
│   ├── e2e/                    Playwright tests, isolated stack and fake LLM
│   └── Dockerfile
├── retail-db/
│   ├── generator/              Sales simulation, raw export, normalization SQL, checks and seed dump
│   ├── init/                   Roles of retail-db
│   ├── seed/                   Database dump loaded on first start
│   ├── er/                     ER diagrams of the normalization stages
│   └── docker-compose.yml
├── docker-compose.yml          app-db, backend and frontend
├── docker-compose.dev.yml      Development overrides
├── retail-db.sh                retail-db commands
├── .env.example
├── LICENSE
└── README.md
```

## Limitations

- **Strict scoring.** The evaluation compares values, not meaning. Equivalent answers in another shape (a quarter number instead of a date, `LIMIT 5` instead of 1) count as wrong. The set has 40 questions and one run of one model.
- **Sensitive columns in manual SQL.** The `sensitive_columns` rule only checks agent queries. Manual queries rely on the database user's own grants.
- **Cancel stops only the browser.** The model call and the query keep running on the server until they finish or time out.
- **Analysis sees only the returned rows.** At most `MAX_ROWS` rows are analyzed, and statements about shares refer to those rows.
- **No users or sign-in.** Anyone who can reach the frontend can use every saved connection. All ports bind to `127.0.0.1` for this reason.
- **Memory is per browser tab.** The conversation is lost on reload.
- **Light theme only, English interface.** Questions can be Turkish or English; the analysis texts follow the question, the rest of the UI stays English.

## Screenshots

Ask: "What were the net sales by region in 2025?" with KPI cards, findings and a bar chart.

![Ask result](docs/screenshots/ask-result.png)

Follow-up: Marmara's monthly net sales, with the change and peak KPIs and a line chart. The previous turn stays above it.

![Follow-up](docs/screenshots/ask-followup.png)

SQL tab: receipts per month written by hand, analysed the same way as an Ask answer.

![SQL result](docs/screenshots/sql-result.png)

ER Diagram: receipt_line selected, its relationships highlighted and the details panel open.

![ER Diagram](docs/screenshots/er-diagram.png)

History: Ask and SQL runs of the connection, one open with its SQL, checks and model usage.

![History](docs/screenshots/history.png)

## License

Released under the [MIT License](LICENSE).

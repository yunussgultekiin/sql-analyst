import json
import os
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field, replace
from typing import Any
from uuid import uuid4
import psycopg
import pytest
from fastapi.testclient import TestClient
from app.agent.embedding import EMBEDDING_DIMENSIONS, Embedder
from app.agent.errors import EmbeddingUnavailableError, LLMError
from app.agent.flow import stream_nl2sql
from app.agent.llm import LLMReply
from app.agent.schemas import Nl2SqlRequest
from app.agent.service import AgentService, with_llm
from app.agent.tools import AgentTarget, open_agent_target
from app.main import app
from app.settings import settings
from evaluation.run_evaluation import EvaluationSettings, temporary_retail_connection

NAME_PREFIX = "pytest"
DATABASE_HOST = os.environ.get("TEST_DATABASE_HOST", "127.0.0.1")
RETAIL_HOST = DATABASE_HOST
RETAIL_PORT = 5433
MOCK_PROVIDER = "pytest-mock"
MOCK_MODEL = "pytest-embed-1024"
MOCK_VECTOR_VALUE = 0.1
EMBEDDER_DOWN = "Embedding model is not available."
FAKE_MODEL = "fake-llm"
FAKE_PROMPT_TOKENS = 120
FAKE_COMPLETION_TOKENS = 30
EVENT_PREFIX = "event: "
DATA_PREFIX = "data: "
MOCK_MODEL_IDS = "SELECT embedding_model_id FROM app.embedding_model WHERE provider = %s"
DELETE_MOCK_EMBEDDINGS = [
    f"DELETE FROM app.table_card_embedding WHERE embedding_model_id IN ({MOCK_MODEL_IDS})",
    f"DELETE FROM app.glossary_term_embedding WHERE embedding_model_id IN ({MOCK_MODEL_IDS})",
    f"DELETE FROM app.example_query_embedding WHERE embedding_model_id IN ({MOCK_MODEL_IDS})",
    "DELETE FROM app.embedding_model WHERE provider = %s"
]
ENGINES_MARKER = "engines: smoke tests against the MySQL, MariaDB and SQL Server test engines"
INSERT_SENSITIVE_EMAIL = """
    WITH card AS (
        INSERT INTO app.table_card (connection_profile_id, schema_name, table_name, summary, grain)
        VALUES (%s, 'retail', 'customer', 'Customers', 'One row per customer.')
        RETURNING table_card_id
    )
    INSERT INTO app.sensitive_column (table_card_id, column_name, sensitivity, reason)
    SELECT table_card_id, 'email', 'personal_data', 'Customer e-mail address.'
    FROM card
"""

Event = tuple[str, dict[str, Any]]

@dataclass
class FakeEmbedder:
    available: bool = True
    batches: list[int] = field(default_factory=list)
    provider: str = MOCK_PROVIDER
    model: str = MOCK_MODEL

    def embed_passages(self, texts: list[str]) -> list[list[float]]:
        if not self.available:
            raise EmbeddingUnavailableError(EMBEDDER_DOWN)
        self.batches.append(len(texts))
        return [[MOCK_VECTOR_VALUE] * EMBEDDING_DIMENSIONS for _ in texts]

    def embed_query(self, text: str) -> list[float]:
        return self.embed_passages([text])[0]

@dataclass(frozen=True)
class FakeLLMClient:
    replies: list[str | LLMError]
    model: str = FAKE_MODEL
    prompts: list[str] = field(default_factory=list)
    available: bool = True

    def is_available(self) -> bool:
        return self.available

    def complete(self, system_prompt: str, user_prompt: str) -> LLMReply:
        self.prompts.append(user_prompt)
        reply = self.replies.pop(0)
        if isinstance(reply, LLMError):
            raise reply
        return LLMReply(content=reply, prompt_tokens=FAKE_PROMPT_TOKENS, completion_tokens=FAKE_COMPLETION_TOKENS)

def sql_reply(sql: str) -> str:
    return json.dumps({"kind": "sql", "sql": sql, "tables_used": ["retail.receipt"]})

def parse_events(stream: str) -> list[Event]:
    events = []
    for block in filter(None, stream.split("\n\n")):
        name_line, data_line = block.split("\n")
        events.append((name_line.removeprefix(EVENT_PREFIX), json.loads(data_line.removeprefix(DATA_PREFIX))))
    return events

def event_names(events: list[Event]) -> list[str]:
    return [f"{name}:{data['step']}" if "step" in data else name for name, data in events]

def open_target(connection_id: int) -> AgentTarget:
    agent = app.state.agent
    with agent.pool.connection() as connection:
        return open_agent_target(connection, agent.cipher, connection_id)

def sync_counts(body: dict) -> tuple[int, int]:
    return body["generated_table_cards"], body["detected_sensitive_columns"]

def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line("markers", ENGINES_MARKER)

@pytest.fixture(scope="session")
def client() -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client

@pytest.fixture
def use_agent(client: TestClient) -> Iterator[Callable[..., AgentService]]:
    original = app.state.agent

    def install(**changes: Any) -> AgentService:
        agent = replace(original, **{key: value for key, value in changes.items() if key != "llm"})
        app.state.agent = with_llm(agent, changes["llm"]) if "llm" in changes else agent
        return app.state.agent

    yield install
    app.state.agent = original

@pytest.fixture
def mock_embedder(use_agent: Callable[..., AgentService]) -> Callable[[FakeEmbedder], FakeEmbedder]:
    def install(embedder: FakeEmbedder) -> FakeEmbedder:
        use_agent(embedder=embedder)
        return embedder

    return install

@pytest.fixture
def unique_name() -> Callable[[], str]:
    return lambda: f"{NAME_PREFIX}-{uuid4().hex}"

@pytest.fixture
def create_connection(client: TestClient, unique_name: Callable[[], str]) -> Iterator[Callable[..., dict]]:
    created_ids: list[int] = []

    def create(**overrides: object) -> dict:
        payload = {"database_type": "postgresql", "name": unique_name(), "host": "db.example.test", "port": 5432, "database_name": "sales"}
        response = client.post("/connections", json=payload | overrides)
        assert response.status_code == 201, response.text
        body = response.json()
        created_ids.append(body["connection_id"])
        return body

    yield create
    for connection_id in created_ids:
        client.delete(f"/connections/{connection_id}")

@pytest.fixture
def analyst_password() -> str:
    return os.environ["RETAIL_DB_ANALYST_PASSWORD"]

@pytest.fixture
def retail_connection(create_connection: Callable[..., dict], analyst_password: str) -> dict:
    return create_connection(host=RETAIL_HOST, port=RETAIL_PORT, database_name="retail", username="analyst", password=analyst_password)

@pytest.fixture
def app_db() -> Iterator[psycopg.Connection]:
    with psycopg.connect(
        host=settings.app_db_host,
        port=settings.app_db_port,
        dbname=settings.app_db_name,
        user=settings.app_db_user,
        password=settings.app_db_password.get_secret_value(),
        autocommit=True
    ) as connection:
        yield connection

@pytest.fixture
def sensitive_email(retail_connection: dict, app_db: psycopg.Connection) -> dict:
    app_db.execute(INSERT_SENSITIVE_EMAIL, (retail_connection["connection_id"],))
    return retail_connection

@pytest.fixture
def mock_embedding_cleanup(app_db: psycopg.Connection) -> Iterator[None]:
    yield
    for statement in DELETE_MOCK_EMBEDDINGS:
        app_db.execute(statement, (MOCK_PROVIDER,))

@pytest.fixture
def index(client: TestClient, mock_embedder: Callable[[FakeEmbedder], FakeEmbedder], mock_embedding_cleanup: None) -> Callable[[int], dict]:
    mock_embedder(FakeEmbedder())

    def run(connection_id: int) -> dict:
        response = client.post(f"/connections/{connection_id}/index")
        assert response.status_code == 200, response.text
        return response.json()

    return run

@pytest.fixture(scope="session")
def embedder(client: TestClient) -> Embedder:
    return app.state.agent.embedder

@pytest.fixture(scope="session")
def retail_connection_id(client: TestClient) -> Iterator[int]:
    with temporary_retail_connection(client, EvaluationSettings()) as connection_id:
        yield connection_id

@pytest.fixture(scope="session")
def indexed_retail(client: TestClient, embedder: Embedder, retail_connection_id: int) -> dict[str, Any]:
    response = client.post(f"/connections/{retail_connection_id}/index")
    assert response.status_code == 200, response.text
    return response.json()

@pytest.fixture
def run_agent(client: TestClient, retail_connection_id: int, indexed_retail: dict[str, Any]) -> Callable[..., list[Event]]:
    def run(llm: FakeLLMClient, question: str, timeout_seconds: float | None = None, **extra: Any) -> list[Event]:
        agent = with_llm(app.state.agent, llm)
        request = Nl2SqlRequest(connection_id=retail_connection_id, question=question, **extra)
        events = stream_nl2sql(agent.graph, llm, request, agent.timeout_seconds if timeout_seconds is None else timeout_seconds)
        return [(event.name, event.data) for event in events]

    return run

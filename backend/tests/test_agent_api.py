from collections.abc import Callable
import psycopg
import pytest
from fastapi.testclient import TestClient
from app.agent.errors import LLMError
from app.agent.router import AGENT_FAILED
from app.agent.service import AgentService
from tests.conftest import FAKE_MODEL, FakeEmbedder, FakeLLMClient, event_names, parse_events, sql_reply

MISSING_ID = 2147483647
QUESTION = "How many stores are there?"
TURKISH_QUESTION = "Kaç mağaza var?"
VALID_SQL = "SELECT COUNT(*) AS stores FROM retail.store AS s"
SELECT_AGENT_RUN = """
    SELECT connection_profile_id, question, outcome, provider, model, prompt_tokens, completion_tokens, attempts, query_history_id
    FROM app.agent_run
    WHERE agent_run_id = %s
"""
COUNT_AGENT_RUNS = "SELECT count(*) FROM app.agent_run WHERE connection_profile_id = %s"
SELECT_SYNCED_AT = "SELECT semantic_synced_at FROM app.connection_profile WHERE connection_profile_id = %s"
SELECT_DETECTED_COLUMNS = """
    SELECT tc.table_name, sc.column_name
    FROM app.sensitive_column AS sc
    JOIN app.table_card AS tc USING (table_card_id)
    WHERE tc.connection_profile_id = %s AND sc.source = 'detected'
    ORDER BY tc.table_name, sc.column_name
"""
CLOSED_PORT = 1
USAGE_KEYS = {"provider", "model", "prompt_tokens", "completion_tokens", "attempts", "latency_ms"}
SUCCESS_STEPS = [
    "step_started:retrieve",
    "step_finished:retrieve",
    "step_started:generate",
    "step_finished:generate",
    "step_started:explain",
    "step_finished:explain"
]

class BrokenLLMClient(FakeLLMClient):
    def complete(self, system_prompt: str, user_prompt: str) -> None:
        raise RuntimeError("unexpected")

def ask(client: TestClient, connection_id: int, question: str = QUESTION, **extra: object) -> list[tuple[str, dict]]:
    response = client.post("/nl2sql", json={"connection_id": connection_id, "question": question} | extra)
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("text/event-stream")
    return parse_events(response.text)

def install_llm(use_agent: Callable[..., AgentService], *replies: str | LLMError) -> FakeLLMClient:
    llm = FakeLLMClient(list(replies))
    use_agent(llm=llm, embedder=FakeEmbedder())
    return llm

@pytest.mark.parametrize("available", [True, False])
def test_status_reports_the_active_model(client: TestClient, use_agent: Callable[..., AgentService], available: bool) -> None:
    use_agent(llm=FakeLLMClient([], available=available))
    assert client.get("/agent/status").json() == {"available": available, "model": FAKE_MODEL}

def test_status_without_language_model_reports_the_configured_model(client: TestClient, use_agent: Callable[..., AgentService]) -> None:
    use_agent(llm=None, configured_model="configured-model")
    assert client.get("/agent/status").json() == {"available": False, "model": "configured-model"}

def test_nl2sql_streams_steps_and_records_the_run(
    client: TestClient,
    use_agent: Callable[..., AgentService],
    retail_connection: dict,
    app_db: psycopg.Connection
) -> None:
    install_llm(use_agent, sql_reply(VALID_SQL))
    connection_id = retail_connection["connection_id"]
    events = ask(client, connection_id)
    assert event_names(events) == SUCCESS_STEPS + ["sql_ready"]
    assert all(set(data) == {"step"} for name, data in events if name == "step_started")
    assert all(set(data) == {"step", "duration"} for name, data in events if name == "step_finished")
    final = events[-1][1]
    assert (final["sql"], final["tables_used"], final["language"]) == (VALID_SQL, ["retail.receipt"], "en")
    assert set(final["usage"]) == USAGE_KEYS
    row = app_db.execute(SELECT_AGENT_RUN, (final["agent_run_id"],)).fetchone()
    assert row == (connection_id, QUESTION, "sql", "openai", FAKE_MODEL, 120, 30, 1, None)

@pytest.mark.parametrize(("reply", "event", "key"), [
    ('{"kind": "clarification", "message": "Which year?"}', "clarification", "question"),
    ('{"kind": "refusal", "message": "Cannot answer."}', "refusal", "message"),
    (LLMError("LLM failed."), "error", "message")
])
def test_final_events_record_outcome_and_language(
    client: TestClient,
    use_agent: Callable[..., AgentService],
    retail_connection: dict,
    app_db: psycopg.Connection,
    reply: str | LLMError,
    event: str,
    key: str
) -> None:
    install_llm(use_agent, reply)
    name, data = ask(client, retail_connection["connection_id"], TURKISH_QUESTION)[-1]
    assert (name, data["language"]) == (event, "tr")
    assert data[key]
    assert app_db.execute(SELECT_AGENT_RUN, (data["agent_run_id"],)).fetchone()[2] == event

def test_follow_up_inherits_the_conversation_language(client: TestClient, use_agent: Callable[..., AgentService], retail_connection: dict) -> None:
    install_llm(use_agent, sql_reply(VALID_SQL))
    turns = [{"question": TURKISH_QUESTION, "sql": VALID_SQL}]
    assert ask(client, retail_connection["connection_id"], "online?", previous_turns=turns)[-1][1]["language"] == "tr"

def test_nl2sql_without_language_model_returns_one_error(
    client: TestClient,
    use_agent: Callable[..., AgentService],
    retail_connection: dict
) -> None:
    use_agent(llm=None)
    events = ask(client, retail_connection["connection_id"])
    assert [name for name, _ in events] == ["error"]
    assert (events[0][1]["language"], events[0][1]["usage"]["attempts"]) == ("en", 0)

def test_unexpected_failure_ends_with_single_error(
    client: TestClient,
    use_agent: Callable[..., AgentService],
    retail_connection: dict,
    app_db: psycopg.Connection
) -> None:
    use_agent(llm=BrokenLLMClient([]), embedder=FakeEmbedder())
    connection_id = retail_connection["connection_id"]
    events = ask(client, connection_id)
    assert [event for event in events if event[0] == "error"] == [("error", {"message": AGENT_FAILED, "language": "en"})]
    assert events[-1][0] == "error"
    assert app_db.execute(COUNT_AGENT_RUNS, (connection_id,)).fetchone()[0] == 0

def test_unavailable_embedder_ends_with_error(client: TestClient, use_agent: Callable[..., AgentService], retail_connection: dict) -> None:
    use_agent(llm=FakeLLMClient([]), embedder=FakeEmbedder(available=False))
    events = ask(client, retail_connection["connection_id"])
    assert event_names(events) == ["step_started:retrieve", "step_finished:retrieve", "error"]

def test_nl2sql_accepts_at_most_three_previous_turns(client: TestClient, retail_connection: dict) -> None:
    turns = [{"question": "Hi", "sql": "SELECT 1"}] * 4
    payload = {"connection_id": retail_connection["connection_id"], "question": QUESTION, "previous_turns": turns}
    assert client.post("/nl2sql", json=payload).status_code == 422

def test_nl2sql_rejects_an_empty_question(client: TestClient, retail_connection: dict) -> None:
    assert client.post("/nl2sql", json={"connection_id": retail_connection["connection_id"], "question": ""}).status_code == 422

def test_nl2sql_missing_connection_returns_404(client: TestClient, use_agent: Callable[..., AgentService]) -> None:
    use_agent(llm=FakeLLMClient([]))
    assert client.post("/nl2sql", json={"connection_id": MISSING_ID, "question": QUESTION}).status_code == 404

def test_nl2sql_syncs_semantic_layer_before_first_call(
    client: TestClient,
    use_agent: Callable[..., AgentService],
    retail_connection: dict,
    app_db: psycopg.Connection
) -> None:
    install_llm(use_agent, '{"kind": "refusal", "message": "No."}')
    connection_id = retail_connection["connection_id"]
    assert app_db.execute(SELECT_SYNCED_AT, (connection_id,)).fetchone() == (None,)
    assert ask(client, connection_id)[-1][0] == "refusal"
    assert app_db.execute(SELECT_SYNCED_AT, (connection_id,)).fetchone()[0] is not None
    assert app_db.execute(SELECT_DETECTED_COLUMNS, (connection_id,)).fetchall() == [("customer", "email"), ("customer", "phone")]

def test_nl2sql_unreachable_target_sends_single_error(
    client: TestClient,
    use_agent: Callable[..., AgentService],
    create_connection: Callable[..., dict]
) -> None:
    llm = install_llm(use_agent)
    created = create_connection(host="127.0.0.1", port=CLOSED_PORT, database_name="retail", username="analyst")
    events = ask(client, created["connection_id"])
    assert [name for name, _ in events] == ["error"]
    assert events[0][1]["message"] and events[0][1]["language"] == "en"
    assert llm.prompts == []

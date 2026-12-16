import json
from collections.abc import Callable
from typing import Any
import pytest
from app.agent.errors import LLMError
from app.agent.flow import MAX_FULL_SCHEMA_TABLES, TIMED_OUT, AgentNodes, conversation_language, junction_tables, select_tables, step_name
from app.agent.llm import LLM_PROVIDER
from app.agent.prompts import NO_JSON_OBJECT
from app.agent.tools import AgentTarget
from app.catalog.schemas import Catalog, CatalogForeignKey, CatalogTable
from app.settings import MAX_ATTEMPTS
from .conftest import FAKE_COMPLETION_TOKENS, FAKE_MODEL, FAKE_PROMPT_TOKENS, Event, FakeLLMClient, event_names, sql_reply

VALID_SQL = "SELECT COUNT(*) AS receipts FROM retail.receipt AS r;"
UNKNOWN_COLUMN_SQL = "SELECT r.total FROM retail.receipt AS r;"
PLAN_ERROR_SQL = "SELECT no_such_function(r.receipt_id) AS value FROM retail.receipt AS r;"
SENSITIVE_SQL = "SELECT cu.email FROM retail.customer AS cu;"
QUESTION = "2025'te kaç fiş kesildi?"
SUCCESS_EVENTS = [
    "step_started:retrieve",
    "step_finished:retrieve",
    "step_started:generate",
    "step_finished:generate",
    "step_started:explain",
    "step_finished:explain",
    "sql_ready"
]

RunAgent = Callable[..., list[Event]]

def foreign_key(table: str) -> CatalogForeignKey:
    return CatalogForeignKey(
        name=f"fk_{table}",
        columns=[f"{table}_id"],
        referenced_schema="retail",
        referenced_table=table,
        referenced_columns=[f"{table}_id"]
    )

def catalog_table(name: str, *references: str) -> CatalogTable:
    return CatalogTable(
        schema_name="retail",
        table_name=name,
        estimated_row_count=None,
        columns=[],
        primary_key=[],
        unique_constraints=[],
        foreign_keys=[foreign_key(reference) for reference in references]
    )

CATALOG = Catalog(
    search_path=["retail"],
    tables=[
        catalog_table("receipt", "store", "customer"),
        catalog_table("product", "brand"),
        catalog_table("receipt_line", "receipt", "product"),
        catalog_table("payment", "receipt", "payment_method"),
        catalog_table("store"),
        catalog_table("customer"),
        catalog_table("brand"),
        catalog_table("payment_method")
    ]
)

LARGE_CATALOG = Catalog(search_path=["retail"], tables=CATALOG.tables + [catalog_table(f"table_{index}") for index in range(MAX_FULL_SCHEMA_TABLES)])

def test_junction_tables_connect_two_selected_tables() -> None:
    assert junction_tables(CATALOG, ["retail.receipt", "retail.product"]) == ["retail.receipt_line"]

def test_junction_tables_need_two_selected_references() -> None:
    assert junction_tables(CATALOG, ["retail.receipt"]) == []

def test_junction_tables_skip_tables_already_selected() -> None:
    assert junction_tables(CATALOG, ["retail.receipt", "retail.product", "retail.receipt_line"]) == []

@pytest.mark.parametrize("card_tables", [[], ["retail.brand"]])
def test_small_schema_is_sent_completely(card_tables: list[str]) -> None:
    catalog = Catalog(search_path=["retail"], tables=LARGE_CATALOG.tables[:MAX_FULL_SCHEMA_TABLES])
    assert select_tables(catalog, card_tables) == [f"retail.{table.table_name}" for table in catalog.tables]

def test_large_schema_uses_cards_in_order_and_adds_junctions() -> None:
    selected = select_tables(LARGE_CATALOG, ["retail.payment_method", "retail.receipt", "retail.receipt", "retail.store"])
    assert selected == ["retail.payment_method", "retail.receipt", "retail.store", "retail.payment"]

def test_select_tables_ignores_cards_missing_from_catalog() -> None:
    assert select_tables(LARGE_CATALOG, ["retail.old_table", "retail.brand"]) == ["retail.brand"]

def test_large_schema_without_cards_sends_the_first_tables() -> None:
    selected = select_tables(LARGE_CATALOG, [])
    assert selected == [f"retail.{table.table_name}" for table in LARGE_CATALOG.tables[:MAX_FULL_SCHEMA_TABLES]]

@pytest.mark.parametrize(
    ("question", "language"),
    [
        ("Kaç fiş kesildi?", "tr"),
        ("en cok satan urun hangisi", "tr"),
        ("ISITICI SATIŞLARI", "tr"),
        ("Show net revenue by month.", "en"),
        ("Which store sold the most?", "en")
    ]
)
def test_first_question_sets_the_language(question: str, language: str) -> None:
    assert conversation_language([question]) == language

@pytest.mark.parametrize(("question", "language"), [
    ("Peki sadece fiziksel olanlar?", "tr"),
    ("sadece 2025", "tr"),
    ("Now show the average basket size by month instead", "en")
])
def test_short_follow_up_keeps_the_previous_language(question: str, language: str) -> None:
    assert conversation_language(["Kaç fiş kesildi?", "bir de online olan", question]) == language

def test_step_name_numbers_retries() -> None:
    assert [step_name("generate", attempt) for attempt in range(1, MAX_ATTEMPTS + 1)] == ["generate", "generate #2", "generate #3"]

def test_flow_returns_sql_on_first_attempt(run_agent: RunAgent) -> None:
    events = run_agent(FakeLLMClient([sql_reply(VALID_SQL)]), QUESTION)
    assert event_names(events) == SUCCESS_EVENTS
    name, data = events[-1]
    assert data["sql"] == VALID_SQL
    assert data["tables_used"] == ["retail.receipt"]
    assert data["language"] == "tr"
    assert "assumptions" not in data
    assert data["usage"]["provider"] == LLM_PROVIDER
    assert data["usage"]["model"] == FAKE_MODEL
    assert data["usage"]["prompt_tokens"] == FAKE_PROMPT_TOKENS
    assert data["usage"]["completion_tokens"] == FAKE_COMPLETION_TOKENS
    assert data["usage"]["attempts"] == 1
    assert data["usage"]["latency_ms"] >= 0

def test_step_events_report_only_step_and_duration(run_agent: RunAgent) -> None:
    events = run_agent(FakeLLMClient([sql_reply(VALID_SQL)]), QUESTION)
    finished = [data for name, data in events if name == "step_finished"]
    assert all(set(data) == {"step", "duration"} and isinstance(data["duration"], int) for data in finished)

def test_flow_stops_when_the_deadline_has_passed(run_agent: RunAgent) -> None:
    llm = FakeLLMClient([sql_reply(VALID_SQL)])
    events = run_agent(llm, QUESTION, timeout_seconds=0)
    assert events[-1][0] == "error"
    assert events[-1][1]["message"] == TIMED_OUT.format(seconds=0)
    assert llm.prompts == []

def test_flow_retries_after_broken_json(run_agent: RunAgent) -> None:
    llm = FakeLLMClient(["SELECT 1", sql_reply(VALID_SQL)])
    events = run_agent(llm, QUESTION)
    assert "step_started:generate #2" in event_names(events)
    assert "step_started:explain #2" in event_names(events)
    assert events[-1][0] == "sql_ready"
    assert events[-1][1]["usage"]["attempts"] == 2
    assert NO_JSON_OBJECT in llm.prompts[1]

def test_flow_sends_validation_problems_back_to_the_model(run_agent: RunAgent) -> None:
    llm = FakeLLMClient([sql_reply(UNKNOWN_COLUMN_SQL), sql_reply(VALID_SQL)])
    events = run_agent(llm, QUESTION)
    assert events[-1][0] == "sql_ready"
    assert f"Rejected SQL: {UNKNOWN_COLUMN_SQL}" in llm.prompts[1]
    assert "total" in llm.prompts[1].split("Problems:")[1]

def test_plan_errors_reach_the_model_without_the_check_message(run_agent: RunAgent) -> None:
    llm = FakeLLMClient([sql_reply(PLAN_ERROR_SQL), sql_reply(VALID_SQL)])
    events = run_agent(llm, QUESTION)
    problems = llm.prompts[1].split("Problems:")[1]
    assert events[-1][0] == "sql_ready"
    assert "no_such_function" in problems
    assert "Query plan" not in problems

def test_flow_gives_up_after_three_attempts(run_agent: RunAgent) -> None:
    llm = FakeLLMClient([sql_reply(SENSITIVE_SQL)] * MAX_ATTEMPTS)
    events = run_agent(llm, "Müşterilerin e-posta adresleri neler?")
    name, data = events[-1]
    assert name == "error"
    assert data["message"].startswith(f"The generated SQL did not pass validation after {MAX_ATTEMPTS} attempts")
    assert "sensitive" in data["message"]
    assert data["usage"]["attempts"] == MAX_ATTEMPTS
    assert len(llm.prompts) == MAX_ATTEMPTS

def test_flow_gives_up_after_three_broken_replies(run_agent: RunAgent) -> None:
    events = run_agent(FakeLLMClient(["no json"] * MAX_ATTEMPTS), QUESTION)
    assert events[-1][0] == "error"
    assert "explain" not in " ".join(event_names(events))

def test_flow_stops_on_clarification(run_agent: RunAgent) -> None:
    llm = FakeLLMClient([json.dumps({"kind": "clarification", "message": "Hangi mağaza?"})])
    events = run_agent(llm, "Satışlar nasıl?")
    assert event_names(events)[-3:] == ["step_started:generate", "step_finished:generate", "clarification"]
    assert events[-1][1]["question"] == "Hangi mağaza?"

def test_flow_stops_on_refusal(run_agent: RunAgent) -> None:
    llm = FakeLLMClient([json.dumps({"kind": "refusal", "message": "Only read-only questions are supported."})])
    events = run_agent(llm, "Delete all receipts.")
    assert events[-1][0] == "refusal"
    assert events[-1][1]["message"] == "Only read-only questions are supported."
    assert events[-1][1]["usage"]["attempts"] == 1

def test_flow_reports_language_model_errors(run_agent: RunAgent) -> None:
    events = run_agent(FakeLLMClient([LLMError("Language model request failed: Connection error.")]), QUESTION)
    assert events[-1][0] == "error"
    assert events[-1][1]["message"] == "Language model request failed: Connection error."
    assert events[-1][1]["usage"]["prompt_tokens"] == 0

def test_previous_turns_reach_the_prompt_and_set_the_language(run_agent: RunAgent) -> None:
    llm = FakeLLMClient([sql_reply(VALID_SQL)])
    turns = [{"question": QUESTION, "sql": VALID_SQL}, {"question": "Satışlar nasıl?", "sql": None}]
    run_agent(llm, "sadece online", previous_turns=turns)
    assert f"Question: {QUESTION}\nSQL: {VALID_SQL}\nQuestion: Satışlar nasıl?\nSQL: none" in llm.prompts[0]
    assert "Question language: Turkish" in llm.prompts[0]

def test_search_uses_the_latest_previous_question(run_agent: RunAgent, monkeypatch: pytest.MonkeyPatch) -> None:
    searched: list[list[str]] = []
    load_context = AgentNodes.load_context

    def record(nodes: AgentNodes, target: AgentTarget, connection_id: int, questions: list[str]) -> Any:
        searched.append(questions)
        return load_context(nodes, target, connection_id, questions)

    monkeypatch.setattr(AgentNodes, "load_context", record)
    turns = [{"question": "Kaç müşteri var?", "sql": VALID_SQL}, {"question": QUESTION, "sql": VALID_SQL}]
    run_agent(FakeLLMClient([sql_reply(VALID_SQL)]), "sadece online", previous_turns=turns)
    assert searched == [[QUESTION, "sadece online"]]

def test_all_retail_tables_reach_the_prompt(run_agent: RunAgent) -> None:
    llm = FakeLLMClient([sql_reply(VALID_SQL)])
    run_agent(llm, QUESTION)
    assert llm.prompts[0].count("Table retail.") == 13

def test_retrieval_marks_sensitive_columns_and_category_values(run_agent: RunAgent) -> None:
    llm = FakeLLMClient([sql_reply(VALID_SQL)])
    run_agent(llm, "Müşteri segmentlerine göre müşteri sayısı nedir?")
    prompt = llm.prompts[0]
    assert "Table retail.customer" in prompt
    assert "- email text SENSITIVE (never use)" in prompt
    assert "values: Bireysel, Kurumsal, Premium" in prompt
    assert "Question language: Turkish" in prompt

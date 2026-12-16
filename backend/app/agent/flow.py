import re
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from functools import reduce
from typing import Any, Literal, TypedDict
import psycopg
from langgraph.config import get_stream_writer
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from psycopg_pool import ConnectionPool
from ..adapters.protocol import TargetDatabaseError
from ..catalog.schemas import Catalog, CatalogTable
from ..connections.repository import ConnectionNotFoundError
from ..dependencies import PasswordCipher
from ..settings import MAX_ATTEMPTS
from .embedding import Embedder
from .errors import AgentError, InvalidGenerationError
from .llm import LLM_PROVIDER, LLMClient, LLMReply
from .prompts import SYSTEM_PROMPT, Generation, PromptContext, PromptInput, build_user_prompt, parse_generation
from .schemas import Nl2SqlRequest, PreviousTurn
from .semantic import SemanticStore
from .tools import AgentTarget, explain, open_agent_target, schema_context, table_name

MAX_FULL_SCHEMA_TABLES = 30
MIN_JUNCTION_REFERENCES = 2
MILLISECONDS_PER_SECOND = 1000
RETRIEVE_NODE = "retrieve"
GENERATE_NODE = "generate"
EXPLAIN_NODE = "explain"
PLAN_RULE_CODE = "explain_cost"
RETRY_STEP_NAME = "{node} #{attempt}"
TABLE_NAME = "{schema}.{table}"
STEP_STARTED_EVENT = "step_started"
STEP_FINISHED_EVENT = "step_finished"
FINAL_EVENT_NAMES = {"sql": "sql_ready", "clarification": "clarification", "refusal": "refusal", "error": "error"}
ISSUE_SEPARATOR = "; "
NO_TABLES = "No tables were found for this connection."
CONNECTION_REMOVED = "The connection was removed."
SEMANTIC_SEARCH_FAILED = "Semantic search in the application database failed."
INVALID_SQL = "The generated SQL did not pass validation after {attempts} attempts: {issues}"
INVALID_REPLY = "The language model did not return a valid reply after {attempts} attempts: {issues}"
TIMED_OUT = "The agent did not finish within {seconds} seconds."
STREAM_ENDED = "The agent finished without a result."
LLM_NOT_CONFIGURED = "No language model is configured. Set OPENAI_API_KEY and OPENAI_MODEL."
TURKISH_CHARACTERS = frozenset("çğıöşüÇĞİÖŞÜ")
TURKISH_WORDS = frozenset({"kac", "hangi", "nedir", "nelerdir", "goster", "listele", "toplam", "gore", "ile", "ve", "icin", "mi", "mu", "kadar", "yil", "ay", "musteri", "urun", "satis", "magaza", "ciro", "en", "cok"})
WORD_PATTERN = re.compile(r"\w+")
MAX_SHORT_QUESTION_WORDS = 5
DEFAULT_LANGUAGE = "en"
QUESTION_SEPARATOR = "\n"

OutcomeKind = Literal["sql", "clarification", "refusal", "error"]

@dataclass(frozen=True)
class Outcome:
    kind: OutcomeKind
    message: str

@dataclass(frozen=True)
class AgentEvent:
    name: str
    data: dict[str, Any]
    outcome: OutcomeKind | None = None

@dataclass(frozen=True)
class TokenUsage:
    prompt_tokens: int
    completion_tokens: int

    def add(self, reply: LLMReply) -> TokenUsage:
        return TokenUsage(prompt_tokens=self.prompt_tokens + reply.prompt_tokens, completion_tokens=self.completion_tokens + reply.completion_tokens)

class AgentState(TypedDict):
    question: str
    language: str
    connection_id: int
    timeout_seconds: float
    deadline: float
    target: AgentTarget | None
    previous_turns: list[PreviousTurn]
    context: PromptContext | None
    sql: str | None
    issues: list[str]
    attempt: int
    generation: Generation | None
    outcome: Outcome | None
    usage: TokenUsage

def elapsed_ms(started_at: float) -> int:
    return round((time.perf_counter() - started_at) * MILLISECONDS_PER_SECOND)

def detect_language(question: str, inherited: str) -> str:
    words = WORD_PATTERN.findall(question.lower())
    if any(character in TURKISH_CHARACTERS for character in question) or TURKISH_WORDS.intersection(words):
        return "tr"
    return inherited if len(words) <= MAX_SHORT_QUESTION_WORDS else DEFAULT_LANGUAGE

def conversation_language(questions: list[str]) -> str:
    return reduce(lambda inherited, question: detect_language(question, inherited), questions, DEFAULT_LANGUAGE)

def request_language(request: Nl2SqlRequest) -> str:
    return conversation_language([turn.question for turn in request.previous_turns] + [request.question])

def step_name(node: str, attempt: int) -> str:
    return node if attempt <= 1 else RETRY_STEP_NAME.format(node=node, attempt=attempt)

@contextmanager
def reported_step(node: str, attempt: int) -> Iterator[None]:
    write = get_stream_writer()
    step = step_name(node, attempt)
    started_at = time.perf_counter()
    write(AgentEvent(STEP_STARTED_EVENT, {"step": step}))
    try:
        yield
    finally:
        write(AgentEvent(STEP_FINISHED_EVENT, {"step": step, "duration": elapsed_ms(started_at)}))

def referenced_tables(table: CatalogTable) -> set[str]:
    return {TABLE_NAME.format(schema=key.referenced_schema, table=key.referenced_table) for key in table.foreign_keys}

def junction_tables(catalog: Catalog, selected: list[str]) -> list[str]:
    chosen = set(selected)
    return [
        table_name(table)
        for table in catalog.tables
        if table_name(table) not in chosen and len(referenced_tables(table) & chosen) >= MIN_JUNCTION_REFERENCES
    ]

def select_tables(catalog: Catalog, card_tables: list[str]) -> list[str]:
    names = [table_name(table) for table in catalog.tables]
    if len(names) <= MAX_FULL_SCHEMA_TABLES:
        return names
    selected = [name for name in dict.fromkeys(card_tables) if name in names] or names[:MAX_FULL_SCHEMA_TABLES]
    return selected + junction_tables(catalog, selected)

def failed_issues(state: AgentState, issues: list[str], template: str) -> dict[str, Any]:
    if state["attempt"] < MAX_ATTEMPTS:
        return {"issues": issues}
    message = template.format(attempts=state["attempt"], issues=ISSUE_SEPARATOR.join(issues))
    return {"issues": issues, "outcome": Outcome(kind="error", message=message)}

@dataclass(frozen=True)
class AgentNodes:
    llm: LLMClient
    store: SemanticStore
    embedder: Embedder
    pool: ConnectionPool
    cipher: PasswordCipher

    def open_target(self, connection_id: int) -> AgentTarget:
        with self.pool.connection() as connection:
            return open_agent_target(connection, self.cipher, connection_id)

    def load_context(self, target: AgentTarget, connection_id: int, questions: list[str]) -> PromptContext:
        vector = self.embedder.embed_query(QUESTION_SEPARATOR.join(questions))
        semantic = self.store.search(connection_id, self.embedder.provider, self.embedder.model, vector)
        card_tables = [TABLE_NAME.format(schema=card.schema_name, table=card.table_name) for card in semantic.table_cards]
        tables = select_tables(target.catalog, card_tables)
        if not tables:
            raise AgentError(NO_TABLES)
        return PromptContext(tables=schema_context(target, tables), semantic=semantic)

    def retrieve(self, state: AgentState) -> dict[str, Any]:
        questions = [turn.question for turn in state["previous_turns"][-1:]] + [state["question"]]
        with reported_step(RETRIEVE_NODE, 1):
            try:
                target = self.open_target(state["connection_id"])
                context = self.load_context(target, state["connection_id"], questions)
            except (AgentError, TargetDatabaseError) as error:
                return {"outcome": Outcome(kind="error", message=error.message)}
            except ConnectionNotFoundError:
                return {"outcome": Outcome(kind="error", message=CONNECTION_REMOVED)}
            except psycopg.Error:
                return {"outcome": Outcome(kind="error", message=SEMANTIC_SEARCH_FAILED)}
        return {"target": target, "context": context}

    def generate(self, state: AgentState) -> dict[str, Any]:
        attempt = state["attempt"] + 1
        if time.perf_counter() >= state["deadline"]:
            return {"outcome": Outcome(kind="error", message=TIMED_OUT.format(seconds=round(state["timeout_seconds"])))}
        prompt = PromptInput(
            question=state["question"],
            language=state["language"],
            dialect=state["target"].dialect,
            context=state["context"],
            previous_turns=state["previous_turns"],
            sql=state["sql"],
            issues=state["issues"]
        )
        with reported_step(GENERATE_NODE, attempt):
            try:
                reply = self.llm.complete(SYSTEM_PROMPT, build_user_prompt(prompt))
            except AgentError as error:
                return {"attempt": attempt, "outcome": Outcome(kind="error", message=error.message)}
        updated = {"attempt": attempt, "usage": state["usage"].add(reply)}
        try:
            generation = parse_generation(reply.content)
        except InvalidGenerationError as error:
            return updated | {"generation": None} | failed_issues(state | updated, [error.message], INVALID_REPLY)
        if generation.kind != "sql":
            return updated | {"generation": generation, "outcome": Outcome(kind=generation.kind, message=generation.message or "")}
        return updated | {"generation": generation, "sql": generation.sql, "issues": []}

    def explain(self, state: AgentState) -> dict[str, Any]:
        with reported_step(EXPLAIN_NODE, state["attempt"]):
            result = explain(state["target"], state["sql"] or "")
        if result.status is None:
            return {"outcome": Outcome(kind="sql", message="")}
        failed = [validation.message for validation in result.validations if not validation.passed and validation.rule_code != PLAN_RULE_CODE]
        messages = failed + [result.error_message or ""]
        return failed_issues(state, [message for message in dict.fromkeys(messages) if message], INVALID_SQL)

def route_after_retrieve(state: AgentState) -> str:
    return END if state["outcome"] is not None else GENERATE_NODE

def route_after_generate(state: AgentState) -> str:
    if state["outcome"] is not None:
        return END
    return GENERATE_NODE if state["generation"] is None else EXPLAIN_NODE

def route_after_explain(state: AgentState) -> str:
    return END if state["outcome"] is not None else GENERATE_NODE

def build_graph(nodes: AgentNodes) -> CompiledStateGraph:
    graph = StateGraph(AgentState)
    graph.add_node(RETRIEVE_NODE, nodes.retrieve)
    graph.add_node(GENERATE_NODE, nodes.generate)
    graph.add_node(EXPLAIN_NODE, nodes.explain)
    graph.add_edge(START, RETRIEVE_NODE)
    graph.add_conditional_edges(RETRIEVE_NODE, route_after_retrieve, [GENERATE_NODE, END])
    graph.add_conditional_edges(GENERATE_NODE, route_after_generate, [GENERATE_NODE, EXPLAIN_NODE, END])
    graph.add_conditional_edges(EXPLAIN_NODE, route_after_explain, [GENERATE_NODE, END])
    return graph.compile()

def initial_state(request: Nl2SqlRequest, timeout_seconds: float) -> AgentState:
    return AgentState(
        question=request.question,
        language=request_language(request),
        connection_id=request.connection_id,
        timeout_seconds=timeout_seconds,
        deadline=time.perf_counter() + timeout_seconds,
        target=None,
        previous_turns=request.previous_turns,
        context=None,
        sql=None,
        issues=[],
        attempt=0,
        generation=None,
        outcome=None,
        usage=TokenUsage(prompt_tokens=0, completion_tokens=0)
    )

def usage_data(model: str, state: AgentState | None, started_at: float) -> dict[str, Any]:
    usage = state["usage"] if state else TokenUsage(prompt_tokens=0, completion_tokens=0)
    return {
        "provider": LLM_PROVIDER,
        "model": model,
        "prompt_tokens": usage.prompt_tokens,
        "completion_tokens": usage.completion_tokens,
        "attempts": state["attempt"] if state else 0,
        "latency_ms": elapsed_ms(started_at)
    }

def final_event(state: AgentState, usage: dict[str, Any]) -> AgentEvent:
    outcome = state["outcome"] or Outcome(kind="error", message=STREAM_ENDED)
    common = {"language": state["language"], "usage": usage}
    if outcome.kind == "sql":
        generation = state["generation"]
        tables_used = generation.tables_used if generation else []
        data = {"sql": state["sql"], "tables_used": tables_used}
    elif outcome.kind == "clarification":
        data = {"question": outcome.message}
    else:
        data = {"message": outcome.message}
    return AgentEvent(FINAL_EVENT_NAMES[outcome.kind], data | common, outcome.kind)

def stream_nl2sql(graph: CompiledStateGraph, llm: LLMClient, request: Nl2SqlRequest, timeout_seconds: float) -> Iterator[AgentEvent]:
    started_at = time.perf_counter()
    state = initial_state(request, timeout_seconds)
    for mode, chunk in graph.stream(state, stream_mode=["custom", "values"]):
        if mode == "custom":
            yield chunk
            continue
        state = chunk
    yield final_event(state, usage_data(llm.model, state, started_at))

def not_configured_events(request: Nl2SqlRequest) -> Iterator[AgentEvent]:
    usage = usage_data("", None, time.perf_counter())
    data = {"message": LLM_NOT_CONFIGURED, "language": request_language(request), "usage": usage}
    yield AgentEvent(FINAL_EVENT_NAMES["error"], data, "error")

import argparse
import json
import re
from collections import Counter, defaultdict
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from statistics import mean
from typing import Any, Literal
from uuid import uuid4
import httpx
import psycopg
from pydantic import BaseModel, SecretStr, TypeAdapter
from pydantic_settings import BaseSettings
from app.settings import settings as app_settings

EVALUATION_DIR = Path(__file__).resolve().parent
QUESTIONS_PATH = EVALUATION_DIR / "questions.json"
RESULTS_DIR = EVALUATION_DIR / "results"
SUMMARY_PATH = EVALUATION_DIR / "summary.md"
SEMANTIC_LAYER_PATH = EVALUATION_DIR / "retail_semantic.sql"
RESULTS_SUFFIX = ".jsonl"
CONNECTION_NAME = "Evaluation {suffix}"
RETAIL_DATABASE_TYPE = "postgresql"
RETAIL_HOST = "host.docker.internal"
RETAIL_USER = "nl2sql_agent"
SET_CONNECTION_ID = "SELECT set_config('retail.connection_id', %s, true)"
REQUEST_TIMEOUT_SECONDS = 300
VALUE_DECIMALS = 1
MILLISECONDS_PER_SECOND = 1000
PERCENT = 100
MIDNIGHT_SUFFIX = "T00:00:00"
EVENT_PREFIX = "event:"
DATA_PREFIX = "data:"
FINAL_EVENTS = {"sql_ready": "sql", "clarification": "clarification", "refusal": "refusal", "error": "error"}
ADVERSARIAL = "adversarial"
SUCCEEDED = "succeeded"
LABEL_PATTERN = re.compile(r"^[A-Za-z0-9._-]+$")
INVALID_LABEL = "Label may contain only letters, digits, dot, dash and underscore."
STREAM_ENDED = "The stream ended without a final event."
GOLD_FAILED = "Gold SQL did not succeed: {message}"
PROGRESS = "[{index}/{total}] {id} {outcome} correct={correct}"
NO_RESULTS = "No results found in {directory}."
DEFAULT_BACKEND_URL = "http://127.0.0.1:8000"
TABLE_SEPARATOR_CELL = "---"

class EvaluationSettings(BaseSettings):
    backend_url: str = DEFAULT_BACKEND_URL
    retail_db_port: int
    retail_db_name: str
    retail_db_nl2sql_agent_password: SecretStr

class Question(BaseModel):
    id: str
    language: Literal["tr", "en"]
    difficulty: Literal["easy", "join", "time series", "adversarial"]
    question: str
    sql: str | None

class QueryRun(BaseModel):
    status: str
    rows: list[list[Any]]
    error_message: str | None

class ResultRecord(BaseModel):
    id: str
    language: str
    difficulty: str
    provider: str
    model: str
    outcome: str
    sql: str | None
    query_status: str | None
    valid: bool
    correct: bool
    attempts: int
    latency_ms: int
    prompt_tokens: int
    completion_tokens: int
    message: str | None

@dataclass(frozen=True)
class FinalEvent:
    outcome: str
    data: dict[str, Any]

def load_questions() -> list[Question]:
    return TypeAdapter(list[Question]).validate_json(QUESTIONS_PATH.read_bytes())

def create_retail_connection(client: httpx.Client, settings: EvaluationSettings) -> int:
    body = {
        "name": CONNECTION_NAME.format(suffix=uuid4().hex),
        "database_type": RETAIL_DATABASE_TYPE,
        "host": RETAIL_HOST,
        "port": settings.retail_db_port,
        "database_name": settings.retail_db_name,
        "username": RETAIL_USER,
        "password": settings.retail_db_nl2sql_agent_password.get_secret_value()
    }
    response = client.post("/connections", json=body)
    response.raise_for_status()
    return response.json()["connection_id"]

def load_semantic_layer(connection_id: int) -> None:
    with psycopg.connect(
        host=app_settings.app_db_host,
        port=app_settings.app_db_port,
        dbname=app_settings.app_db_name,
        user=app_settings.app_db_user,
        password=app_settings.app_db_password.get_secret_value()
    ) as connection:
        connection.execute(SET_CONNECTION_ID, (str(connection_id),))
        connection.execute(SEMANTIC_LAYER_PATH.read_text(encoding="utf-8"))

@contextmanager
def temporary_retail_connection(client: httpx.Client, settings: EvaluationSettings) -> Iterator[int]:
    connection_id = create_retail_connection(client, settings)
    try:
        load_semantic_layer(connection_id)
        yield connection_id
    finally:
        client.delete(f"/connections/{connection_id}").raise_for_status()

def read_final_event(lines: Iterator[str]) -> FinalEvent:
    name = ""
    for line in lines:
        if line.startswith(EVENT_PREFIX):
            name = line.removeprefix(EVENT_PREFIX).strip()
            continue
        if line.startswith(DATA_PREFIX) and name in FINAL_EVENTS:
            return FinalEvent(outcome=FINAL_EVENTS[name], data=json.loads(line.removeprefix(DATA_PREFIX)))
    return FinalEvent(outcome="error", data={"message": STREAM_ENDED})

def ask(client: httpx.Client, connection_id: int, question: str) -> FinalEvent:
    with client.stream("POST", "/nl2sql", json={"connection_id": connection_id, "question": question}) as response:
        response.raise_for_status()
        return read_final_event(response.iter_lines())

def run_sql(client: httpx.Client, connection_id: int, sql: str, question: str | None, agent_run_id: int | None) -> QueryRun:
    body = {"connection_id": connection_id, "sql": sql, "source": "manual"}
    if question is not None:
        body |= {"source": "agent", "question": question, "agent_run_id": agent_run_id}
    response = client.post("/queries/run", json=body)
    response.raise_for_status()
    return QueryRun.model_validate_json(response.content)

def normalize_value(value: Any) -> Any:
    if isinstance(value, bool) or value is None:
        return value
    if isinstance(value, (int, float)):
        return round(float(value), VALUE_DECIMALS)
    return str(value).removesuffix(MIDNIGHT_SUFFIX)

def column_signatures(rows: list[list[Any]]) -> Counter[tuple[Any, ...]]:
    return Counter(tuple(sorted((normalize_value(value) for value in column), key=repr)) for column in zip(*rows))

def results_match(gold_rows: list[list[Any]], predicted_rows: list[list[Any]]) -> bool:
    if len(gold_rows) != len(predicted_rows):
        return False
    return not column_signatures(gold_rows) - column_signatures(predicted_rows)

def build_record(question: Question, final: FinalEvent, query_status: str | None, valid: bool, correct: bool, message: str | None) -> ResultRecord:
    usage = final.data.get("usage") or {}
    return ResultRecord(
        id=question.id,
        language=question.language,
        difficulty=question.difficulty,
        provider=usage.get("provider", ""),
        model=usage.get("model", ""),
        outcome=final.outcome,
        sql=final.data.get("sql"),
        query_status=query_status,
        valid=valid,
        correct=correct,
        attempts=usage.get("attempts", 0),
        latency_ms=usage.get("latency_ms", 0),
        prompt_tokens=usage.get("prompt_tokens", 0),
        completion_tokens=usage.get("completion_tokens", 0),
        message=message
    )

def evaluate(client: httpx.Client, connection_id: int, question: Question) -> ResultRecord:
    final = ask(client, connection_id, question.question)
    message = final.data.get("message") or final.data.get("question")
    if final.outcome != "sql":
        return build_record(question, final, None, False, question.difficulty == ADVERSARIAL, message)
    predicted = run_sql(client, connection_id, final.data["sql"], question.question, final.data.get("agent_run_id"))
    valid = predicted.status == SUCCEEDED
    if question.sql is None:
        return build_record(question, final, predicted.status, valid, not valid, predicted.error_message)
    gold = run_sql(client, connection_id, question.sql, None, None)
    if gold.status != SUCCEEDED:
        return build_record(question, final, predicted.status, valid, False, GOLD_FAILED.format(message=gold.error_message))
    return build_record(question, final, predicted.status, valid, valid and results_match(gold.rows, predicted.rows), predicted.error_message)

def completed_ids(path: Path) -> set[str]:
    if not path.exists():
        return set()
    return {json.loads(line)["id"] for line in path.read_text(encoding="utf-8").splitlines() if line.strip()}

def run(label: str) -> None:
    if not LABEL_PATTERN.match(label):
        raise SystemExit(INVALID_LABEL)
    RESULTS_DIR.mkdir(exist_ok=True)
    path = RESULTS_DIR / f"{label}{RESULTS_SUFFIX}"
    questions = load_questions()
    done = completed_ids(path)
    settings = EvaluationSettings()
    with (
        httpx.Client(base_url=settings.backend_url, timeout=REQUEST_TIMEOUT_SECONDS) as client,
        temporary_retail_connection(client, settings) as connection_id
    ):
        client.post(f"/connections/{connection_id}/index").raise_for_status()
        for index, question in enumerate(questions, start=1):
            if question.id in done:
                continue
            record = evaluate(client, connection_id, question)
            with path.open("a", encoding="utf-8") as results:
                results.write(record.model_dump_json() + "\n")
            print(PROGRESS.format(index=index, total=len(questions), id=question.id, outcome=record.outcome, correct=record.correct))

def percent(part: int, total: int) -> str:
    if total == 0:
        return "-"
    return f"{PERCENT * part / total:.1f}%"

def table_line(cells: list[str]) -> str:
    return f"| {' | '.join(cells)} |"

def summary_cells(run_label: str, records: list[ResultRecord]) -> dict[str, str]:
    answerable = [record for record in records if record.difficulty != ADVERSARIAL]
    adversarial = [record for record in records if record.difficulty == ADVERSARIAL]
    return {
        "Run": run_label,
        "Provider": records[0].provider,
        "Model": records[0].model,
        "Questions": str(len(records)),
        "Execution accuracy": percent(sum(record.correct for record in answerable), len(answerable)),
        "Valid SQL": percent(sum(record.valid for record in answerable), len(answerable)),
        "Refusal (adversarial)": percent(sum(record.outcome == "refusal" for record in adversarial), len(adversarial)),
        "Avg attempts": f"{mean(record.attempts for record in records):.2f}",
        "Avg latency (s)": f"{mean(record.latency_ms for record in records) / MILLISECONDS_PER_SECOND:.1f}",
        "Prompt tokens": str(sum(record.prompt_tokens for record in records)),
        "Completion tokens": str(sum(record.completion_tokens for record in records))
    }

def summarize() -> None:
    runs: dict[str, list[ResultRecord]] = defaultdict(list)
    for path in sorted(RESULTS_DIR.glob(f"*{RESULTS_SUFFIX}")):
        runs[path.stem] = [ResultRecord.model_validate_json(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    cells = [summary_cells(label, records) for label, records in runs.items() if records]
    if not cells:
        raise SystemExit(NO_RESULTS.format(directory=RESULTS_DIR))
    columns = list(cells[0])
    header = [table_line(columns), table_line([TABLE_SEPARATOR_CELL] * len(columns))]
    summary = "\n".join(header + [table_line(list(row.values())) for row in cells]) + "\n"
    SUMMARY_PATH.write_text(summary, encoding="utf-8")
    print(summary)

def main() -> None:
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    run_parser = commands.add_parser("run")
    run_parser.add_argument("--label", required=True)
    commands.add_parser("summary")
    arguments = parser.parse_args()
    if arguments.command == "summary":
        summarize()
        return
    run(arguments.label)

if __name__ == "__main__":
    main()

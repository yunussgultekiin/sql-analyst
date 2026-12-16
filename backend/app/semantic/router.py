from fastapi import APIRouter, HTTPException, status
from psycopg.errors import UniqueViolation
from ..agent.errors import EmbeddingUnavailableError
from ..agent.service import Agent
from ..connections.repository import ConnectionNotFoundError
from ..dependencies import Cipher, DatabaseConnection
from ..queries.repository import QueryHistoryRepository
from .embedding_repository import EmbeddingRepository
from .indexer import example_document, index_connection, index_example
from .repository import SemanticRepository
from .schemas import IndexResponse, SaveExampleRequest, SaveExampleResponse, SemanticOverview, SensitiveColumnResponse
from .sync import sync_connection

ONLY_SUCCEEDED_QUERIES = "Only succeeded queries can be saved as examples"
QUESTION_REQUIRED = "A question is required to save an example"
DUPLICATE_EXAMPLE = "An example with this question already exists"
EXAMPLE_QUESTION_LIMIT = 3

router = APIRouter()

@router.get("/connections/{connection_id}/semantic", response_model=SemanticOverview)
def semantic_overview(connection_id: int, connection: DatabaseConnection) -> SemanticOverview:
    repository = SemanticRepository(connection)
    if repository.get_sync_state(connection_id) is None:
        raise ConnectionNotFoundError
    sensitive_columns = [
        SensitiveColumnResponse(schema_name=column.schema_name, table_name=column.table_name, column_name=column.column_name)
        for column in repository.list_sensitive_columns(connection_id)
    ]
    return SemanticOverview(
        sensitive_columns=sensitive_columns,
        example_questions=repository.list_example_questions(connection_id, EXAMPLE_QUESTION_LIMIT)
    )

@router.post("/connections/{connection_id}/index", response_model=IndexResponse)
def index(connection_id: int, connection: DatabaseConnection, cipher: Cipher, agent: Agent) -> IndexResponse:
    synced = sync_connection(connection, cipher, connection_id)
    try:
        return index_connection(EmbeddingRepository(connection), agent.embedder, connection_id, synced)
    except EmbeddingUnavailableError as error:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, error.message) from error

@router.post("/history/{query_history_id}/save-example", response_model=SaveExampleResponse, status_code=status.HTTP_201_CREATED)
def save_example(query_history_id: int, request: SaveExampleRequest, connection: DatabaseConnection, agent: Agent) -> SaveExampleResponse:
    item = QueryHistoryRepository(connection).find(query_history_id)
    if item.status != "succeeded":
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, ONLY_SUCCEEDED_QUERIES)
    question = request.question or item.question
    if question is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, QUESTION_REQUIRED)
    repository = EmbeddingRepository(connection)
    try:
        example_query_id = repository.insert_example_query(item.connection_id, question, item.sql_text)
    except UniqueViolation as error:
        raise HTTPException(status.HTTP_409_CONFLICT, DUPLICATE_EXAMPLE) from error
    indexed = index_example(repository, agent.embedder, example_document(example_query_id, question))
    return SaveExampleResponse(example_query_id=example_query_id, indexed=indexed)

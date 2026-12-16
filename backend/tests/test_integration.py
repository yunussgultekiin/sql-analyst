from typing import Any
import pytest
from fastapi.testclient import TestClient
from app.agent.embedding import EMBEDDING_DIMENSIONS, EMBEDDING_PROVIDER, Embedder
from app.agent.errors import EmbeddingUnavailableError
from app.agent.semantic import EXAMPLE_QUERY_LIMIT, GLOSSARY_TERM_LIMIT, TABLE_CARD_LIMIT, SemanticContext, SemanticStore
from app.main import app
from app.settings import settings

RETAIL_TABLE_COUNT = 13
MISSING_CONNECTION_ID = 0

@pytest.fixture(scope="session")
def store(client: TestClient) -> SemanticStore:
    return app.state.agent.store

def search(store: SemanticStore, embedder: Embedder, connection_id: int, question: str, model: str | None = None) -> SemanticContext:
    return store.search(connection_id, EMBEDDING_PROVIDER, model or embedder.model, embedder.embed_query(question))

def test_indexing_uses_the_agent_embedding_model(indexed_retail: dict[str, Any]) -> None:
    assert (indexed_retail["provider"], indexed_retail["model"]) == (EMBEDDING_PROVIDER, settings.embedding_model)
    assert indexed_retail["table_cards"] >= RETAIL_TABLE_COUNT

def test_search_respects_limits(store: SemanticStore, embedder: Embedder, retail_connection_id: int, indexed_retail: dict[str, Any]) -> None:
    context = search(store, embedder, retail_connection_id, "Aylara göre net ciro nedir?")
    assert 0 < len(context.table_cards) <= TABLE_CARD_LIMIT
    assert 0 < len(context.glossary_terms) <= GLOSSARY_TERM_LIMIT
    assert 0 < len(context.example_queries) <= EXAMPLE_QUERY_LIMIT

@pytest.mark.parametrize(
    ("question", "table"),
    [
        ("İade nedenlerine göre iade sayısı", "product_return"),
        ("Which payment methods are used most?", "payment_method"),
        ("Kampanyaların indirim oranları", "campaign")
    ]
)
def test_search_finds_the_relevant_table_card(
    store: SemanticStore,
    embedder: Embedder,
    retail_connection_id: int,
    indexed_retail: dict[str, Any],
    question: str,
    table: str
) -> None:
    context = search(store, embedder, retail_connection_id, question)
    assert table in [card.table_name for card in context.table_cards]

def test_search_finds_glossary_terms_in_both_languages(
    store: SemanticStore,
    embedder: Embedder,
    retail_connection_id: int,
    indexed_retail: dict[str, Any]
) -> None:
    for question in ["net ciro ne kadar?", "What is the net revenue?"]:
        context = search(store, embedder, retail_connection_id, question)
        assert any("net revenue" in term.term for term in context.glossary_terms)

def test_search_ignores_vectors_of_other_models(
    store: SemanticStore,
    embedder: Embedder,
    retail_connection_id: int,
    indexed_retail: dict[str, Any]
) -> None:
    context = search(store, embedder, retail_connection_id, "net ciro", model="unknown-model")
    assert (context.table_cards, context.glossary_terms, context.example_queries) == ([], [], [])

def test_search_is_empty_for_unknown_connection(store: SemanticStore, embedder: Embedder) -> None:
    context = search(store, embedder, MISSING_CONNECTION_ID, "net ciro")
    assert (context.table_cards, context.glossary_terms, context.example_queries) == ([], [], [])

def test_query_and_passage_embeddings_differ(embedder: Embedder) -> None:
    query = embedder.embed_query("net ciro")
    passage = embedder.embed_passages(["net ciro"])[0]
    assert len(query) == len(passage) == EMBEDDING_DIMENSIONS
    assert query != passage

def test_unknown_embedding_model_fails_only_when_used() -> None:
    embedder = Embedder("unknown/model")
    with pytest.raises(EmbeddingUnavailableError):
        embedder.embed_query("net ciro")

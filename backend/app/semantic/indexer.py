from collections import Counter
from dataclasses import dataclass
from ..agent.embedding import Embedder
from ..agent.errors import AgentError
from .embedding_repository import DocumentKind, EmbeddedDocument, EmbeddingRepository
from .schemas import IndexResponse
from .sync import SemanticSyncResult

EMBED_BATCH_SIZE = 64
TABLE_CARD_TEXT = "{schema}.{table}: {summary} Grain: {grain}"
GLOSSARY_TERM_TEXT = "{term}: {definition}"
EXAMPLE_QUERY_TEXT = "{question}"

@dataclass(frozen=True)
class Document:
    kind: DocumentKind
    source_id: int
    text: str

@dataclass(frozen=True)
class EmbeddedDocuments:
    provider: str
    model: str
    documents: list[EmbeddedDocument]

def example_document(example_query_id: int, question: str) -> Document:
    return Document(kind="example_query", source_id=example_query_id, text=EXAMPLE_QUERY_TEXT.format(question=question))

def connection_documents(repository: EmbeddingRepository, connection_id: int) -> list[Document]:
    table_cards = [
        Document(
            kind="table_card",
            source_id=card.table_card_id,
            text=TABLE_CARD_TEXT.format(schema=card.schema_name, table=card.table_name, summary=card.summary, grain=card.grain)
        )
        for card in repository.list_table_cards(connection_id)
    ]
    glossary_terms = [
        Document(kind="glossary_term", source_id=term.glossary_term_id, text=GLOSSARY_TERM_TEXT.format(term=term.term, definition=term.definition))
        for term in repository.list_glossary_terms(connection_id)
    ]
    examples = [example_document(example.example_query_id, example.question) for example in repository.list_example_queries(connection_id)]
    return table_cards + glossary_terms + examples

def embed_documents(embedder: Embedder, documents: list[Document]) -> EmbeddedDocuments:
    batches = [documents[start:start + EMBED_BATCH_SIZE] for start in range(0, len(documents), EMBED_BATCH_SIZE)]
    vectors = [vector for batch in batches for vector in embedder.embed_passages([document.text for document in batch])]
    embedded = [EmbeddedDocument(kind=document.kind, source_id=document.source_id, vector=vector) for document, vector in zip(documents, vectors)]
    return EmbeddedDocuments(provider=embedder.provider, model=embedder.model, documents=embedded)

def index_response(provider: str | None, model: str | None, counts: Counter[DocumentKind], synced: SemanticSyncResult) -> IndexResponse:
    return IndexResponse(
        provider=provider,
        model=model,
        table_cards=counts["table_card"],
        generated_table_cards=synced.generated_table_cards,
        glossary_terms=counts["glossary_term"],
        example_queries=counts["example_query"],
        detected_sensitive_columns=synced.detected_sensitive_columns
    )

def index_connection(repository: EmbeddingRepository, embedder: Embedder, connection_id: int, synced: SemanticSyncResult) -> IndexResponse:
    documents = connection_documents(repository, connection_id)
    counts = Counter(document.kind for document in documents)
    if not documents:
        return index_response(None, None, counts, synced)
    embedded = embed_documents(embedder, documents)
    repository.add_embeddings(embedded.provider, embedded.model, embedded.documents)
    return index_response(embedded.provider, embedded.model, counts, synced)

def index_example(repository: EmbeddingRepository, embedder: Embedder, document: Document) -> bool:
    try:
        embedded = embed_documents(embedder, [document])
    except AgentError:
        return False
    repository.add_embeddings(embedded.provider, embedded.model, embedded.documents)
    return True

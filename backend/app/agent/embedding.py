from threading import Lock
from fastembed import TextEmbedding
from .errors import EmbeddingUnavailableError

EMBEDDING_PROVIDER = "fastembed"
EMBEDDING_DIMENSIONS = 1024
EMBEDDING_BATCH_SIZE = 8
QUERY_PREFIX = "query: "
PASSAGE_PREFIX = "passage: "
WRONG_DIMENSIONS = "Embedding model {model} produces {actual}-dimensional vectors; expected {expected}."
MODEL_UNAVAILABLE = "Embedding model {model} could not be loaded: {error}"

class Embedder:
    provider = EMBEDDING_PROVIDER

    def __init__(self, model: str) -> None:
        self.model = model
        self._text_embedding: TextEmbedding | None = None
        self._lock = Lock()

    def embed_passages(self, texts: list[str]) -> list[list[float]]:
        passages = [PASSAGE_PREFIX + text for text in texts]
        return [vector.tolist() for vector in self._loaded().embed(passages, batch_size=EMBEDDING_BATCH_SIZE)]

    def embed_query(self, text: str) -> list[float]:
        return next(iter(self._loaded().embed([QUERY_PREFIX + text]))).tolist()

    def _loaded(self) -> TextEmbedding:
        with self._lock:
            if self._text_embedding is None:
                self._text_embedding = self._load()
            return self._text_embedding

    def _load(self) -> TextEmbedding:
        try:
            text_embedding = TextEmbedding(model_name=self.model)
        except Exception as error:
            raise EmbeddingUnavailableError(MODEL_UNAVAILABLE.format(model=self.model, error=error)) from error
        if text_embedding.embedding_size != EMBEDDING_DIMENSIONS:
            actual = text_embedding.embedding_size
            raise EmbeddingUnavailableError(WRONG_DIMENSIONS.format(model=self.model, actual=actual, expected=EMBEDDING_DIMENSIONS))
        return text_embedding

from pydantic import BaseModel, Field

class IndexResponse(BaseModel):
    provider: str | None
    model: str | None
    table_cards: int
    generated_table_cards: int
    glossary_terms: int
    example_queries: int
    detected_sensitive_columns: int

class SaveExampleRequest(BaseModel):
    question: str | None = Field(default=None, min_length=1)

class SaveExampleResponse(BaseModel):
    example_query_id: int
    indexed: bool

class SensitiveColumnResponse(BaseModel):
    schema_name: str
    table_name: str
    column_name: str

class SemanticOverview(BaseModel):
    sensitive_columns: list[SensitiveColumnResponse]
    example_questions: list[str]

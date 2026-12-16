from pydantic import BaseModel, Field

MAX_PREVIOUS_TURNS = 3

class AgentUsage(BaseModel):
    provider: str
    model: str
    prompt_tokens: int = Field(ge=0)
    completion_tokens: int = Field(ge=0)
    attempts: int = Field(ge=0)
    latency_ms: int = Field(ge=0)

class PreviousTurn(BaseModel):
    question: str
    sql: str | None

class Nl2SqlRequest(BaseModel):
    connection_id: int
    question: str = Field(min_length=1)
    previous_turns: list[PreviousTurn] = Field(default=[], max_length=MAX_PREVIOUS_TURNS)

class AgentStatusResponse(BaseModel):
    available: bool
    model: str | None

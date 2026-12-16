from dataclasses import dataclass
from typing import Protocol
from openai import OpenAI, OpenAIError
from ..settings import Settings
from .errors import LLMError

LLM_PROVIDER = "openai"
STATUS_TIMEOUT_SECONDS = 1.5
JSON_RESPONSE_FORMAT = {"type": "json_object"}
LLM_REQUEST_FAILED = "Language model request failed: {error}"

@dataclass(frozen=True)
class LLMReply:
    content: str
    prompt_tokens: int
    completion_tokens: int

class LLMClient(Protocol):
    @property
    def model(self) -> str: ...
    def is_available(self) -> bool: ...
    def complete(self, system_prompt: str, user_prompt: str) -> LLMReply: ...

@dataclass(frozen=True)
class OpenAIClient:
    model: str
    client: OpenAI

    def is_available(self) -> bool:
        try:
            models = self.client.with_options(timeout=STATUS_TIMEOUT_SECONDS).models.list()
        except OpenAIError:
            return False
        return any(model.id == self.model for model in models)

    def complete(self, system_prompt: str, user_prompt: str) -> LLMReply:
        messages = [{"role": "system", "content": system_prompt}, {"role": "user", "content": user_prompt}]
        try:
            response = self.client.chat.completions.create(model=self.model, messages=messages, response_format=JSON_RESPONSE_FORMAT)
        except OpenAIError as error:
            raise LLMError(LLM_REQUEST_FAILED.format(error=error)) from error
        content = response.choices[0].message.content if response.choices else None
        if response.usage is None:
            return LLMReply(content=content or "", prompt_tokens=0, completion_tokens=0)
        return LLMReply(content=content or "", prompt_tokens=response.usage.prompt_tokens, completion_tokens=response.usage.completion_tokens)

def create_llm_client(settings: Settings) -> OpenAIClient | None:
    api_key = settings.openai_api_key.get_secret_value()
    if not api_key or not settings.openai_model:
        return None
    client = OpenAI(base_url=settings.openai_base_url, api_key=api_key, timeout=settings.llm_timeout_seconds, max_retries=0)
    return OpenAIClient(model=settings.openai_model, client=client)

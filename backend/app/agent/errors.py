class AgentError(Exception):
    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message

class LLMError(AgentError):
    pass

class EmbeddingUnavailableError(AgentError):
    pass

class InvalidGenerationError(AgentError):
    pass

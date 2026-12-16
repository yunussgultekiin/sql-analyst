from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_MAX_ROWS = 10000
DEFAULT_TARGET_CONNECT_TIMEOUT_SECONDS = 5
DEFAULT_QUERY_TIMEOUT_SECONDS = 30
DEFAULT_OPENAI_BASE_URL = "https://api.openai.com/v1"
DEFAULT_EMBEDDING_MODEL = "intfloat/multilingual-e5-large"
DEFAULT_NL2SQL_TIMEOUT_SECONDS = 300
NL2SQL_RESERVE_SECONDS = 30
MAX_ATTEMPTS = 3

class Settings(BaseSettings):
    model_config = SettingsConfigDict(frozen=True, env_ignore_empty=True)

    app_db_host: str
    app_db_port: int
    app_db_name: str
    app_db_user: str
    app_db_password: SecretStr
    app_db_agent_user: str
    app_db_agent_password: SecretStr
    app_encryption_key: SecretStr
    max_rows: int = DEFAULT_MAX_ROWS
    target_connect_timeout_seconds: int = DEFAULT_TARGET_CONNECT_TIMEOUT_SECONDS
    query_timeout_seconds: int = DEFAULT_QUERY_TIMEOUT_SECONDS
    openai_base_url: str = DEFAULT_OPENAI_BASE_URL
    openai_api_key: SecretStr = SecretStr("")
    openai_model: str = ""
    embedding_model: str = DEFAULT_EMBEDDING_MODEL
    nl2sql_timeout_seconds: int = DEFAULT_NL2SQL_TIMEOUT_SECONDS

    @property
    def llm_timeout_seconds(self) -> float:
        return (self.nl2sql_timeout_seconds - NL2SQL_RESERVE_SECONDS) / MAX_ATTEMPTS

settings = Settings()

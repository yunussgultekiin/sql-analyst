import json
from http.server import BaseHTTPRequestHandler, HTTPServer, ThreadingHTTPServer
from collections.abc import Iterator
from threading import Thread
from time import sleep
from typing import Any
import pytest
from app.agent.errors import LLMError
from app.agent.llm import create_llm_client
from app.settings import MAX_ATTEMPTS, NL2SQL_RESERVE_SECONDS, Settings

OPENAI_URL = "http://openai.test/v1/"
CLOSED_PORT_URL = "http://127.0.0.1:1/v1"
API_KEY = "test-key"
MODEL = "test-model"
SLOW_REPLY_SECONDS = 2
DEFAULT_LLM_TIMEOUT_SECONDS = 90
SHORT_NL2SQL_TIMEOUT_SECONDS = NL2SQL_RESERVE_SECONDS + MAX_ATTEMPTS

class SlowHandler(BaseHTTPRequestHandler):
    def do_POST(self) -> None:
        self.server.requests.append(self.path)
        sleep(SLOW_REPLY_SECONDS)

    def log_message(self, *arguments: Any) -> None:
        pass

class ModelsHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        authorized = self.headers["Authorization"] == f"Bearer {API_KEY}"
        self.send_response(200 if authorized and self.path == "/v1/models" else 401)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps({"object": "list", "data": [{"id": MODEL, "object": "model"}]}).encode())

    def log_message(self, *arguments: Any) -> None:
        pass

@pytest.fixture
def llm_server_url() -> Iterator[str]:
    server = HTTPServer(("127.0.0.1", 0), ModelsHandler)
    Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/v1"
    server.shutdown()
    server.server_close()

def llm_settings(**overrides: Any) -> Settings:
    return Settings(**{"openai_base_url": OPENAI_URL, "openai_api_key": API_KEY, "openai_model": MODEL} | overrides)

def test_client_uses_the_configured_model_and_address() -> None:
    llm = create_llm_client(llm_settings())
    assert (llm.model, str(llm.client.base_url)) == (MODEL, OPENAI_URL)

def test_default_timeout_leaves_room_for_three_attempts_without_retries(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("NL2SQL_TIMEOUT_SECONDS", raising=False)
    settings = llm_settings()
    client = create_llm_client(settings).client
    assert (client.timeout, client.max_retries) == (DEFAULT_LLM_TIMEOUT_SECONDS, 0)
    assert client.timeout * MAX_ATTEMPTS < settings.nl2sql_timeout_seconds

def test_timed_out_request_is_sent_once() -> None:
    with ThreadingHTTPServer(("127.0.0.1", 0), SlowHandler) as server:
        server.requests = []
        Thread(target=server.serve_forever, daemon=True).start()
        base_url = f"http://127.0.0.1:{server.server_port}/v1"
        llm = create_llm_client(llm_settings(openai_base_url=base_url, nl2sql_timeout_seconds=SHORT_NL2SQL_TIMEOUT_SECONDS))
        with pytest.raises(LLMError, match="timed out"):
            llm.complete("system", "question")
        server.shutdown()
    assert server.requests == ["/v1/chat/completions"]

@pytest.mark.parametrize("missing", ["openai_api_key", "openai_model"])
def test_incomplete_openai_settings_create_no_client(missing: str) -> None:
    assert create_llm_client(llm_settings(**{missing: ""})) is None

@pytest.mark.parametrize(("overrides", "available"), [
    ({}, True),
    ({"openai_api_key": "wrong-key"}, False),
    ({"openai_model": "missing-model"}, False)
])
def test_availability_needs_a_valid_key_and_a_listed_model(llm_server_url: str, overrides: dict[str, str], available: bool) -> None:
    llm = create_llm_client(llm_settings(openai_base_url=llm_server_url, **overrides))
    assert llm.is_available() is available

def test_unreachable_server_is_not_available() -> None:
    llm = create_llm_client(llm_settings(openai_base_url=CLOSED_PORT_URL))
    assert not llm.is_available()

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from functools import partial
from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from .adapters.protocol import TargetDatabaseError
from .agent.router import router as agent_router
from .agent.service import create_agent_service
from .catalog.router import router as catalog_router
from .connections.repository import ConnectionNotFoundError
from .connections.router import router as connections_router
from .dependencies import PasswordCipher, open_pool
from .queries.repository import HistoryNotFoundError
from .queries.router import router as queries_router
from .semantic.router import router as semantic_router
from .settings import settings

SERVICE_NAME = "backend"
ERROR_STATUSES: dict[type[Exception], int] = {
    ConnectionNotFoundError: status.HTTP_404_NOT_FOUND,
    HistoryNotFoundError: status.HTTP_404_NOT_FOUND
}

class HealthResponse(BaseModel):
    status: str
    service: str

@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    cipher = PasswordCipher(settings.app_encryption_key.get_secret_value())
    application.state.cipher = cipher
    with open_pool(settings) as pool:
        application.state.pool = pool
        application.state.agent = create_agent_service(settings, pool, cipher)
        yield

def error_response(status_code: int, request: Request, error: Exception) -> JSONResponse:
    return JSONResponse({"detail": str(error)}, status_code=status_code)

def target_error_response(request: Request, error: TargetDatabaseError) -> JSONResponse:
    return JSONResponse({"detail": error.message, "error_code": error.code}, status_code=status.HTTP_502_BAD_GATEWAY)

app = FastAPI(title="SQL Analyst backend", lifespan=lifespan)
app.include_router(connections_router)
app.include_router(catalog_router)
app.include_router(queries_router)
app.include_router(agent_router)
app.include_router(semantic_router)
for error_type, status_code in ERROR_STATUSES.items():
    app.add_exception_handler(error_type, partial(error_response, status_code))
app.add_exception_handler(TargetDatabaseError, target_error_response)

@app.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse(status="ok", service=SERVICE_NAME)

from typing import Annotated
from fastapi import APIRouter, Depends
from ..adapters.protocol import DatabaseAdapter
from ..adapters.registry import open_adapter
from ..dependencies import Cipher, DatabaseConnection
from .er_diagram import build_er_diagram
from .schemas import Catalog, ErDiagram

router = APIRouter()

def resolve_adapter(connection_id: int, connection: DatabaseConnection, cipher: Cipher) -> DatabaseAdapter:
    return open_adapter(connection, cipher, connection_id).adapter

TargetAdapter = Annotated[DatabaseAdapter, Depends(resolve_adapter)]

@router.get("/connections/{connection_id}/schema", response_model=Catalog)
def get_schema(adapter: TargetAdapter) -> Catalog:
    return adapter.read_catalog()

@router.get("/connections/{connection_id}/er", response_model=ErDiagram)
def get_er_diagram(adapter: TargetAdapter) -> ErDiagram:
    return build_er_diagram(adapter.read_catalog())

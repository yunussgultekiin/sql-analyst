from dataclasses import dataclass, replace
from typing import Annotated
from fastapi import Depends, Request
from langgraph.graph.state import CompiledStateGraph
from psycopg_pool import ConnectionPool
from ..dependencies import PasswordCipher
from ..settings import Settings
from .embedding import Embedder
from .flow import AgentNodes, build_graph
from .llm import LLMClient, create_llm_client
from .semantic import SemanticStore

@dataclass(frozen=True)
class AgentService:
    embedder: Embedder
    store: SemanticStore
    pool: ConnectionPool
    cipher: PasswordCipher
    configured_model: str | None
    timeout_seconds: float
    llm: LLMClient | None = None
    graph: CompiledStateGraph | None = None

def with_llm(agent: AgentService, llm: LLMClient | None) -> AgentService:
    if llm is None:
        return replace(agent, llm=None, graph=None)
    nodes = AgentNodes(llm, agent.store, agent.embedder, agent.pool, agent.cipher)
    return replace(agent, llm=llm, graph=build_graph(nodes))

def create_agent_service(settings: Settings, pool: ConnectionPool, cipher: PasswordCipher) -> AgentService:
    agent = AgentService(
        embedder=Embedder(settings.embedding_model),
        store=SemanticStore(settings),
        pool=pool,
        cipher=cipher,
        configured_model=settings.openai_model or None,
        timeout_seconds=settings.nl2sql_timeout_seconds
    )
    return with_llm(agent, create_llm_client(settings))

def get_agent(request: Request) -> AgentService:
    return request.app.state.agent

Agent = Annotated[AgentService, Depends(get_agent)]

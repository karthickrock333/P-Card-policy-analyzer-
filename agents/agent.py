"""
agent.py (base agent utility)
==============================
Shared base utilities and the Agent registry for the HD SKYE agentic system.
Provides a central registry of all agents for discovery by the orchestrator.
"""
from google.adk.agents import Agent

# Import all agents
from agentic_code.agents.access_control_agent import access_control_agent
from agentic_code.agents.query_understanding_agent import query_understanding_agent
from agentic_code.agents.guardrails_agent import guardrails_agent
from agentic_code.agents.embedding_agent import embedding_agent
from agentic_code.agents.retrieval_agent import retrieval_agent
from agentic_code.agents.reranking_agent import reranking_agent
from agentic_code.agents.generation_agent import generation_agent
from agentic_code.agents.translation_agent import translation_agent
from agentic_code.agents.post_validation_agent import post_validation_agent
from agentic_code.agents.feedback_agent import feedback_agent
from agentic_code.agents.caching_agent import caching_agent
from agentic_code.agents.observability_agent import observability_agent
from agentic_code.agents.parsing_chunking_agent import parsing_chunking_agent
from agentic_code.agents.indexing_agent import indexing_agent
from agentic_code.agents.ingestion_agent import ingestion_agent

# Agent registry
AGENT_REGISTRY = {
    "access_control": access_control_agent,
    "query_understanding": query_understanding_agent,
    "guardrails": guardrails_agent,
    "embedding": embedding_agent,
    "retrieval": retrieval_agent,
    "reranking": reranking_agent,
    "generation": generation_agent,
    "translation": translation_agent,
    "post_validation": post_validation_agent,
    "feedback": feedback_agent,
    "caching": caching_agent,
    "observability": observability_agent,
    "parsing_chunking": parsing_chunking_agent,
    "indexing": indexing_agent,
    "ingestion": ingestion_agent,
}


def get_agent(name: str) -> Agent:
    """Get an agent from the registry by name."""
    return AGENT_REGISTRY.get(name)


def list_agents() -> list:
    """List all registered agent names."""
    return list(AGENT_REGISTRY.keys())

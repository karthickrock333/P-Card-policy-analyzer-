"""
ObservabilityAgent
──────────────────
Wraps Google ADK's BaseAgent to record structured trace events.
Each agent in the pipeline calls `emit()` so latency, tokens, and errors
are captured in Cloud Logging / stdout in a consistent JSON envelope.
"""
import time
import json
import logging
from dataclasses import dataclass, field, asdict
from typing import Any

from google.adk.agents import BaseAgent
from google.adk.agents.invocation_context import InvocationContext
from google.adk.events import Event

logger = logging.getLogger("ObservabilityAgent")


@dataclass
class TraceEvent:
    session_id: str
    agent: str
    step: str
    duration_ms: float
    status: str                    # "ok" | "error" | "cache_hit"
    metadata: dict = field(default_factory=dict)


class ObservabilityAgent(BaseAgent):
    """
    Lightweight tracing agent.
    Usage (from any other agent):
        observability_agent.emit(session_id, agent_name, step, duration_ms, status, metadata)
    """

    name: str = "ObservabilityAgent"
    description: str = "Records structured trace events for all pipeline steps."

    # Internal trace store (in-memory; flush to Cloud Logging in production)
    _traces: list[TraceEvent] = []

    def emit(
        self,
        session_id: str,
        agent: str,
        step: str,
        duration_ms: float,
        status: str = "ok",
        metadata: dict | None = None,
    ) -> None:
        event = TraceEvent(
            session_id=session_id,
            agent=agent,
            step=step,
            duration_ms=round(duration_ms, 2),
            status=status,
            metadata=metadata or {},
        )
        self._traces.append(event)
        logger.info(f"[TRACE] {json.dumps(asdict(event))}")

    def get_traces(self, session_id: str | None = None) -> list[dict]:
        if session_id:
            return [asdict(t) for t in self._traces if t.session_id == session_id]
        return [asdict(t) for t in self._traces]

    async def _run_async_impl(self, ctx: InvocationContext):
        # This agent is used programmatically, not invoked directly via ADK
        yield Event(author=self.name, content={"status": "observability_ready"})


# Module-level singleton shared by all agents
observability = ObservabilityAgent()

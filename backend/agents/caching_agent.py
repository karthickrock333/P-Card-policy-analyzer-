"""
CachingAgent
────────────
Google ADK agent that wraps all Redis operations.
Other agents call `caching_agent.get/set/push/history/delete_history()`
so caching is a first-class agent concern, not scattered helper calls.
"""
import time
import logging
from typing import Any

from google.adk.agents import BaseAgent
from google.adk.agents.invocation_context import InvocationContext
from google.adk.events import Event

from backend.common.cache import cache
from backend.agents.observability_agent import observability

logger = logging.getLogger("CachingAgent")


class CachingAgent(BaseAgent):
    """Provides get / set / delete / conversation-history helpers via Redis."""

    name: str = "CachingAgent"
    description: str = "Manages Redis cache for vector results and chat history."

    # ── Vector / generic K-V ────────────────────────────────────────────────
    def get(self, key: str, session_id: str = "") -> Any:
        t0 = time.time()
        result = cache.get(key)
        status = "cache_hit" if result is not None else "cache_miss"
        observability.emit(session_id, self.name, "get", (time.time()-t0)*1000, status, {"key": key})
        return result

    def set(self, key: str, value: Any, ttl: int = 3600, session_id: str = "") -> None:
        t0 = time.time()
        cache.set(key, value, ttl=ttl)
        observability.emit(session_id, self.name, "set", (time.time()-t0)*1000, "ok", {"key": key, "ttl": ttl})

    def delete(self, key: str, session_id: str = "") -> None:
        cache.delete(key)

    # ── Conversation history ─────────────────────────────────────────────────
    def push_history(self, session_id: str, user_text: str, assistant_text: str) -> None:
        key = f"history:{session_id}"
        cache.lpush(key, {"user": user_text, "assistant": assistant_text})

    def get_history(self, session_id: str) -> list[dict]:
        key = f"history:{session_id}"
        return cache.lrange(key)

    def clear_history(self, session_id: str) -> None:
        cache.delete(f"history:{session_id}")

    def format_history_text(self, session_id: str) -> str:
        turns = self.get_history(session_id)
        return "".join(f"User: {t['user']}\nAssistant: {t['assistant']}\n" for t in turns)

    # ── ADK interface ────────────────────────────────────────────────────────
    async def _run_async_impl(self, ctx: InvocationContext):
        yield Event(author=self.name, content={"status": "caching_ready"})


# Module-level singleton
caching_agent = CachingAgent()

"""
FeedbackAgent
─────────────
Google ADK agent that persists user feedback (thumbs up/down + comment)
to Firestore for offline analysis and future model improvement.
"""
import time
import logging
from datetime import datetime, timezone

from google.cloud import firestore
from google.adk.agents import BaseAgent
from google.adk.agents.invocation_context import InvocationContext
from google.adk.events import Event

from backend.common.config import PROJECT_ID, FIRESTORE_DATABASE
from backend.agents.observability_agent import observability

logger = logging.getLogger("FeedbackAgent")
FEEDBACK_COLLECTION = "user_feedback"


class FeedbackAgent(BaseAgent):
    """Saves user feedback to Firestore and emits observability events."""

    name: str = "FeedbackAgent"
    description: str = "Persists user feedback to Firestore for analysis and learning."

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._db = firestore.Client(project=PROJECT_ID, database=FIRESTORE_DATABASE)

    def submit(
        self,
        session_id: str,
        helpful: bool,
        comment: str = "",
    ) -> dict:
        t0 = time.time()
        try:
            self._db.collection(FEEDBACK_COLLECTION).add({
                "session_id": session_id,
                "helpful":    helpful,
                "comment":    comment,
                "timestamp":  datetime.now(tz=timezone.utc),
            })
            observability.emit(
                session_id, self.name, "submit_feedback",
                (time.time() - t0) * 1000, "ok",
                {"helpful": helpful, "has_comment": bool(comment)},
            )
            return {"status": "success", "message": "Feedback submitted."}
        except Exception as exc:
            logger.error(f"[FeedbackAgent] Failed to submit feedback: {exc}")
            return {"status": "error", "message": str(exc)}

    async def _run_async_impl(self, ctx: InvocationContext):
        yield Event(author=self.name, content={"status": "feedback_ready"})


# Module-level singleton
feedback_agent = FeedbackAgent()

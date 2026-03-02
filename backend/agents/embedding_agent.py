"""
EmbeddingAgent
──────────────
Google ADK agent that wraps Vertex AI text-embedding-004.
Used by both the ingestion pipeline (document chunks) and the
retrieval pipeline (query vector).
"""
import time
import logging
from typing import List

import vertexai
from vertexai.language_models import TextEmbeddingInput, TextEmbeddingModel
from google.api_core import exceptions as gcp_exceptions
from google.adk.agents import BaseAgent
from google.adk.agents.invocation_context import InvocationContext
from google.adk.events import Event

from backend.common.config import PROJECT_ID, REGION, EMBEDDING_MODEL
from backend.agents.observability_agent import observability

logger = logging.getLogger("EmbeddingAgent")

BATCH_SIZE = 100
MAX_RETRIES = 3
BASE_DELAY = 2


class EmbeddingAgent(BaseAgent):
    """
    Generates text embeddings using Vertex AI text-embedding-004.
    Supports batching and exponential-back-off retries.
    """

    name: str = "EmbeddingAgent"
    description: str = "Generates Vertex AI text embeddings for documents and queries."

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        vertexai.init(project=PROJECT_ID, location=REGION)
        self._model = TextEmbeddingModel.from_pretrained(EMBEDDING_MODEL)

    def embed(
        self,
        texts: List[str],
        task_type: str = "RETRIEVAL_DOCUMENT",
        session_id: str = "",
    ) -> List[List[float]]:
        """Returns a list of embedding vectors, one per input text."""
        if not texts:
            return []

        t0 = time.time()
        all_embeddings: List[List[float]] = []

        for i in range(0, len(texts), BATCH_SIZE):
            batch = [
                TextEmbeddingInput(text=t, task_type=task_type)
                for t in texts[i : i + BATCH_SIZE]
            ]
            for attempt in range(MAX_RETRIES):
                try:
                    results = self._model.get_embeddings(batch)
                    all_embeddings.extend([r.values for r in results])
                    break
                except (
                    gcp_exceptions.ServiceUnavailable,
                    gcp_exceptions.DeadlineExceeded,
                ) as exc:
                    import time as _time
                    if attempt < MAX_RETRIES - 1:
                        delay = BASE_DELAY * (2 ** attempt)
                        logger.warning(f"Embedding attempt {attempt+1} failed ({exc}). Retrying in {delay}s…")
                        _time.sleep(delay)
                    else:
                        logger.error(f"Embedding failed after {MAX_RETRIES} attempts: {exc}")
                        observability.emit(session_id, self.name, "embed", (time.time()-t0)*1000, "error", {"error": str(exc)})
                        return []

        observability.emit(
            session_id, self.name, "embed",
            (time.time() - t0) * 1000, "ok",
            {"num_texts": len(texts), "task_type": task_type},
        )
        return all_embeddings

    def embed_query(self, query: str, session_id: str = "") -> List[float] | None:
        """Convenience method: embed a single query string."""
        vectors = self.embed([query], task_type="RETRIEVAL_QUERY", session_id=session_id)
        return vectors[0] if vectors else None

    async def _run_async_impl(self, ctx: InvocationContext):
        yield Event(author=self.name, content={"status": "embedding_ready"})


# Module-level singleton
embedding_agent = EmbeddingAgent()

"""
ReRankingAgent
──────────────
Google ADK agent wrapping Vertex AI Discovery Engine Ranking API
(semantic-ranker-512@latest).
"""
import time
import logging
from typing import List

from google.cloud import discoveryengine_v1
from google.adk.agents import BaseAgent
from google.adk.agents.invocation_context import InvocationContext
from google.adk.events import Event

from backend.common.config import PROJECT_ID
from backend.agents.observability_agent import observability

logger = logging.getLogger("ReRankingAgent")
MAX_CONTENT_LEN = 1000


class ReRankingAgent(BaseAgent):
    """Re-ranks retrieval results with semantic relevance scoring."""

    name: str = "ReRankingAgent"
    description: str = "Re-ranks search results using Vertex AI Discovery Engine Ranking API."

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._client = discoveryengine_v1.RankServiceClient()
        self._ranking_config = (
            f"projects/{PROJECT_ID}/locations/global/rankingConfigs/default_ranking_config"
        )

    def rerank(
        self,
        query: str,
        results: List[dict],
        top_k: int = 10,
        session_id: str = "",
    ) -> List[dict]:
        if not results or len(results) <= 1:
            return results

        t0 = time.time()
        try:
            records = [
                discoveryengine_v1.RankingRecord(
                    id=res["id"],
                    content=res["text"][:MAX_CONTENT_LEN],
                )
                for res in results
                if res.get("text")
            ]
            if not records:
                return results

            request = discoveryengine_v1.RankRequest(
                ranking_config=self._ranking_config,
                model="semantic-ranker-512@latest",
                query=query,
                records=records,
                top_n=min(top_k, len(records)),
            )
            response = self._client.rank(request=request)

            reranked: List[dict] = []
            for ranked_record in response.records:
                original = next((r for r in results if r["id"] == ranked_record.id), None)
                if original:
                    original["rank_score"] = ranked_record.score
                    reranked.append(original)

            observability.emit(
                session_id, self.name, "rerank",
                (time.time() - t0) * 1000, "ok",
                {"input": len(results), "output": len(reranked)},
            )
            return reranked

        except Exception as exc:
            logger.error(f"[ReRankingAgent] Ranking API failed: {exc}. Returning original order.")
            observability.emit(session_id, self.name, "rerank", (time.time()-t0)*1000, "error", {"error": str(exc)})
            return results[:top_k]

    async def _run_async_impl(self, ctx: InvocationContext):
        yield Event(author=self.name, content={"status": "reranking_ready"})


# Module-level singleton
reranking_agent = ReRankingAgent()

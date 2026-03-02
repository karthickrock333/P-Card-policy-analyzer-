"""
IndexingAgent
─────────────
Google ADK agent that:
  1. Upserts chunk vectors to Vertex AI Matching Engine.
  2. Stores chunk metadata (text, source) in Firestore.
"""
import json
import time
import logging
import tempfile
from typing import List

from google.cloud import aiplatform, firestore
from google.adk.agents import BaseAgent
from google.adk.agents.invocation_context import InvocationContext
from google.adk.events import Event

from backend.common.config import (
    PROJECT_ID, REGION,
    INDEX_ID, FIRESTORE_DATABASE, FIRESTORE_COLLECTION,
    GCS_BUCKET_NAME,
)
from backend.agents.parsing_chunking_agent import Chunk
from backend.agents.observability_agent import observability
from backend.common.utils import upload_blob

logger = logging.getLogger("IndexingAgent")


class IndexingAgent(BaseAgent):
    """
    Persists chunks:
      • Vertex AI Matching Engine (vectors via batch upsert JSON → GCS)
      • Firestore (text + metadata)
    """

    name: str = "IndexingAgent"
    description: str = "Upserts embeddings to Vertex AI Matching Engine and stores metadata in Firestore."

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        aiplatform.init(project=PROJECT_ID, location=REGION)
        self._db = firestore.Client(project=PROJECT_ID, database=FIRESTORE_DATABASE)

    # ── Public entry point ────────────────────────────────────────────────────
    def index(
        self,
        chunks: List[Chunk],
        embeddings: List[List[float]],
        collection: str = FIRESTORE_COLLECTION,
        session_id: str = "",
    ) -> None:
        """Index chunks + their embedding vectors."""
        if not chunks or not embeddings:
            logger.warning("IndexingAgent: nothing to index.")
            return

        t0 = time.time()
        self._upsert_firestore(chunks, collection)
        self._upsert_vector_index(chunks, embeddings, collection)
        observability.emit(
            session_id, self.name, "index",
            (time.time() - t0) * 1000, "ok",
            {"num_chunks": len(chunks), "collection": collection},
        )
        logger.info(f"[IndexingAgent] Indexed {len(chunks)} chunks into '{collection}'.")

    # ── Firestore ─────────────────────────────────────────────────────────────
    def _upsert_firestore(self, chunks: List[Chunk], collection: str) -> None:
        col_ref = self._db.collection(collection)
        batch   = self._db.batch()
        for chunk in chunks:
            doc_ref = col_ref.document(chunk.id)
            batch.set(doc_ref, {
                "text":     chunk.text,
                "source":   chunk.source,
                "language": chunk.language,
                "metadata": chunk.metadata,
            })
        batch.commit()
        logger.info(f"[IndexingAgent] Firestore batch committed: {len(chunks)} docs → '{collection}'")

    # ── Vertex AI Matching Engine (batch upsert via GCS JSON) ─────────────────
    def _upsert_vector_index(
        self,
        chunks: List[Chunk],
        embeddings: List[List[float]],
        collection: str,
    ) -> None:
        if not INDEX_ID:
            logger.warning("INDEX_ID not set — skipping vector upsert.")
            return

        # Build JSONL file (one record per line)
        records = []
        for chunk, vec in zip(chunks, embeddings):
            records.append(json.dumps({"id": chunk.id, "embedding": vec}))
        jsonl_content = "\n".join(records)

        # Write to a temp file and upload to GCS
        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
            f.write(jsonl_content)
            tmp_path = f.name

        gcs_path = f"index_updates/{collection}/{time.time():.0f}.json"
        upload_blob(GCS_BUCKET_NAME, tmp_path, gcs_path)

        # Trigger upsert on the index
        try:
            index = aiplatform.MatchingEngineIndex(INDEX_ID)
            index.upsert_datapoints(
                datapoints=[
                    aiplatform.matching_engine.matching_engine_index_endpoint.MatchingEngineIndexEndpoint.Datapoint(
                        datapoint_id=chunk.id,
                        feature_vector=emb,
                    )
                    for chunk, emb in zip(chunks, embeddings)
                ]
            )
            logger.info(f"[IndexingAgent] Upserted {len(chunks)} vectors to Matching Engine.")
        except Exception as exc:
            logger.error(f"[IndexingAgent] Vector upsert failed: {exc}")

    async def _run_async_impl(self, ctx: InvocationContext):
        yield Event(author=self.name, content={"status": "indexing_ready"})


# Module-level singleton
indexing_agent = IndexingAgent()

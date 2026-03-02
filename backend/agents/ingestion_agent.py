"""
IngestionAgent
──────────────
Google ADK agent that:
  1. Lists documents in GCS (or accepts a local directory).
  2. Downloads each file.
  3. Orchestrates ParsingChunkingAgent → EmbeddingAgent → IndexingAgent.

This agent is the entry point for the entire ingestion pipeline.
"""
import os
import time
import logging
import tempfile
from typing import List

from google.cloud import storage
from google.adk.agents import BaseAgent
from google.adk.agents.invocation_context import InvocationContext
from google.adk.events import Event

from backend.common.config import PROJECT_ID, GCS_BUCKET_NAME, TENANT, HD_SKYE_DOCUMENTS_PREFIX, FIRESTORE_COLLECTION
from backend.agents.parsing_chunking_agent import parsing_chunking_agent
from backend.agents.embedding_agent import embedding_agent
from backend.agents.indexing_agent import indexing_agent
from backend.agents.observability_agent import observability

logger = logging.getLogger("IngestionAgent")

SUPPORTED_EXTENSIONS = {".pdf", ".docx"}


class IngestionAgent(BaseAgent):
    """
    Full ingestion pipeline: GCS download → parse → embed → index.
    Can also ingest from a local directory (useful for testing).
    """

    name: str = "IngestionAgent"
    description: str = "Downloads documents from GCS, parses, embeds, and indexes them."

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._storage_client = storage.Client(project=PROJECT_ID)

    # ── Public entry points ───────────────────────────────────────────────────
    def ingest_from_gcs(
        self,
        bucket_name: str = GCS_BUCKET_NAME,
        prefix: str = "",
        collection: str = FIRESTORE_COLLECTION,
        session_id: str = "",
    ) -> dict:
        """Download all supported files from a GCS prefix and run the pipeline."""
        t0 = time.time()
        logger.info(f"[IngestionAgent] Listing gs://{bucket_name}/{prefix}")

        blobs = self._storage_client.list_blobs(bucket_name, prefix=prefix)
        processed = 0
        errors = 0

        with tempfile.TemporaryDirectory() as tmp_dir:
            for blob in blobs:
                ext = os.path.splitext(blob.name)[1].lower()
                if ext not in SUPPORTED_EXTENSIONS:
                    continue
                local_path = os.path.join(tmp_dir, os.path.basename(blob.name))
                try:
                    blob.download_to_filename(local_path)
                    self._process_file(local_path, original_source=blob.name, collection=collection, session_id=session_id)
                    processed += 1
                except Exception as exc:
                    logger.error(f"[IngestionAgent] Failed to process {blob.name}: {exc}")
                    errors += 1

        result = {"processed": processed, "errors": errors, "duration_ms": round((time.time()-t0)*1000, 2)}
        observability.emit(session_id, self.name, "ingest_gcs", result["duration_ms"], "ok" if not errors else "partial", result)
        return result

    def ingest_from_local(
        self,
        directory: str,
        collection: str = FIRESTORE_COLLECTION,
        session_id: str = "",
    ) -> dict:
        """Ingest all supported files from a local directory (for dev/testing)."""
        t0 = time.time()
        processed, errors = 0, 0
        for filename in os.listdir(directory):
            ext = os.path.splitext(filename)[1].lower()
            if ext not in SUPPORTED_EXTENSIONS:
                continue
            file_path = os.path.join(directory, filename)
            try:
                self._process_file(file_path, original_source=filename, collection=collection, session_id=session_id)
                processed += 1
            except Exception as exc:
                logger.error(f"[IngestionAgent] Failed to process {filename}: {exc}")
                errors += 1

        result = {"processed": processed, "errors": errors, "duration_ms": round((time.time()-t0)*1000, 2)}
        observability.emit(session_id, self.name, "ingest_local", result["duration_ms"], "ok" if not errors else "partial", result)
        return result

    def ingest_single_file(
        self,
        file_path: str,
        collection: str = FIRESTORE_COLLECTION,
        session_id: str = "",
    ) -> dict:
        """Ingest one specific file (GCS trigger use-case)."""
        t0 = time.time()
        try:
            self._process_file(file_path, original_source=os.path.basename(file_path), collection=collection, session_id=session_id)
            result = {"processed": 1, "errors": 0, "duration_ms": round((time.time()-t0)*1000, 2)}
        except Exception as exc:
            result = {"processed": 0, "errors": 1, "error": str(exc), "duration_ms": round((time.time()-t0)*1000, 2)}
        observability.emit(session_id, self.name, "ingest_single", result["duration_ms"], "ok" if not result["errors"] else "error", result)
        return result

    # ── Internal orchestration ────────────────────────────────────────────────
    def _process_file(
        self,
        file_path: str,
        original_source: str,
        collection: str,
        session_id: str,
    ) -> None:
        logger.info(f"[IngestionAgent] Processing: {original_source}")

        # Step 1: Parse & chunk
        chunks = parsing_chunking_agent.parse_and_chunk(file_path, session_id=session_id)
        if not chunks:
            logger.warning(f"[IngestionAgent] No chunks produced for {original_source}")
            return

        # Assign proper source name
        for chunk in chunks:
            chunk.source = original_source

        # Step 2: Embed
        texts = [c.text for c in chunks]
        embeddings = embedding_agent.embed(texts, task_type="RETRIEVAL_DOCUMENT", session_id=session_id)
        if not embeddings or len(embeddings) != len(chunks):
            logger.error(f"[IngestionAgent] Embedding mismatch for {original_source}. Skipping.")
            return

        # Step 3: Index
        indexing_agent.index(chunks, embeddings, collection=collection, session_id=session_id)
        logger.info(f"[IngestionAgent] ✓ {original_source}: {len(chunks)} chunks indexed.")

    async def _run_async_impl(self, ctx: InvocationContext):
        yield Event(author=self.name, content={"status": "ingestion_ready"})


# Module-level singleton
ingestion_agent = IngestionAgent()

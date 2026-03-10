"""
retrieval_agent.py
===================
Searches the Vertex AI Matching Engine vector index for semantically similar
document chunks and retrieves chunk text from Firestore.

Simplified for P-Card agent: no location filtering, no complex guards.
"""
from typing import List
from google.cloud import aiplatform, firestore
from google.adk.agents import Agent
from vertexai.language_models import TextEmbeddingInput, TextEmbeddingModel
import vertexai

from agentic_code.config import (
    PROJECT_ID, REGION, INDEX_ENDPOINT_ID, DEPLOYED_INDEX_ID,
    FIRESTORE_COLLECTION, FIRESTORE_DATABASE, TENANT,
)
from agentic_code.tools.cache_tools import cache
import logging

logger = logging.getLogger("HD_SKYE_AGENT")


def _embed_query(query_text: str) -> List[float]:
    """Embed a query string using the correct RETRIEVAL_QUERY task type."""
    try:
        vertexai.init(project=PROJECT_ID, location=REGION)
        model = TextEmbeddingModel.from_pretrained("text-embedding-004")
        inputs = [TextEmbeddingInput(text=query_text, task_type="RETRIEVAL_QUERY")]
        result = model.get_embeddings(inputs)
        return result[0].values
    except Exception as e:
        logger.error(f"[retrieval_agent] Embedding failed: {e}")
        return []


def search_vectors(query_text: str, top_k: int = 10) -> List[dict]:
    """
    Search the Vertex AI Matching Engine for similar chunks and return
    enriched results with text from Firestore.
    """
    # ── Cache check ──────────────────────────────────────────────────
    cache_key = f"search:{TENANT}:{query_text}:{top_k}"
    cached = cache.get(cache_key)
    if cached:
        logger.info(f"[retrieval_agent] Cache hit for query")
        return cached

    # ── Embed the query ───────────────────────────────────────────────
    logger.info(f"[retrieval_agent] Embedding query...")
    query_vector = _embed_query(query_text)
    if not query_vector:
        logger.error("[retrieval_agent] Failed to generate query embedding.")
        return []

    # ── Connect to index endpoint ────────────────────────────────────
    try:
        aiplatform.init(project=PROJECT_ID, location=REGION)

        if "/" in INDEX_ENDPOINT_ID:
            # Full resource name provided
            endpoint = aiplatform.MatchingEngineIndexEndpoint(INDEX_ENDPOINT_ID)
        else:
            # Display name lookup
            eps = aiplatform.MatchingEngineIndexEndpoint.list(
                filter=f'display_name="{INDEX_ENDPOINT_ID}"'
            )
            if not eps:
                logger.error(f"[retrieval_agent] No endpoint found: {INDEX_ENDPOINT_ID}")
                return []
            endpoint = eps[0]

        logger.info(f"[retrieval_agent] Using endpoint: {endpoint.resource_name}")
        logger.info(f"[retrieval_agent] Deployed index ID: {DEPLOYED_INDEX_ID}")

    except Exception as e:
        logger.error(f"[retrieval_agent] Endpoint connection failed: {e}")
        return []

    # ── Find neighbors ────────────────────────────────────────────────
    try:
        response = endpoint.find_neighbors(
            deployed_index_id=DEPLOYED_INDEX_ID,
            queries=[query_vector],
            num_neighbors=top_k,
        )
    except Exception as e:
        logger.error(f"[retrieval_agent] find_neighbors failed: {e}")
        return []

    if not response or not response[0]:
        logger.warning("[retrieval_agent] find_neighbors returned empty response.")
        return []

    neighbors = response[0]
    logger.info(f"[retrieval_agent] Got {len(neighbors)} neighbors from vector search.")

    # ── Fetch from Firestore ──────────────────────────────────────────
    try:
        db = firestore.Client(project=PROJECT_ID, database=FIRESTORE_DATABASE)
        col_ref = db.collection(FIRESTORE_COLLECTION)

        doc_refs = [col_ref.document(n.id) for n in neighbors]
        docs = db.get_all(doc_refs)

        # Build a map from doc_id → doc data for reliable pairing
        doc_map = {}
        for doc in docs:
            if doc.exists:
                doc_map[doc.id] = doc.to_dict()

        all_results = []
        for neighbor in neighbors:
            info = doc_map.get(neighbor.id)
            if not info:
                logger.warning(f"[retrieval_agent] Firestore doc not found: {neighbor.id}")
                continue

            text = info.get("text") or info.get("content") or ""
            source = (
                info.get("source")
                or info.get("metadata", {}).get("filename")
                or info.get("metadata", {}).get("source")
                or "Unknown"
            )

            if not text:
                continue

            all_results.append({
                "id": neighbor.id,
                "distance": neighbor.distance,
                "text": text,
                "source": source,
                "collection": FIRESTORE_COLLECTION,
            })

    except Exception as e:
        logger.error(f"[retrieval_agent] Firestore fetch failed: {e}")
        return []

    logger.info(f"[retrieval_agent] Returning {len(all_results)} results.")

    if all_results:
        cache.set(cache_key, all_results, ttl=3600)

    return all_results


# ─── ADK Agent Definition ───────────────────────────────────────────────────

retrieval_agent = Agent(
    name="retrieval_agent",
    model="gemini-2.0-flash",
    description="Searches vector index for relevant P-Card policy document chunks.",
    instruction="""You are the Retrieval Agent.
Use the search_vectors tool to find relevant document chunks for a given query.
Return the list of results with id, text, source, and distance.""",
    tools=[search_vectors],
)

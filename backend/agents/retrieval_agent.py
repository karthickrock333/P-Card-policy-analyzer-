"""
RetrievalAgent
──────────────
Google ADK agent that:
  1. Generates a query embedding (via EmbeddingAgent).
  2. Searches Vertex AI Matching Engine (multiple deployed indexes).
  3. Looks up chunk metadata from Firestore (batched).
  4. Applies OPCO + region filtering.
  5. Re-ranks results (via ReRankingAgent).
  6. Caches results (via CachingAgent).
"""
import os
import time
import logging
from typing import List

from google.cloud import aiplatform, firestore
from google.adk.agents import BaseAgent
from google.adk.agents.invocation_context import InvocationContext
from google.adk.events import Event

from backend.common.config import (
    PROJECT_ID, REGION,
    INDEX_ENDPOINT_ID, DEPLOYED_INDEX_ID,
    FIRESTORE_DATABASE, FIRESTORE_COLLECTION, TENANT,
)
from backend.common.opco_classifier import (
    filter_hv_results, is_holiday_query, prioritize_holiday_results,
)
from backend.agents.query_understanding_agent import REGION_GROUPS
from backend.agents.embedding_agent import embedding_agent
from backend.agents.reranking_agent import reranking_agent
from backend.agents.caching_agent import caching_agent
from backend.agents.observability_agent import observability

logger = logging.getLogger("RetrievalAgent")

# All index → collection pairs to query
_INDEX_TARGETS = [
    {"deployed_index_id": DEPLOYED_INDEX_ID,         "collection": FIRESTORE_COLLECTION},
    {"deployed_index_id": "apac_payroll_deployed",    "collection": "apac-payroll-chunks"},
]


class RetrievalAgent(BaseAgent):
    """
    Multi-index vector search with OPCO filtering, region filtering, and re-ranking.
    """

    name: str = "RetrievalAgent"
    description: str = "Performs multi-index vector search and returns ranked, filtered results."

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        aiplatform.init(project=PROJECT_ID, location=REGION)
        self._db = firestore.Client(project=PROJECT_ID, database=FIRESTORE_DATABASE)

    # ── Public entry point ────────────────────────────────────────────────────
    def search(
        self,
        query_text: str,
        top_k: int = 10,
        target_region: str = "Global",
        target_group: str = "global",
        session_id: str = "",
        allowed_regions: List[str] | None = None,
    ) -> List[dict]:
        t0 = time.time()

        # 1. Cache check
        cache_key = f"search:{TENANT}:{query_text}:{top_k}"
        cached = caching_agent.get(cache_key, session_id=session_id)
        if cached is not None:
            return cached

        # 2. Embed the query
        query_vector = embedding_agent.embed_query(query_text, session_id=session_id)
        if not query_vector:
            return []

        # 3. Multi-index ANN search
        raw_results = self._multi_index_search(query_vector, top_k, session_id)

        if not raw_results:
            observability.emit(session_id, self.name, "search", (time.time()-t0)*1000, "no_results", {})
            return []

        # 4. Remove Hitachi Vantara files
        raw_results = filter_hv_results(raw_results)

        # 5. Boost holiday files if query is about holidays
        if is_holiday_query(query_text):
            raw_results = prioritize_holiday_results(raw_results)

        # 6. Region filter (supports multi-region for managers)
        filtered = self._filter_by_region(
            raw_results, target_region, target_group,
            allowed_regions=allowed_regions,
        )
        
        # Log filtering results for debugging
        if allowed_regions and len(filtered) < len(raw_results):
            logger.info(
                f"[RetrievalAgent] Region filtering: {len(raw_results)} → {len(filtered)} results "
                f"(target={target_region}, allowed={allowed_regions})"
            )
        
        # Only fall back if we got zero results (shouldn't happen with "global" keyword)
        if not filtered and raw_results:
            logger.warning(
                f"[RetrievalAgent] Region filter returned zero results! "
                f"target={target_region}, allowed={allowed_regions}. Using top 3 raw results."
            )
            results = raw_results[:3]  # Limit fallback to avoid showing too much irrelevant data
        else:
            results = filtered

        # 7. Re-rank
        if len(results) > 1:
            results = reranking_agent.rerank(query_text, results, top_k=top_k, session_id=session_id)

        # 8. Cache
        caching_agent.set(cache_key, results, ttl=3600, session_id=session_id)

        observability.emit(
            session_id, self.name, "search",
            (time.time() - t0) * 1000, "ok",
            {"region": target_region, "results": len(results)},
        )
        return results

    # ── ANN Search ────────────────────────────────────────────────────────────
    def _multi_index_search(
        self, query_vector: List[float], top_k: int, session_id: str
    ) -> List[dict]:
        if not INDEX_ENDPOINT_ID:
            logger.warning("[RetrievalAgent] INDEX_ENDPOINT_ID not set. Skipping.")
            return []

        try:
            # Resolve endpoint
            if "/" in INDEX_ENDPOINT_ID:
                endpoint = aiplatform.MatchingEngineIndexEndpoint(INDEX_ENDPOINT_ID)
            else:
                endpoints = aiplatform.MatchingEngineIndexEndpoint.list(
                    filter=f'display_name="{INDEX_ENDPOINT_ID}"'
                )
                if not endpoints:
                    logger.error(f"Endpoint '{INDEX_ENDPOINT_ID}' not found.")
                    return []
                endpoint = endpoints[0]

            all_results: List[dict] = []
            initial_k = min(top_k * 2, 20)

            for idx_info in _INDEX_TARGETS:
                dep_id  = idx_info["deployed_index_id"]
                col_name = idx_info["collection"]

                # Only query if this index is actually deployed
                if not any(d.id == dep_id for d in endpoint.deployed_indexes):
                    continue

                try:
                    response = endpoint.find_neighbors(
                        deployed_index_id=dep_id,
                        queries=[query_vector],
                        num_neighbors=initial_k,
                    )
                    if response:
                        all_results.extend(
                            self._fetch_firestore_metadata(response[0], col_name)
                        )
                except Exception as exc:
                    logger.error(f"[RetrievalAgent] Query on {dep_id} failed: {exc}")

            return all_results

        except Exception as exc:
            logger.error(f"[RetrievalAgent] Multi-index search failed: {exc}")
            return []

    def _fetch_firestore_metadata(self, neighbors, collection: str) -> List[dict]:
        """Batch-fetch Firestore docs for the ANN neighbors."""
        col_ref  = self._db.collection(collection)
        doc_refs = [col_ref.document(n.id) for n in neighbors]
        docs     = self._db.get_all(doc_refs)

        results: List[dict] = []
        for neighbor, doc in zip(neighbors, docs):
            if doc.exists:
                info   = doc.to_dict()
                text   = info.get("text") or info.get("content") or "[Empty]"
                source = info.get("source") or info.get("metadata", {}).get("filename") or "Unknown"
                results.append({
                    "id":         neighbor.id,
                    "distance":   neighbor.distance,
                    "text":       text,
                    "source":     source,
                    "collection": collection,
                })
        return results

    # ── Country code → name mapping ────────────────────────────────────────────
    _COUNTRY_CODE_TO_NAMES: dict[str, list[str]] = {
        "IN": ["india"],
        "GB": ["uk", "united kingdom", "united_kingdom"],
        "US": ["united states", "united_states", "usa", "america"],
        "JP": ["japan"],
        "VN": ["vietnam"],
        "TH": ["thailand"],
        "SG": ["singapore"],
        "MY": ["malaysia"],
        "CN": ["china"],
        "KR": ["korea"],
        "AU": ["australia"],
        "NZ": ["new zealand", "new_zealand"],
        "HK": ["hong kong", "hong_kong"],
        "TW": ["taiwan"],
        "PL": ["poland"],
        "BE": ["belgium"],
        "DE": ["germany"],
        "FR": ["france"],
        "NL": ["netherlands"],
        "ES": ["spain"],
        "CA": ["canada"],
        "MX": ["mexico"],
        "BR": ["brazil"],
        "AE": ["uae", "dubai"],
        "ZA": ["south africa", "south_africa"],
        "IL": ["israel"],
        "IT": ["italy"],
        "SE": ["sweden"],
        "RO": ["romania"],
        "CZ": ["czech"],
        "PH": ["philippines"],
        "ID": ["indonesia"],
    }

    def _resolve_region_keywords(self, region: str) -> list[str]:
        """Convert a region (country code or name) into all search keywords."""
        region_up = region.strip().upper()
        region_low = region.strip().lower()

        keywords = [region_low]  # always include the raw value

        # If it's a 2-letter country code, expand to full names
        if region_up in self._COUNTRY_CODE_TO_NAMES:
            keywords.extend(self._COUNTRY_CODE_TO_NAMES[region_up])
        else:
            # If it's a full name, also add the code
            for code, names in self._COUNTRY_CODE_TO_NAMES.items():
                if region_low in names:
                    keywords.append(code.lower())
                    keywords.extend(names)
                    break

        # Add the group (apac/emea)
        group = REGION_GROUPS.get(region_low)
        if group:
            keywords.append(group)

        return list(set(keywords))

    # ── Region filtering ──────────────────────────────────────────────────────
    def _filter_by_region(
        self,
        results: List[dict],
        target_region: str,
        target_group: str,
        allowed_regions: List[str] | None = None,
    ) -> List[dict]:
        if target_region == "Global" and not allowed_regions:
            return results

        # Build the full set of keywords to match in filenames
        all_keywords: set[str] = set()

        # Primary region keywords
        all_keywords.update(self._resolve_region_keywords(target_region))
        all_keywords.add(target_group.lower())

        # Manager: add keywords for all allowed regions
        if allowed_regions:
            for region in allowed_regions:
                all_keywords.update(self._resolve_region_keywords(region))

        all_keywords.add("global")  # global policies always included
        all_keywords.discard("")    # remove empty strings

        # Build regex patterns for word-boundary matching to avoid false positives
        # e.g., "in" should not match "entertainment" or "training"
        import re
        patterns = []
        for kw in all_keywords:
            # Use word boundaries for short country codes (2-3 chars) to avoid partial matches
            if len(kw) <= 3 and kw.isalpha():
                patterns.append(re.compile(r'\b' + re.escape(kw) + r'\b', re.IGNORECASE))
            else:
                # For longer keywords, substring match is fine
                patterns.append(re.compile(re.escape(kw), re.IGNORECASE))

        filtered: List[dict] = []
        for res in results:
            src = res.get("source", "")
            if any(pattern.search(src) for pattern in patterns):
                filtered.append(res)

        return filtered

    async def _run_async_impl(self, ctx: InvocationContext):
        yield Event(author=self.name, content={"status": "retrieval_ready"})


# Module-level singleton
retrieval_agent = RetrievalAgent()

"""
QueryUnderstandingAgent
────────────────────────
Google ADK agent responsible for:
  1. Expanding abbreviations (p-card → procurement card, etc.)
  2. Detecting small-talk / greetings
  3. Detecting follow-up questions via LLM
  4. Classifying response intent: 'concise' | 'detailed'
  5. Rewriting follow-up queries into standalone search queries
  6. Extracting the target geographic region from a query
"""
import re
import time
import logging
from dataclasses import dataclass

import vertexai
from vertexai.generative_models import GenerativeModel
from google.adk.agents import BaseAgent
from google.adk.agents.invocation_context import InvocationContext
from google.adk.events import Event

from backend.common.config import PROJECT_ID, REGION, GEMINI_MODEL
from backend.agents.observability_agent import observability

logger = logging.getLogger("QueryUnderstandingAgent")

# ── Abbreviation expansions ───────────────────────────────────────────────────
ABBREVIATION_MAP = {
    "p-card": "procurement card corporate card",
    "pcard":  "procurement card corporate card",
    "wfh":    "work from home remote work",
    "pto":    "paid time off vacation leave",
    "ooo":    "out of office",
    "fmla":   "family medical leave act",
    "usa":    "united states america",
    "america":"united states",
    "us":     "united states",
    "uk":     "united kingdom",
}

# ── Small-talk patterns ───────────────────────────────────────────────────────
_GREETINGS = [
    r'\bhi\b', r'\bhello\b', r'\bhey\b', r'\bhow are you\b',
    r'\bgood morning\b', r'\bgood afternoon\b', r'\bgood evening\b',
    r'\bwhat can you do\b', r'\bwho are you\b',
]
_GREETING_RE = re.compile('|'.join(_GREETINGS), re.IGNORECASE)

# ── Region normalization ──────────────────────────────────────────────────────
REGION_GROUPS = {
    "india": "apac", "japan": "apac", "vietnam": "apac",
    "thailand": "apac", "singapore": "apac", "malaysia": "apac",
    "china": "apac", "korea": "apac", "australia": "apac",
    "new zealand": "apac", "hong kong": "apac", "taiwan": "apac",
    "uk": "emea", "united kingdom": "emea", "poland": "emea",
    "belgium": "emea", "germany": "emea", "france": "emea",
    "netherlands": "emea", "spain": "emea",
}


@dataclass
class QueryAnalysis:
    original_query: str
    expanded_query: str
    is_small_talk: bool
    is_followup: bool
    intent: str              # 'concise' | 'detailed'
    search_query: str        # possibly rewritten
    target_region: str
    target_group: str        # 'apac' | 'emea' | original country


class QueryUnderstandingAgent(BaseAgent):
    """
    Analyses a user query and returns a QueryAnalysis dataclass.
    All LLM calls use Gemini Flash; failures fall back gracefully.
    """

    name: str = "QueryUnderstandingAgent"
    description: str = (
        "Expands abbreviations, detects intent, follow-ups, and extracts "
        "geographic context from user queries."
    )

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        vertexai.init(project=PROJECT_ID, location=REGION)
        self._model = GenerativeModel(GEMINI_MODEL)

    # ── Public entry point ────────────────────────────────────────────────────
    def analyze(self, query: str, history_text: str, session_id: str = "") -> QueryAnalysis:
        t0 = time.time()

        expanded = self._expand_abbreviations(query)
        is_small = self._is_small_talk(expanded)
        is_follow = self._is_followup(expanded, history_text)

        # Intent classification (only when needed)
        intent = "detailed"
        if is_follow or any(w in expanded.lower() for w in ("summary", "short", "brief", "fact")):
            intent = self._classify_intent(expanded, history_text)

        # Query rewrite + region extraction
        if is_follow:
            search_q = self._rewrite_query(expanded, history_text)
            region   = self._extract_region(search_q, history_text)
        else:
            search_q = expanded
            region   = self._extract_region(expanded, history_text)

        group = REGION_GROUPS.get(region.lower(), region).lower()

        observability.emit(
            session_id, self.name, "analyze",
            (time.time() - t0) * 1000, "ok",
            {"is_small": is_small, "is_follow": is_follow, "intent": intent, "region": region},
        )

        return QueryAnalysis(
            original_query=query,
            expanded_query=expanded,
            is_small_talk=is_small,
            is_followup=is_follow,
            intent=intent,
            search_query=search_q,
            target_region=region,
            target_group=group,
        )

    # ── Private helpers ───────────────────────────────────────────────────────
    def _expand_abbreviations(self, query: str) -> str:
        q_lower = query.lower()
        for abbrev, expansion in ABBREVIATION_MAP.items():
            if abbrev in q_lower:
                return f"{query} {expansion}"
        return query

    def _is_small_talk(self, query: str) -> bool:
        clean = re.sub(r"[?.!,]", "", query.lower().strip())
        return bool(_GREETING_RE.search(clean))

    def _is_followup(self, query: str, history_text: str) -> bool:
        if not history_text:
            return False
        try:
            prompt = f"""Analyze the conversation history and the new user query.
Return 'True' ONLY if the query depends on the history (follow-up).
Return 'False' for standalone new topics or greetings.

Conversation History:
{history_text}

User Query: {query}

Is Follow-up (True/False):"""
            response = self._model.generate_content(prompt)
            return "true" in response.text.strip().lower()
        except Exception as exc:
            logger.warning(f"is_followup LLM failed: {exc}")
            return any(w in query.lower() for w in ("it", "that", "this", "these", "summarize", "more"))

    def _classify_intent(self, query: str, history_text: str) -> str:
        try:
            prompt = f"""Determine if the user wants a 'concise' or 'detailed' response.
Return 'concise' ONLY for summary/brief requests.  Otherwise return 'detailed'.

History:
{history_text}

Query: {query}

Response Style (concise/detailed):"""
            response = self._model.generate_content(prompt)
            intent = response.text.strip().lower()
            if "concise" in intent and not any(f in query.lower() for f in ("what about", "and for", "how about")):
                return "concise"
            return "detailed"
        except Exception as exc:
            logger.warning(f"classify_intent LLM failed: {exc}")
            return "detailed"

    def _rewrite_query(self, query: str, history_text: str) -> str:
        try:
            prompt = f"""Rewrite the query into a standalone search query using all necessary context from history.
RULES:
1. If the query is a completely new topic, return it UNCHANGED.
2. If asking for a summary of a previous topic, search for the original topic without words like 'summary' or 'brief'.

History:
{history_text}

New Query: {query}

Standalone Search Query:"""
            response = self._model.generate_content(prompt)
            return response.text.strip()
        except Exception as exc:
            logger.warning(f"rewrite_query LLM failed: {exc}")
            return query

    def _extract_region(self, query: str, history_text: str) -> str:
        try:
            prompt = f"""Identify the country or region from the query.
Return ONLY the region name (e.g., "United Kingdom", "Japan", "India").
Map 'USA'/'US'/'America' → 'United States'. Map 'UK' → 'United Kingdom'.
If none, return 'Global'.

Query: {query}

Country:"""
            response = self._model.generate_content(prompt)
            return response.text.strip().replace('"', "").replace("'", "")
        except Exception as exc:
            logger.warning(f"extract_region LLM failed: {exc}")
            return "Global"

    async def _run_async_impl(self, ctx: InvocationContext):
        yield Event(author=self.name, content={"status": "query_understanding_ready"})


# Module-level singleton
query_understanding_agent = QueryUnderstandingAgent()

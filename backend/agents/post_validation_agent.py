"""
PostValidationAgent
────────────────────
Google ADK agent that validates the model-generated answer:
  1. Detects "no information" / fallback responses.
  2. If a fallback is detected and retry_fn is provided → triggers a retry with expanded search.
  3. Extracts and filters source documents (region + HV checks).
  4. Triggers follow-up question generation.
"""
import os
import re
import time
import logging
from dataclasses import dataclass, field
from typing import Callable

from google.adk.agents import BaseAgent
from google.adk.agents.invocation_context import InvocationContext
from google.adk.events import Event

from backend.common.opco_classifier import is_hv_source
from backend.agents.observability_agent import observability

logger = logging.getLogger("PostValidationAgent")

# Phrases that indicate the model has no relevant information
FALLBACK_PHRASES = [
    "i don't have information about that",
    "no relevant context found",
    "không có thông tin",
    "情報がありません",
    "no information about that",
    "not found in the available documents",
    "missing context",
    "no relevant context found for your region",
]

SCORE_THRESHOLD = 0.2
MAX_SOURCES     = 3


@dataclass
class ValidationResult:
    answer: str
    is_no_info: bool
    sources: list[str] = field(default_factory=list)
    source_links: dict = field(default_factory=dict)


class PostValidationAgent(BaseAgent):
    """
    Validates and post-processes a generated answer.
    """

    name: str = "PostValidationAgent"
    description: str = "Validates generated answers, extracts sources, and detects no-information responses."

    # ── Public entry point ────────────────────────────────────────────────────
    def validate(
        self,
        answer: str,
        results: list[dict],
        target_region: str,
        is_greeting: bool,
        retry_fn: Callable | None = None,
        session_id: str = "",
        allowed_regions: list[str] | None = None,
    ) -> ValidationResult:
        t0 = time.time()

        # 1. Detect fallback
        is_no_info = self._is_no_info(answer)

        # 2. Retry if we have a retry callback and a fallback answer
        if is_no_info and retry_fn and not is_greeting:
            logger.info(f"[PostValidationAgent] Fallback detected — retrying with expanded search.")
            answer = retry_fn()
            is_no_info = self._is_no_info(answer)

        # 3. Extract sources (only when we have real results)
        sources: list[str] = []
        if not is_greeting and not is_no_info and results:
            sources = self._extract_sources(results, target_region, allowed_regions)

        # 4. Remove inline source references if any slipped through
        if not sources and "Source" in answer:
            parts = re.split(r"Source(?:s)?:\s*", answer, flags=re.IGNORECASE)
            answer = parts[0].strip()

        # 5. Build source links
        source_links = {s: f"/documents/{os.path.basename(s)}" for s in sources}

        observability.emit(
            session_id, self.name, "validate",
            (time.time() - t0) * 1000, "ok",
            {"is_no_info": is_no_info, "sources": len(sources)},
        )
        return ValidationResult(answer, is_no_info, sources, source_links)

    # ── Helpers ───────────────────────────────────────────────────────────────
    def _is_no_info(self, answer: str) -> bool:
        lower = answer.lower()
        return any(phrase in lower for phrase in FALLBACK_PHRASES)

    def _extract_sources(
        self, results: list[dict], target_region: str, allowed_regions: list[str] | None = None
    ) -> list[str]:
        unique: list[str] = []
        for res in results:
            # Score threshold check
            score = res.get("rank_score", res.get("distance", None))
            if score is not None and score < SCORE_THRESHOLD:
                continue

            source = res.get("source", "")
            if not source or source == "Unknown":
                continue
            basename = os.path.basename(source)

            # Skip HV sources
            if is_hv_source(source):
                continue

            # Region filtering on filename
            if target_region != "Global":
                fname_lower = basename.lower()
                
                # For managers with multiple allowed regions, accept any of them
                if allowed_regions:
                    allowed_tags = [r.lower() for r in allowed_regions] + ["global"]
                    # Accept if filename contains any allowed region or "global"
                    if not any(tag in fname_lower for tag in allowed_tags):
                        continue
                else:
                    # Original single-region logic
                    region_tag = target_region.lower()
                    if region_tag in ("uk", "united kingdom"):
                        others = ["belgium", "poland", "india", "japan", "vietnam", "germany", "thailand", "singapore"]
                        if any(o in fname_lower for o in others):
                            continue
                    else:
                        if region_tag not in fname_lower and "global" not in fname_lower:
                            continue

            if basename not in unique:
                unique.append(basename)
            if len(unique) >= MAX_SOURCES:
                break
        return unique

    async def _run_async_impl(self, ctx: InvocationContext):
        yield Event(author=self.name, content={"status": "validation_ready"})


# Module-level singleton
post_validation_agent = PostValidationAgent()

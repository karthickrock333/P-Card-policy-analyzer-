"""
post_validation_agent.py
=========================
Post-generation validation: source attribution and no-info detection.

Source attribution simplified: instead of asking an LLM to guess which
documents contributed (unreliable), we return all unique sources from the
top-ranked retrieved results that are actually in the context.
"""
import os
import re
from google.adk.agents import Agent
from config import LLM_MODEL
import logging

logger = logging.getLogger("HD_SKYE_AGENT")


def extract_unique_sources(results: list) -> list:
    """
    Return unique source filenames from all retrieved results.
    Simple and reliable — no LLM guessing involved.
    """
    if not results:
        return []

    seen = set()
    sources = []
    for r in results:
        src = r.get("source", "")
        if not src or src == "Unknown":
            continue
        bn = os.path.basename(src)
        if bn and bn not in seen:
            seen.add(bn)
            sources.append(bn)
    return sources


def validate_and_attribute(answer: str, results: list) -> dict:
    """
    Post-validation:
    1. Detect no-info / fallback answers → clear sources
    2. Extract all unique sources that were provided in the context.
    """
    FALLBACK_PHRASES = [
        "i don't have that information",
        "i don't have information",
        "no relevant context found",
        "no information about that",
        "please contact your hr portal",
        "not found in the available documents",
        "i could not find a clear match",
        "no clear answer available",
    ]

    # Check if the answer is a "no info" fallback
    answer_lower = answer.lower()
    is_no_info = any(p in answer_lower for p in FALLBACK_PHRASES)

    if is_no_info or not results:
        return {"final_sources": [], "is_no_info": is_no_info}

    # Primary gold sources — always attributed when present in context
    GOLD_SOURCE_NAMES = ["PCard_Allowable_NonAllowable.png", "pcard_gold_source.md"]

    # Secondary sources — only attributed when the answer actually references
    # the corresponding policy.  The LLM is prompted to decode (*) / (**)
    # footnotes, so if it didn't mention these policies the PDF wasn't used.
    SECONDARY_SOURCE_SIGNALS = {
        "Global Employee Gift and Celebration Policy v.2.1.pdf": [
            "global employee gift",
            "gift and celebration policy",
            "celebration policy",
            "customer gift policy",
        ],
        "Third Party Gifts Travel and Entertainment Policy.pdf": [
            "third party",
            "gifts, travel and entertainment",
            "third-party gifts",
            "entertainment policy",
        ],
    }

    seen = set()
    final_sources = []
    for r in results:
        src = r.get("source", "")
        if not src:
            continue
        bn = os.path.basename(src)
        if not bn or bn in seen:
            continue

        # Gold / primary sources are always included
        if any(name in bn for name in GOLD_SOURCE_NAMES):
            final_sources.append(bn)
            seen.add(bn)
            continue

        # Secondary sources: include only if the answer mentions the policy
        signals = SECONDARY_SOURCE_SIGNALS.get(bn)
        if signals and any(sig in answer_lower for sig in signals):
            final_sources.append(bn)
            seen.add(bn)
            logger.info(f"[post_validation] Secondary source attributed: {bn}")
        elif signals:
            logger.info(f"[post_validation] Secondary source SKIPPED (not referenced in answer): {bn}")

    return {"final_sources": final_sources, "is_no_info": False}


post_validation_agent = Agent(
    name="post_validation_agent",
    model="gemini-2.5-flash",
    description="Validates generated answers and attributes source documents.",
    instruction="""You are the Post-Validation Agent.
Use validate_and_attribute to check the answer quality and identify contributing source documents.
Return the final sources list and whether the answer is a no-info fallback.""",
    tools=[validate_and_attribute],
)

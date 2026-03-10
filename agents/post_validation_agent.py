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
from agentic_code.config import LLM_MODEL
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
    2. Extract only the sources that the LLM actually mentioned or quoted in its answer.
    """
    FALLBACK_PHRASES = [
        "i don't have that information",
        "i don't have information",
        "no relevant context found",
        "no information about that",
        "please contact your hr portal",
        "not found in the available documents",
        "i could not find a clear match"
    ]

    # Check if the answer is a "no info" fallback
    answer_lower = answer.lower()
    is_no_info = any(p in answer_lower for p in FALLBACK_PHRASES)

    if is_no_info or not results:
        return {"final_sources": [], "is_no_info": is_no_info}

    # Only include sources that the LLM actually mentioned in the text
    possible_sources = {}
    for r in results:
        src = r.get("source", "")
        if src:
            bn = os.path.basename(src)
            possible_sources[bn.lower()] = bn

    final_sources = []
    seen = set()
    for bn_lower, full_bn in possible_sources.items():
        # Match filename in the answer text
        if bn_lower in answer_lower:
            if full_bn not in seen:
                final_sources.append(full_bn)
                seen.add(full_bn)
    
    return {"final_sources": final_sources, "is_no_info": False}


post_validation_agent = Agent(
    name="post_validation_agent",
    model="gemini-2.0-flash",
    description="Validates generated answers and attributes source documents.",
    instruction="""You are the Post-Validation Agent.
Use validate_and_attribute to check the answer quality and identify contributing source documents.
Return the final sources list and whether the answer is a no-info fallback.""",
    tools=[validate_and_attribute],
)

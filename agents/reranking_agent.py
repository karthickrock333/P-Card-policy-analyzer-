"""
reranking_agent.py
===================
Re-ranks and filters retrieved results based on geographic context,
OPCO entity, holiday/p-card priorities, and region relevance.
"""
import os
import re
from google.adk.agents import Agent
from agentic_code.tools.opco_tools import (
    filter_hv_results, is_holiday_query, is_holiday_file, is_p_card_query,
    prioritize_holiday_results, prioritize_pcard_results, get_opco_entity,
    build_opco_context_note,
)
import logging

logger = logging.getLogger("HD_SKYE_AGENT")




def rerank_and_filter(
    results: list,
    target_region: str,
    search_query: str = "",
    history_text_en: str = "",
    is_followup: bool = False,
) -> dict:
    """
    Simplified re-ranking: No exclusions, just basic sorting and contextual notes.
    """
    if not results:
        return {"filtered_results": [], "opco_context_note": "", "context_text": "No relevant context found."}

    # 1. Sort by rank score if available (e.g. from semantic ranker)
    results.sort(key=lambda x: x.get("rank_score", x.get("distance", 0.0)), reverse=True)
    
    # 2. Limit to top 10
    filtered = results[:10]

    opco_note = build_opco_context_note(filtered)
    ctx = "\n\n".join([f"SOURCE: {r['source']}\nCONTENT: {r['text']}" for r in filtered]) if filtered else "No relevant context found."

    return {"filtered_results": filtered, "opco_context_note": opco_note, "context_text": ctx}


reranking_agent = Agent(
    name="reranking_agent",
    model="gemini-2.0-flash",
    description="Re-ranks and filters retrieval results by region, OPCO, holiday/pcard priority.",
    instruction="""You are the Reranking Agent.
Use rerank_and_filter to post-process retrieved results.
Return the filtered results, OPCO context note, and context text.""",
    tools=[rerank_and_filter],
)

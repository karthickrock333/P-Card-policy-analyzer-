from __future__ import annotations
"""
orchestrator.py
================
Simplified P-Card only Orchestrator with refined Multilingual Support.
Fixes for markdown preservation, translated suggestions, and source visibility.
"""
import os
import time
import logging
import vertexai
from vertexai.generative_models import GenerativeModel

from config import PROJECT_ID, REGION, LLM_MODEL
from agents.caching_agent import (
    get_conversation_history, save_conversation_turn,
)
from agents.retrieval_agent import search_vectors
from agents.translation_agent import translate_response
from agents.query_understanding_agent import (
    detect_and_translate, is_translation_request, identify_explicit_language, translate_text,
    is_small_talk,
)
from agents.post_validation_agent import validate_and_attribute
from agents.observability_agent import log_agent_step

logger = logging.getLogger("HD_SKYE_AGENT")

# NOTE: PCARD_PNG_ONLY_ITEMS list removed.
# New rule: ALWAYS default to PNG-only. Secondary PDFs are added ONLY when
# the PNG chunk text itself contains a (*) or (**) marker.


def _build_prompt(query, context_text, history_text):
    return f"""You are a Procurement Card Policy Expert agent.
Your goal is to provide helpful, human-like answers about P-Card policies. 
The answers should fall into three categories: Non allowable / Allowable / Conditional - requires review
## STEP-BY-STEP REASONING (mandatory internal process before answering):
1. **CATEGORY MATCH**: First, identify which EXACT line item(s) from the P-Card Allowable/Non-Allowable table the user's question maps to. Use the exact wording from the table. If the question does not clearly map to a single category, identify ALL potentially relevant categories (both allowable AND non-allowable).
2. **ALLOWABILITY**: For each matched category, determine if it is Allowable, Not Allowable, or Conditional.
3. **FOOTNOTE CHECK**: Only if the matched category has a (*) or (**) marker, include details from the corresponding footnote policy. NEVER include footnote policy details for categories that don't have the marker.
4. **ANSWER**: Compose the answer based ONLY on the matched categories and their associated rules.

## WRITING STYLE RULES:
- **Tone**: Conversational and helpful, NOT mechanical or legalistic.
- **FORBIDDEN PHRASES**: Do NOT say "is listed as", "specifically listed", "falls under the category of".
- **GOLD STANDARD STYLE**: Instead of "Yes, books are listed as allowed", say "Yes, you can use your P-Card for books."

## FOOTNOTE RULES:
- (*) refers to the Global Employee Gift and Celebration Policy.
- (**) refers to the Third Party, Gifts, Travel and Entertainment Policy.
- NEVER write (*) or (**) symbols in the final answer text.
- ONLY decode footnotes for the SPECIFIC line item(s) that the user asked about. Do NOT apply footnote details from one category to a different category.
- When you use details from a footnote policy, mention the policy name (e.g., "per the Global Employee Gift and Celebration Policy") so the user knows the source.
- If the context documents contain content from the footnote policy, summarize ONLY the rules relevant to the user's specific question — do NOT dump every rule from the policy.

## ANTI-HALLUCINATION RULES:
- EVERY fact, dollar amount, rule, or condition in your answer MUST come from the CONTEXT DOCUMENTS below. If a detail is not in the context, DO NOT include it.
- Do NOT blend or combine rules from different gold source line items into one answer unless ALL of them are directly relevant to the user's question.
- If the user's question is ambiguous or spans multiple categories (some allowable, some not), explicitly address EACH relevant category separately. For example: "Gifts are allowable, but decorations and cakes are not."
- Do NOT assume one category's rules apply to another. E.g., "Gifts/Celebrations for Significant Life Events" is about births, weddings, retirements — NOT about team milestones or project celebrations.
- **ABSENCE OF DETAIL IS NOT PERMISSION**: If the policy only mentions a broad category (e.g., "Books") without specifying sub-types, limitations, formats, or conditions, do NOT infer that "there are no limitations" or "all types are included." Instead, state what the policy DOES say and then add: "The policy doesn't provide specific details about [the user's sub-question]. For more specific guidance, please contact CorporateCard@hitachidigital.com."
- NEVER say "no limitations are mentioned" or "there are no restrictions" — the absence of information is NOT the same as no restrictions. Always redirect to CorporateCard@hitachidigital.com for details not explicitly covered in the policy documents.

## NON-ALLOWABLE ITEM RULE:
- If the user's question maps to an item that is "Not Allowable", state clearly that it is not allowed on the P-Card.
- Do NOT mix in details from other allowable categories that are unrelated to the user's question.
- For non-allowable items, briefly mention the correct next step (e.g., contacting CorporateCard@hitachidigital.com) and stop.

## RESPONSE STRUCTURE:
1. **Direct Answer**: Start with a single, clear, conversational sentence giving the bottom line.
2. **Contextual Detail**: Provide 2-3 helpful sentences. Explain conditions and footnotes ONLY for the matched category.
   - **CRITICAL**: Do NOT add any headers like "Short Summary" or "Detailed Summary".
   - **CRITICAL**: Only include detail that is DIRECTLY relevant to the specific item the user asked about.
3. - Use **BULLET POINTS ONLY IF THERE IS A LIST** of items.
   - If there is only one piece of information, display it as a normal paragraph without bullets.
   - One bullet per distinct policy point if listing.
   - Clean the raw text: remove strange markdown markers or redundant symbols.

## SOURCE RULES:
- Your primary reference is `PCard_Allowable_NonAllowable.png` (the P-Card allowable/non-allowable table).
- The CONTEXT DOCUMENTS may also contain content from secondary policies. Use them ONLY when the matched category has the corresponding footnote marker.
- DO NOT use internal knowledge and DO NOT make up any policies by yourself.
- If no clear match is found in "CONTEXT DOCUMENTS", respond ONLY with: "There is currently no clear answer available based on the information in the P-Card policies. For further clarification or investigation, please contact CorporateCard@hitachidigital.com."
{history_text}
## CONTEXT DOCUMENTS (POLICY CORPUS):
{context_text}
## USER QUESTION:
{query}
## YOUR ANSWER (v2.3 Conversational Mode):
"""


def _generate_followup_suggestions(query: str, answer: str, context: str) -> list:
    """Generate 3 follow-up question suggestions."""
    try:
        model = GenerativeModel(LLM_MODEL)
        prompt = f"""Suggest 3 concise follow-up questions a user might ask after this P-Card Q&A.
Output a raw JSON array of 3 strings only. No markdown, no explanation.
Question: {query}
Answer: {answer}
Context excerpt: {context[:2000]}"""
        import json, re
        text = model.generate_content(prompt).text.strip()
        text = re.sub(r"```(?:json)?", "", text).replace("```", "").strip()
        questions = json.loads(text)
        if isinstance(questions, list):
            return [str(q) for q in questions[:3]]
        return []
    except Exception as e:
        logger.error(f"[orchestrator] Suggestion generation error: {e}")
        return []


def _filter_context_strictly(query: str, results: list) -> list:
    """
    New strict source rule:

    1. Separate PNG gold-source chunks from all other chunks.
    2. If NO PNG chunks are found → return [] (triggers fallback email message).
    3. Inspect the text of PNG chunks for (*) / (**) markers:
       - (*) present  → also include Global Employee Gift and Celebration Policy PDF.
       - (**) present → also include Third Party Gifts Travel and Entertainment Policy PDF.
    4. In all other cases → return PNG chunks ONLY.

    This ensures no other document (e.g. Global Corporate Card Program Policy)
    is ever included unless explicitly required by a footnote in the PNG.
    """
    gold_source_names = ["PCard_Allowable_NonAllowable.png", "pcard_gold_source.md"]

    # Separate PNG chunks from everything else
    png_chunks   = [r for r in results if any(n in r.get("source", "") for n in gold_source_names)]
    other_chunks = [r for r in results if not any(n in r.get("source", "") for n in gold_source_names)]

    # ── Rule 2: No PNG content found → signal no-match (empty list) ──────────
    if not png_chunks:
        logger.info(f"[orchestrator] Strict Rule: No PNG chunks found for query. Triggering fallback.")
        return []  # Caller will handle the fallback email message

    # ── Rule 3: Inspect PNG text for footnote markers ─────────────────────────
    import re
    combined_png_text = " ".join(r.get("text", "") for r in png_chunks)
    # Use regex: (**) must be checked before (*) to avoid substring false-positive.
    # (*) should ONLY match a lone single star — NOT inside (**).
    needs_3p_policy   = bool(re.search(r'\(\*\*\)', combined_png_text))          # double star
    needs_gift_policy = bool(re.search(r'\(\*\)(?!\*)', combined_png_text))      # single star only

    GIFT_PDF  = "Global Employee Gift and Celebration Policy v.2.1.pdf"
    THIRD_PDF = "Third Party Gifts Travel and Entertainment Policy.pdf"

    extra_chunks = []
    if needs_gift_policy:
        extra_chunks += [r for r in other_chunks if GIFT_PDF  in r.get("source", "")]
        logger.info(f"[orchestrator] Strict Rule: (*) found → including '{GIFT_PDF}'")
    if needs_3p_policy:
        extra_chunks += [r for r in other_chunks if THIRD_PDF in r.get("source", "")]
        logger.info(f"[orchestrator] Strict Rule: (**) found → including '{THIRD_PDF}'")

    filtered = png_chunks + extra_chunks
    logger.info(
        f"[orchestrator] Strict Rule: PNG={len(png_chunks)}, "
        f"(*){needs_gift_policy}, (**){needs_3p_policy}, extra={len(extra_chunks)}"
    )
    return filtered


def process_query(
    question: str,
    session_id: str = "default",
    teams_metadata: dict = None,
    data_scope: str = "regional",
) -> dict:
    """The main P-Card agent entry point with full multilingual pipeline."""
    vertexai.init(project=PROJECT_ID, location=REGION)
    pipeline_start = time.time()
    log_agent_step("orchestrator", "START", f"Q: {question[:50]}... | Session: {session_id}")

    # ── STEP 1: Multilingual Detection & Translation ──────────────────
    logger.info("HD SKYE Orchestrator: v2.1 STRICT-ONLY mode active")
    tr_info = detect_and_translate(question)
    question_en = tr_info["translated_text"]
    user_lang = tr_info["original_language_code"]
    log_agent_step("translation_agent", f"Detected language: {user_lang}")

    # ── STEP 2: Context Retrieval (Policy Corpus) ─────────────────────
    log_agent_step("caching_agent", "Retrieving conversation history")
    hist_data = get_conversation_history(session_id)
    history_text_en = hist_data.get("history_text_en", "")

    # Check for explicit language override (e.g., "explain in Tamil")
    explicit_lang = identify_explicit_language(question)
    final_target_lang = explicit_lang if explicit_lang else user_lang

    # ── STEP 2.1: Greeting / Small-talk Detection ────────────────────
    if is_small_talk(question_en):
        log_agent_step("orchestrator", "Greeting detected — returning friendly response")
        greeting_msg = (
            "Hello! How can I assist you today? I'm SKYE, your P-Card policy companion. "
            "Feel free to ask me anything about P-Card allowable or non-allowable purchases."
        )
        if final_target_lang != "en":
            greeting_msg = translate_text(greeting_msg, final_target_lang) or greeting_msg
        return {
            "answer": greeting_msg,
            "sources": [],
            "source_links": {},
            "suggested_questions": [],
            "show_feedback_prompt": False,
        }

    # ── STEP 3: Handle Translation-Only / Explanation Requests ────────
    _is_trans = is_translation_request(question)
    if _is_trans and history_text_en:
        log_agent_step("orchestrator", "Detected translation/explanation request for history")
        parts = history_text_en.split("Assistant:")
        last_answer = parts[-1].split("User:")[0].strip() if len(parts) > 1 else ""
        if last_answer:
            final_translated = translate_response(last_answer, final_target_lang)
            # Also retrieve and translate previous suggestions from cache
            trans_suggestions = []
            hist_turns = hist_data.get("history", [])
            if hist_turns:
                prev_suggestions = hist_turns[0].get("suggested_questions", [])
                if prev_suggestions and final_target_lang != "en":
                    trans_suggestions = [translate_text(q, final_target_lang) for q in prev_suggestions]
                elif prev_suggestions:
                    trans_suggestions = prev_suggestions
            return {
                "answer": final_translated,
                "sources": [],
                "source_links": {},
                "suggested_questions": trans_suggestions,
                "show_feedback_prompt": False
            }

    # Search the vector index (always in English for accuracy)
    log_agent_step("retrieval_agent", f"Searching: {question_en[:80]}...")
    raw_results = search_vectors(question_en, top_k=50)

    if not raw_results:
        no_info_msg = (
            "There is currently no clear answer available based on the information in the P-Card policies. "
            "For further clarification or investigation, please contact CorporateCard@hitachidigital.com."
        )
        final_answer = no_info_msg
        if final_target_lang != "en":
            final_answer = translate_text(no_info_msg, final_target_lang) or no_info_msg
            
        return {
            "answer": final_answer,
            "sources": [], "source_links": {}, "suggested_questions": [], "show_feedback_prompt": False
        }

    # ── STEP 4: Reranking & Context Construction ───────────────────────
    # Sort by distance ASCENDING (lower = better)
    raw_results.sort(key=lambda x: x.get("distance", 1.0))
    
    # BOOST: Explicitly prioritize the P-Card Allowable/Non-Allowable PNG and Gold Source
    # Move PNG/Gold Source chunks to the front and ensure they are within the context window
    gold_source_names = ["PCard_Allowable_NonAllowable.png", "pcard_gold_source.md"]
    png_results = [r for r in raw_results if any(name in r.get("source", "") for name in gold_source_names)]
    other_results = [r for r in raw_results if not any(name in r.get("source", "") for name in gold_source_names)]
    
    # Take top 30 to ensure sufficient context for both PNG and support PDFs
    top_results = png_results + other_results[:30]
    # Deduplicate just in case
    seen_ids = set()
    deduped_results = []
    for r in top_results:
        if r["id"] not in seen_ids:
            deduped_results.append(r)
            seen_ids.add(r["id"])
    top_results = deduped_results[:35]

    # ── STEP 4.1: Strict Context Filtering ───────────────────────────
    top_results = _filter_context_strictly(question_en, top_results)

    # If filtering returned empty list, the item was not found in the PNG.
    # Return the standard fallback message immediately — no LLM call needed.
    if not top_results:
        no_match_msg = (
            "There is currently no clear answer available based on the information in the P-Card policies. "
            "For further clarification or investigation, please contact CorporateCard@hitachidigital.com."
        )
        final_msg = no_match_msg
        if final_target_lang != "en":
            final_msg = translate_text(no_match_msg, final_target_lang) or no_match_msg
        log_agent_step("orchestrator", "No PNG match — returning fallback message")
        return {
            "answer": final_msg,
            "sources": [], "source_links": {}, "suggested_questions": [], "show_feedback_prompt": False
        }

    context_text = "\n\n".join([f"SOURCE: {r['source']}\nCONTENT: {r['text']}" for r in top_results])
    
    # DEBUG: Log unique sources being sent to the LLM
    final_context_sources = sorted(list(set(os.path.basename(r['source']) for r in top_results)))
    logger.info(f"[orchestrator] Final context window sources: {final_context_sources}")
    log_agent_step("reranking_agent", f"Sent to LLM: {final_context_sources}")

    # ── STEP 5: Generate Answer in English ────────────────────────────
    log_agent_step("generation_agent", "Generating answer in English")
    prompt = _build_prompt(question_en, context_text, history_text_en)
    model = GenerativeModel(LLM_MODEL)
    answer_en = model.generate_content(prompt).text.strip()

    # ── STEP 5.1: Strip (*) / (**) markers the LLM may have included ──
    import re as _re
    answer_en = _re.sub(r'\s*\(\*{1,2}\)', '', answer_en)

    # ── STEP 6: Post-validation & Suggestions ─────────────────────────
    log_agent_step("post_validation_agent", "Validating and attributing sources")
    validation = validate_and_attribute(answer_en, top_results)
    final_sources = validation["final_sources"]
    is_no_info = validation["is_no_info"]
    if is_no_info:
        final_sources = []
    
    show_feedback = bool(final_sources and not is_no_info)
    suggested_questions_en = []
    if show_feedback:
        suggested_questions_en = _generate_followup_suggestions(question_en, answer_en, context_text)

    # ── STEP 7: Translate Back to User Language ───────────────────────
    final_answer = answer_en
    final_suggested = suggested_questions_en
    
    if final_target_lang != "en":
        log_agent_step("translation_agent", f"Translating final response back to {final_target_lang}...")
        # 1. Translate the main answer (Preserving Markdown)
        try:
            final_answer = translate_response(answer_en, final_target_lang)
        except Exception as e:
            logger.error(f"[orchestrator] Answer translation failed: {e}")

        # 2. Translate the suggested questions (independent of answer translation)
        if suggested_questions_en:
            try:
                final_suggested = [translate_text(q, final_target_lang) for q in suggested_questions_en]
            except Exception as e:
                logger.error(f"[orchestrator] Suggestion translation failed: {e}")

    # ── STEP 8: Save to Cache & Return ─────────────────────────────────
    log_agent_step("caching_agent", "Saving conversation turn")
    source_links = {s: f"/documents/{os.path.basename(s)}" for s in final_sources}
    save_conversation_turn(
        session_id=session_id,
        user_query=question_en,
        user_original=question,
        answer=final_answer,
        answer_en=answer_en,
        sources=final_sources,
        source_links=source_links,
        suggested_questions=final_suggested,
        show_feedback_prompt=show_feedback,
    )

    total_time = time.time() - pipeline_start
    log_agent_step("orchestrator", "COMPLETE", f"Total: {total_time:.2f}s | Sources: {len(final_sources)}")

    return {
        "answer": final_answer,
        "sources": final_sources,
        "source_links": source_links,
        "suggested_questions": final_suggested,
        "show_feedback_prompt": show_feedback,
    }

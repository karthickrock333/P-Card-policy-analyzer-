from __future__ import annotations
"""
orchestrator.py
================
P-Card Orchestrator with Parallel & Async Execution Patterns.
Uses ThreadPoolExecutor to run independent agents in parallel phases.
"""
import os
import re
import json
import time
import logging
import vertexai
from concurrent.futures import ThreadPoolExecutor
from vertexai.generative_models import GenerativeModel

from config import PROJECT_ID, REGION, LLM_MODEL, TENANT
from tools.cache_tools import cache as redis_cache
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
## WRITING STYLE RULES:
- **Tone**: Conversational and helpful, NOT mechanical or legalistic.
- **FORBIDDEN PHRASES**: Do NOT say "is listed as", "specifically listed", "falls under the category of".
- **GOLD STANDARD STYLE**: Instead of "Yes, books are listed as allowed", say "Yes, you can use your P-Card for books."
- **Footnote Decoding**: When the source data contains (*) or (**) markers, decode them into plain English. Do NOT include the (*) or (**) symbols in your answer.
  - (*) refers to the Global Employee Gift and Celebration Policy.
  - (**) refers to the Third Party, Gifts, Travel and Entertainment Policy.
  - NEVER write (*) or (**) in the final answer text.
  - CRITICAL: Do NOT just say "must comply with [Policy Name]" and stop. If the context documents contain content from that policy, you MUST summarize the key relevant rules, limits, or conditions from it. For example, mention spending limits, approval requirements, eligible occasions, or any restrictions. The user should get a complete answer without needing to look up the policy themselves.
## RESPONSE STRUCTURE:
1. **Direct Answer**: Start with a single, clear, conversational sentence giving the bottom line.
2. **Contextual Detail**: Provide 2-3 helpful sentences. Explain conditions and footnotes here.
   - **CRITICAL**: Do NOT add any headers like "Short Summary" or "Detailed Summary" for these parts.
3. - Use **BULLET POINTS ONLY IF THERE IS A LIST** of items.
   - If there is only one piece of information, display it as a normal paragraph without bullets.
   - One bullet per distinct policy point if listing.
   - Clean the raw text: remove strange markdown markers or redundant symbols.
## SOURCE RULES:
- Your primary reference is `PCard_Allowable_NonAllowable.png` (the P-Card allowable/non-allowable table).
- The CONTEXT DOCUMENTS may also contain content from secondary policies like the Global Employee Gift and Celebration Policy or Third Party, Gifts, Travel and Entertainment Policy. If these are present in the context, you MUST use them to provide specific details (limits, rules, conditions, eligible occasions, etc.) — do NOT just name-drop the policy.
- NEVER say "which has specific guidelines" or "please refer to the policy" — instead, extract and present those guidelines from the context.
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


# ─── Pattern 8: Agent Timing & Profiling ─────────────────────────────────────

def _print_agent_timings(agent_timings: dict, total_time: float):
    """Print a structured timing summary showing parallelization savings."""
    print("\n" + "═" * 75)
    print("              PARALLEL AGENT EXECUTION SUMMARY")
    print("═" * 75)
    for name, elapsed in agent_timings.items():
        marker = "  ⚡" if "PARALLEL" in name else "    "
        print(f"{marker} {name:<50} {elapsed:.3f}s")
    print("─" * 75)
    sum_individual = sum(
        v for k, v in agent_timings.items()
        if "PARALLEL" not in k and "PHASE" not in k
    )
    print(f"  Sum of all agents (if sequential): {sum_individual:.3f}s")
    print(f"  Actual wall time (with parallel):  {total_time:.3f}s")
    if total_time > 0:
        saved = sum_individual - total_time
        factor = sum_individual / total_time if total_time > 0 else 1.0
        print(f"  Time saved by parallelization:     {saved:.3f}s")
        print(f"  Speedup factor:                    {factor:.2f}x")
    print("═" * 75 + "\n")


def process_query(
    question: str,
    session_id: str = "default",
    teams_metadata: dict = None,
    data_scope: str = "regional",
) -> dict:
    """P-Card pipeline with parallel agent execution (Pattern 1, 3, 6, 8)."""
    vertexai.init(project=PROJECT_ID, location=REGION)
    pipeline_start = time.time()
    agent_timings = {}
    log_agent_step("orchestrator", "START", f"Q: {question[:50]}... | Session: {session_id}")
    logger.info("HD SKYE Orchestrator: v3.0 PARALLEL mode active")

    pool = ThreadPoolExecutor(max_workers=4)

    # ═══ PHASE 1 — Parallel: Translation ‖ History ‖ Explicit Language ════
    #   All 3 are independent — fire them simultaneously at t=0
    _p1 = time.time()

    def _detect_translate():
        t = time.time()
        r = detect_and_translate(question)
        return r, time.time() - t

    def _fetch_history():
        t = time.time()
        r = get_conversation_history(session_id)
        return r, time.time() - t

    def _identify_lang():
        t = time.time()
        r = identify_explicit_language(question)
        return r, time.time() - t

    fut_translate = pool.submit(_detect_translate)
    fut_history = pool.submit(_fetch_history)
    fut_explicit_lang = pool.submit(_identify_lang)

    # Wait for translation first (everything else needs question_en)
    tr_info, t_translate = fut_translate.result()
    agent_timings["detect_and_translate"] = t_translate
    question_en = tr_info["translated_text"]
    user_lang = tr_info["original_language_code"]
    log_agent_step("translation_agent", f"Detected language: {user_lang}")

    # Greeting check (instant — regex-based, no wait needed)
    if is_small_talk(question_en):
        explicit_lang, t_lang = fut_explicit_lang.result()
        agent_timings["identify_explicit_language"] = t_lang
        final_target_lang = explicit_lang if explicit_lang else user_lang
        log_agent_step("orchestrator", "Greeting detected — returning friendly response")
        greeting_msg = (
            "Hello! How can I assist you today? I'm SKYE, your P-Card policy companion. "
            "Feel free to ask me anything about P-Card allowable or non-allowable purchases."
        )
        if final_target_lang != "en":
            greeting_msg = translate_text(greeting_msg, final_target_lang) or greeting_msg
        pool.shutdown(wait=False)
        _print_agent_timings(agent_timings, time.time() - pipeline_start)
        return {
            "answer": greeting_msg, "sources": [], "source_links": {},
            "suggested_questions": [], "show_feedback_prompt": False,
        }

    # ═══ PHASE 2 — Speculative Retrieval ‖ Translation-Request Check ═════
    #   Pattern 3: Start vector search NOW with raw question_en, while
    #   we check if this is a translation request (LLM call ~2s).
    #   This overlaps the slow vector search with the LLM check.
    _p2 = time.time()

    def _speculative_retrieval():
        t = time.time()
        r = search_vectors(question_en, top_k=50)
        return r, time.time() - t

    def _check_translation_req():
        t = time.time()
        r = is_translation_request(question)
        return r, time.time() - t

    fut_retrieval = pool.submit(_speculative_retrieval)
    fut_is_trans = pool.submit(_check_translation_req)

    # Collect Phase 1 remaining results (should already be done)
    hist_data, t_history = fut_history.result()
    agent_timings["get_conversation_history"] = t_history
    history_text_en = hist_data.get("history_text_en", "")

    explicit_lang, t_lang = fut_explicit_lang.result()
    agent_timings["identify_explicit_language"] = t_lang
    final_target_lang = explicit_lang if explicit_lang else user_lang

    agent_timings["PARALLEL_PHASE1 (translate ‖ history ‖ lang)"] = time.time() - _p1

    # ── Pattern 6: Answer-level cache check ───────────────────────────
    answer_cache_key = f"answer_cache:{question_en.strip().lower()}"
    cached_answer = redis_cache.get(answer_cache_key)
    if cached_answer:
        log_agent_step("orchestrator", "CACHE HIT — returning cached answer")
        pool.shutdown(wait=False)
        _print_agent_timings(agent_timings, time.time() - pipeline_start)
        return cached_answer

    # Collect translation-request check
    _is_trans, t_trans_check = fut_is_trans.result()
    agent_timings["is_translation_request"] = t_trans_check

    if _is_trans and history_text_en:
        log_agent_step("orchestrator", "Detected translation/explanation request for history")
        parts = history_text_en.split("Assistant:")
        last_answer = parts[-1].split("User:")[0].strip() if len(parts) > 1 else ""
        if last_answer:
            final_translated = translate_response(last_answer, final_target_lang)
            trans_suggestions = []
            hist_turns = hist_data.get("history", [])
            if hist_turns:
                prev_suggestions = hist_turns[0].get("suggested_questions", [])
                if prev_suggestions and final_target_lang != "en":
                    trans_suggestions = [translate_text(q, final_target_lang) for q in prev_suggestions]
                elif prev_suggestions:
                    trans_suggestions = prev_suggestions
            pool.shutdown(wait=False)
            _print_agent_timings(agent_timings, time.time() - pipeline_start)
            return {
                "answer": final_translated, "sources": [], "source_links": {},
                "suggested_questions": trans_suggestions, "show_feedback_prompt": False,
            }

    # ═══ PHASE 3 — Collect Speculative Retrieval Results ═════════════════
    log_agent_step("retrieval_agent", f"Searching: {question_en[:80]}...")
    raw_results, t_retrieval = fut_retrieval.result()
    agent_timings["retrieval_agent (speculative)"] = t_retrieval
    agent_timings["PARALLEL_PHASE2 (retrieval ‖ trans_check)"] = time.time() - _p2

    if not raw_results:
        no_info_msg = (
            "There is currently no clear answer available based on the information in the P-Card policies. "
            "For further clarification or investigation, please contact CorporateCard@hitachidigital.com."
        )
        final_answer = no_info_msg
        if final_target_lang != "en":
            final_answer = translate_text(no_info_msg, final_target_lang) or no_info_msg
        pool.shutdown(wait=False)
        _print_agent_timings(agent_timings, time.time() - pipeline_start)
        return {
            "answer": final_answer,
            "sources": [], "source_links": {}, "suggested_questions": [], "show_feedback_prompt": False,
        }

    # ═══ STEP 4 — Reranking & Context Construction (Sequential) ══════════
    raw_results.sort(key=lambda x: x.get("distance", 1.0))


    gold_source_names = ["PCard_Allowable_NonAllowable.png", "pcard_gold_source.md"]
    png_results = [r for r in raw_results if any(name in r.get("source", "") for name in gold_source_names)]
    other_results = [r for r in raw_results if not any(name in r.get("source", "") for name in gold_source_names)]

    top_results = png_results + other_results[:30]
    seen_ids = set()
    deduped_results = []
    for r in top_results:
        if r["id"] not in seen_ids:
            deduped_results.append(r)
            seen_ids.add(r["id"])
    top_results = deduped_results[:35]

    # ── Strict Context Filtering ──────────────────────────────────────
    top_results = _filter_context_strictly(question_en, top_results)

    if not top_results:
        no_match_msg = (
            "There is currently no clear answer available based on the information in the P-Card policies. "
            "For further clarification or investigation, please contact CorporateCard@hitachidigital.com."
        )
        final_msg = no_match_msg
        if final_target_lang != "en":
            final_msg = translate_text(no_match_msg, final_target_lang) or no_match_msg
        log_agent_step("orchestrator", "No PNG match — returning fallback message")
        pool.shutdown(wait=False)
        _print_agent_timings(agent_timings, time.time() - pipeline_start)
        return {
            "answer": final_msg,
            "sources": [], "source_links": {}, "suggested_questions": [], "show_feedback_prompt": False,
        }

    context_text = "\n\n".join([f"SOURCE: {r['source']}\nCONTENT: {r['text']}" for r in top_results])

    final_context_sources = sorted(list(set(os.path.basename(r['source']) for r in top_results)))
    logger.info(f"[orchestrator] Final context window sources: {final_context_sources}")
    log_agent_step("reranking_agent", f"Sent to LLM: {final_context_sources}")

    # ═══ STEP 5 — Generate Answer in English (Sequential — needs context) ═
    log_agent_step("generation_agent", "Generating answer in English")
    _t_gen = time.time()
    prompt = _build_prompt(question_en, context_text, history_text_en)
    model = GenerativeModel(LLM_MODEL)
    answer_en = model.generate_content(prompt).text.strip()
    answer_en = re.sub(r'\s*\(\*{1,2}\)', '', answer_en)
    agent_timings["generation_agent"] = time.time() - _t_gen

    # ═══ PHASE POST — Parallel: Validation ‖ Translation ‖ Suggestions ═══
    #   All 3 are independent — they only need answer_en and top_results.
    _p_post = time.time()

    def _post_validate():
        t = time.time()
        r = validate_and_attribute(answer_en, top_results)
        return r, time.time() - t

    def _post_translate():
        t = time.time()
        try:
            r = translate_response(answer_en, final_target_lang)
        except Exception as e:
            logger.error(f"[orchestrator] Answer translation failed: {e}")
            r = answer_en
        return r, time.time() - t

    def _post_suggestions():
        t = time.time()
        r = _generate_followup_suggestions(question_en, answer_en, context_text)
        return r, time.time() - t

    log_agent_step("post_validation_agent", "Validating and attributing sources")
    with ThreadPoolExecutor(max_workers=3) as post_pool:
        fut_validate = post_pool.submit(_post_validate)
        fut_suggestions = post_pool.submit(_post_suggestions)
        fut_trans_answer = post_pool.submit(_post_translate) if final_target_lang != "en" else None

        validation, t_validate = fut_validate.result()
        agent_timings["post_validation_agent"] = t_validate

        suggested_questions_en, t_suggest = fut_suggestions.result()
        agent_timings["followup_suggestions"] = t_suggest

        if fut_trans_answer:
            final_answer, t_trans_answer = fut_trans_answer.result()
            agent_timings["translate_response"] = t_trans_answer
        else:
            final_answer = answer_en

    final_sources = validation["final_sources"]
    is_no_info = validation["is_no_info"]
    if is_no_info:
        final_sources = []

    show_feedback = bool(final_sources and not is_no_info)
    if not show_feedback:
        suggested_questions_en = []

    # Translate suggestions if needed
    final_suggested = suggested_questions_en
    if final_target_lang != "en" and suggested_questions_en:
        try:
            final_suggested = [translate_text(q, final_target_lang) for q in suggested_questions_en]
        except Exception as e:
            logger.error(f"[orchestrator] Suggestion translation failed: {e}")

    agent_timings["PARALLEL_PHASE_POST (validate ‖ translate ‖ suggest)"] = time.time() - _p_post

    # ═══ STEP 8 — Save to Cache & Return ═════════════════════════════════
    log_agent_step("caching_agent", "Saving conversation turn")
    source_links = {s: f"/documents/{os.path.basename(s)}" for s in final_sources}
    result = {
        "answer": final_answer,
        "sources": final_sources,
        "source_links": source_links,
        "suggested_questions": final_suggested,
        "show_feedback_prompt": show_feedback,
    }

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

    # Pattern 6: Cache full answer for 3 hours
    redis_cache.set(answer_cache_key, result, ttl=10800)

    pool.shutdown(wait=False)
    total_time = time.time() - pipeline_start
    agent_timings["save_conversation_turn"] = 0.001  # Near-instant Redis write
    _print_agent_timings(agent_timings, total_time)
    log_agent_step("orchestrator", "COMPLETE", f"Total: {total_time:.2f}s | Sources: {len(final_sources)}")

    return result

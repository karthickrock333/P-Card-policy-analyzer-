"""
query_understanding_agent.py
=============================
Analyses the raw user query to produce a structured understanding:
  - Detects language, translates to English
  - Identifies if it is a greeting / small-talk
  - Detects follow-up questions
  - Classifies intent (concise vs detailed)
  - Detects explicit language requests ("answer in Tamil")
  - Detects translation-only requests
  - Expands abbreviations for better retrieval
  - Rewrites follow-up queries into standalone form
  - Extracts geographic context (target region)
  - Detects mentioned employee names (for manager queries)
"""
import re
from google.adk.agents import Agent
from vertexai.generative_models import GenerativeModel
from google.cloud import translate_v2 as translate
from config import LLM_MODEL
import logging

logger = logging.getLogger("HD_SKYE_AGENT")
_translate_client = None


def _get_translate_client():
    global _translate_client
    if _translate_client is None:
        _translate_client = translate.Client()
    return _translate_client


# ─── Language Detection & Translation ────────────────────────────────────────

def detect_and_translate(text: str) -> dict:
    """Detect language and translate to English if needed."""
    try:
        client = _get_translate_client()
        detection = client.detect_language(text)
        lang_code = detection["language"]
        if lang_code != "en":
            translation = client.translate(text, target_language="en")
            translated = translation["translatedText"]
            has_foreign = any(ord(c) > 0x024F for c in text)
            if has_foreign:
                return {"translated_text": translated, "original_language_code": lang_code, "is_translated": True}
            has_latin = bool(re.search(r"[a-zA-Z]", text))
            if not has_latin:
                return {"translated_text": translated, "original_language_code": lang_code, "is_translated": True}
            eng_words = {"abot", "what", "about", "how", "when", "where", "why", "who", "the", "for", "this", "that"}
            tokens = set(re.findall(r"\b\w+\b", text.lower()))
            if tokens.intersection(eng_words):
                return {"translated_text": text, "original_language_code": "en", "is_translated": False}
            clean_orig = re.sub(r"[^a-zA-Z]", "", text).lower()
            clean_trans = re.sub(r"[^a-zA-Z]", "", translated).lower()
            if len(text) > 0 and len(clean_orig) / len(text) > 0.5:
                if clean_orig in clean_trans or clean_trans in clean_orig:
                    return {"translated_text": text, "original_language_code": "en", "is_translated": False}
            return {"translated_text": translated, "original_language_code": lang_code, "is_translated": True}
        return {"translated_text": text, "original_language_code": "en", "is_translated": False}
    except Exception:
        return {"translated_text": text, "original_language_code": "en", "is_translated": False}


def translate_text(text: str, target_language: str) -> str:
    try:
        import html as _html
        result = _get_translate_client().translate(
            text, target_language=target_language, format_="text"
        )["translatedText"]
        return _html.unescape(result)
    except Exception as e:
        logger.error(f"[query_understanding] translate_text failed: {e}")
        return text


def identify_explicit_language(text: str) -> str | None:
    """Detect if user explicitly requested a specific response language."""
    try:
        model = GenerativeModel(LLM_MODEL)
        prompt = f"""Analyze: "{text}"
Does the user explicitly ask to receive an answer in a specific language?
If yes return the 2-letter ISO code. If no return "None". Only return code or None."""
        result = model.generate_content(prompt).text.strip().lower()
        lang_map = {
            "english": "en", "tamil": "ta", "hindi": "hi", "japanese": "ja", "telugu": "te",
            "kannada": "kn", "malayalam": "ml", "marathi": "mr", "bengali": "bn", "german": "de",
            "french": "fr", "spanish": "es", "chinese": "zh", "korean": "ko", "thai": "th", "vietnamese": "vi",
        }
        clean = re.sub(r"[^a-z]", "", result)
        if clean in lang_map:
            return lang_map[clean]
        if clean == "none" or len(clean) > 2:
            for name, code in lang_map.items():
                if name in clean:
                    return code
            return None
        return clean if len(clean) == 2 else None
    except Exception:
        return None


def is_translation_request(text: str) -> bool:
    try:
        model = GenerativeModel(LLM_MODEL)
        prompt = f"""Analyze: "{text}"
Is the user primarily asking to TRANSLATE a previous response into another language?
Return "True" or "False"."""
        return "true" in model.generate_content(prompt).text.strip().lower()
    except Exception:
        return False


# ─── Query Analysis ──────────────────────────────────────────────────────────

def is_small_talk(query: str) -> bool:
    greetings = [r"\bhi\b", r"\bhello\b", r"\bhey\b", r"\bhow are you\b", r"\bgood morning\b",
                 r"\bgood afternoon\b", r"\bgood evening\b", r"\bwhat can you do\b", r"\bwho are you\b"]
    q = re.sub(r"[?.!,]", "", query.lower().strip())
    return any(re.search(p, q) for p in greetings)


EXPANSIONS = {
    "p-card": "Corporate Card Program Policy eligible authorized cardholder pcard",
    "pcard": "Corporate Card Program Policy eligible authorized cardholder pcard",
    "wfh": "work from home remote work", "pto": "paid time off vacation leave",
    "ooo": "out of office", "fmla": "family medical leave act",
    "holiday": "vacation leave pto",
    "t&e": "travel and expense reimbursement business travel policy",
    "travel expense": "travel and expense reimbursement business travel policy",
    "reimbursement": "travel and expense reimbursement business travel policy",
    "travel": "travel and expense business travel reimbursement",
    "eligible": "eligibility criteria authorized requirements entitlement policy",
}


def expand_query(query: str) -> str:
    q = query.lower()
    for abbr, expansion in EXPANSIONS.items():
        if abbr in q:
            return f"{query} {expansion}"
    return query


def is_followup_question(query: str, history_text: str) -> bool:
    if not history_text:
        return False
    try:
        model = GenerativeModel(LLM_MODEL)
        prompt = f"""Analyze conversation history and new query.
Return 'True' if query depends on history context, else 'False'.
History: {history_text}
Query: {query}
Is Follow-up (True/False):"""
        return "true" in model.generate_content(prompt).text.strip().lower()
    except Exception:
        return any(w in query.lower() for w in ["it", "that", "this", "these", "summarize", "more", "about"])


def classify_intent(query: str, history_text: str) -> str:
    try:
        model = GenerativeModel(LLM_MODEL)
        prompt = f"""Classify response style for query.
Return 'concise' if user wants brief, else 'detailed'.
History: {history_text}
Query: {query}
Response Style:"""
        intent = model.generate_content(prompt).text.strip().lower()
        if "concise" in intent and not any(f in query.lower() for f in ["what about", "and for", "how about"]):
            return "concise"
        return "detailed"
    except Exception:
        return "detailed"


def rewrite_query(query: str, history_text: str, home_loc: str = "Global") -> str:
    try:
        model = GenerativeModel(LLM_MODEL)
        prompt = f"""Rewrite this follow-up query into a standalone search query.
Do NOT add country names unless in the new query. Home location: {home_loc}.
History: {history_text}
New Query: {query}
Rewritten:"""
        rewritten = model.generate_content(prompt).text.strip()
        return re.sub(r'^["\']|["\']$', "", rewritten)
    except Exception:
        return query


def extract_geographic_context(query: str, history_text: str = "", teams_metadata: dict = None) -> str:
    try:
        model = GenerativeModel(LLM_MODEL)
        prompt = f"""Identify the country/region the user is asking about.
Return ONLY the name or "Global".
Query: {query}
Country:"""
        return model.generate_content(prompt).text.strip().replace('"', '').replace("'", "")
    except Exception:
        return "Global"


def detect_mentioned_employee(query: str) -> str | None:
    try:
        model = GenerativeModel(LLM_MODEL)
        prompt = f"""Extract the name of a specific employee mentioned in the query.
If no person is named return NONE. Return ONLY name or NONE.
Query: {query}
Employee Name:"""
        result = model.generate_content(prompt).text.strip().strip("\"'")
        if result.upper() == "NONE" or not result or len(result.split()) > 4:
            return None
        return result
    except Exception:
        return None


# ─── ADK Tool: full query understanding pipeline ────────────────────────────

def understand_query(
    question: str,
    history_text: str = "",
    history_text_en: str = "",
    home_location: str = "Global",
    teams_metadata: dict = None,
) -> dict:
    """
    Full query understanding pipeline.
    Returns a structured dict with all analysis results.
    """
    # 1. Translation request check
    _is_translation_req = is_translation_request(question)

    # 2. Language detection & translation
    tr = detect_and_translate(question)
    query_en = tr["translated_text"]
    orig_lang = tr["original_language_code"]

    # 3. Explicit language override
    explicit_lang = identify_explicit_language(question)
    lang_code = explicit_lang if explicit_lang else orig_lang

    # 4. Small talk detection
    _is_greeting = is_small_talk(query_en)

    # 5. Follow-up detection
    _is_followup = is_followup_question(query_en, history_text_en) if not _is_greeting else False

    # 6. Intent classification
    intent = "detailed"
    if _is_followup or any(w in query_en.lower() for w in ["summary", "short", "brief"]):
        intent = classify_intent(query_en, history_text_en)

    # 7. Query expansion (Removed per user request to stop rewriting questions)
    expanded = query_en

    # 8. Query rewriting for follow-ups
    search_query = expanded
    if _is_followup:
        search_query = rewrite_query(query_en, history_text_en, "Global")

    # 9. Geographic context
    target_region = extract_geographic_context(
        search_query if _is_followup else query_en, history_text_en, teams_metadata
    )
    # Fallback: if global query but user has a home location, use home location
    if target_region.lower() == "global" and home_location.lower() != "global":
        from tools.opco_tools import is_holiday_query
        if is_holiday_query(query_en) or intent == "detailed":
            target_region = home_location

    # 10. Employee mention detection
    mentioned_employee = detect_mentioned_employee(query_en) if not _is_greeting else None

    return {
        "query_en": query_en,
        "original_language_code": orig_lang,
        "response_language_code": lang_code,
        "is_greeting": _is_greeting,
        "is_followup": _is_followup,
        "is_translation_request": _is_translation_req,
        "intent": intent,
        "expanded_query": expanded,
        "search_query": search_query,
        "target_region": target_region,
        "mentioned_employee": mentioned_employee,
    }


# ─── ADK Agent ───────────────────────────────────────────────────────────────

query_understanding_agent = Agent(
    name="query_understanding_agent",
    model="gemini-2.0-flash",
    description="Analyzes raw user queries: translates, detects intent, extracts geography, identifies employees.",
    instruction="""You are the Query Understanding Agent for HD SKYE.
Your job is to analyze user queries and produce structured understanding.
Use the understand_query tool with the question and conversation history.
Return the full result dict.""",
    tools=[understand_query],
)

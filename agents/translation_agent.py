"""
translation_agent.py
=====================
Handles final response translation: converts the internal English answer
to the user's requested language.  Also handles translation-only requests.
"""
from google.adk.agents import Agent
from agentic_code.agents.query_understanding_agent import translate_text, detect_and_translate
import logging

logger = logging.getLogger("HD_SKYE_AGENT")


def translate_response(answer_en: str, target_language_code: str) -> str:
    """Translate the English answer to the target language. Returns as-is if 'en'."""
    if target_language_code == "en":
        return answer_en
    logger.info(f"Translating response to {target_language_code}")
    return translate_text(answer_en, target_language_code)


def handle_translation_request(
    question: str,
    last_answer: str,
    last_sources: list = None,
    last_suggestions: list = None,
) -> dict | None:
    """
    If the user is requesting a translation of the previous response, perform it.
    Returns the translated response dict, or None if not a translation request.
    """
    from agentic_code.agents.query_understanding_agent import (
        is_translation_request,
        identify_explicit_language,
        detect_and_translate as _dat,
    )

    if not is_translation_request(question):
        return None

    target_lang = identify_explicit_language(question)
    if not target_lang:
        tr = _dat(question)
        qlang = tr["original_language_code"]
        if qlang != "en":
            target_lang = qlang
        else:
            lang_names = {
                "english": "en", "tamil": "ta", "hindi": "hi", "japanese": "ja",
                "german": "de", "french": "fr", "spanish": "es", "chinese": "zh",
                "korean": "ko", "thai": "th",
            }
            for name, code in lang_names.items():
                if name in question.lower():
                    target_lang = code
                    break

    if not target_lang or not last_answer:
        return None

    translated = translate_text(last_answer, target_lang)
    translated_suggestions = [translate_text(s, target_lang) for s in (last_suggestions or [])]

    return {
        "answer": translated,
        "sources": last_sources or [],
        "source_links": {},
        "suggested_questions": translated_suggestions,
        "show_feedback_prompt": False,
    }


translation_agent = Agent(
    name="translation_agent",
    model="gemini-2.0-flash",
    description="Translates final responses to the user's language and handles translation-only requests.",
    instruction="""You are the Translation Agent.
Use translate_response to convert English answers to the user's language.
Use handle_translation_request for pure translation requests of previous answers.""",
    tools=[translate_response, handle_translation_request],
)

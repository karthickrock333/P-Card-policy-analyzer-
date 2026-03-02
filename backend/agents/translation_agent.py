"""
TranslationAgent
────────────────
Google ADK agent that wraps Cloud Translate v2.
Detects language, translates to English when needed, preserves language code
so GenerationAgent can respond in the user's original language.
"""
import re
import time
import logging
from dataclasses import dataclass

from google.adk.agents import BaseAgent
from google.adk.agents.invocation_context import InvocationContext
from google.adk.events import Event
from google.cloud import translate_v2 as translate

from backend.agents.observability_agent import observability

logger = logging.getLogger("TranslationAgent")

# English protection words — prevent mis-detecting English as another language
_EN_PROTECTION = {
    'abot', 'what', 'about', 'how', 'when', 'where', 'why', 'who',
    'the', 'for', 'this', 'that', 'is', 'are', 'was', 'were', 'can',
    'will', 'should', 'would', 'have', 'has', 'had', 'does', 'do',
}


@dataclass
class TranslationResult:
    translated_text: str
    original_language_code: str
    is_translated: bool


class TranslationAgent(BaseAgent):
    """
    Detects the language of user input and translates to English.
    Returns the original language code so downstream agents can respond correctly.
    """

    name: str = "TranslationAgent"
    description: str = "Detects and translates non-English queries to English using Cloud Translate."

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._client = translate.Client()

    def detect_and_translate(self, text: str, session_id: str = "") -> TranslationResult:
        t0 = time.time()
        try:
            detection   = self._client.detect_language(text)
            lang_code   = detection["language"]

            if lang_code == "en":
                result = TranslationResult(text, "en", False)
            else:
                translated_text = self._client.translate(text, target_language="en")["translatedText"]

                # ── Heuristic: English content mis-detected ────────────────
                has_latin = bool(re.search(r"[a-zA-Z]", text))

                if not has_latin:
                    # Purely non-Latin → trust translation
                    result = TranslationResult(translated_text, lang_code, True)
                else:
                    tokens = set(re.findall(r"\b\w+\b", text.lower()))
                    if tokens & _EN_PROTECTION:
                        result = TranslationResult(text, "en", False)
                    else:
                        # Fuzzy: translation is essentially the same → English typo
                        clean_orig = re.sub(r"[^a-zA-Z]", "", text).lower()
                        clean_tran = re.sub(r"[^a-zA-Z]", "", translated_text).lower()
                        if clean_orig in clean_tran or clean_tran in clean_orig:
                            result = TranslationResult(text, "en", False)
                        else:
                            result = TranslationResult(translated_text, lang_code, True)

            observability.emit(
                session_id, self.name, "translate",
                (time.time() - t0) * 1000, "ok",
                {"detected_lang": result.original_language_code, "translated": result.is_translated},
            )
            return result

        except Exception as exc:
            logger.error(f"TranslationAgent error: {exc}")
            observability.emit(session_id, self.name, "translate", (time.time()-t0)*1000, "error", {"error": str(exc)})
            return TranslationResult(text, "en", False)

    async def _run_async_impl(self, ctx: InvocationContext):
        # Direct tool-call usage only; no standalone ADK invocation needed
        yield Event(author=self.name, content={"status": "translation_ready"})


# Module-level singleton
translation_agent = TranslationAgent()

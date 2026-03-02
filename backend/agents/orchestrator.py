"""
OrchestratorAgent — HD SKYE Root Agent
────────────────────────────────────────
This is the Google ADK "root_agent" entry-point.

For CHAT queries it orchestrates the full RAG pipeline:
  TranslationAgent → QueryUnderstandingAgent → GuardrailsAgent (input)
  → RetrievalAgent → GenerationAgent → GuardrailsAgent (output)
  → PostValidationAgent → CachingAgent (history) → FeedbackSuggestions

For INGESTION triggers it delegates to IngestionAgent.

ADK loads this module via:
    ADK_AGENT_MODULE=backend.agents.orchestrator
The public symbol must be named `root_agent`.
"""
import time
import logging
from dataclasses import dataclass, field

from google.adk.agents import BaseAgent
from google.adk.agents.invocation_context import InvocationContext
from google.adk.events import Event

# from agents.observability_agent import observability
# from agents.caching_agent import caching_agent
# from agents.translation_agent import translation_agent
# from agents.query_understanding_agent import query_understanding_agent
# from agents.retrieval_agent import retrieval_agent
# from agents.generation_agent import generation_agent
# from agents.post_validation_agent import post_validation_agent
# from agents.guardrails_agent import guardrails_agent, SanitizeAction
# from agents.ingestion_agent import ingestion_agent
# from agents.feedback_agent import feedback_agent

from backend.common.opco_classifier import (
    is_hv_query, filter_hv_results, build_opco_context_note,
)
from backend.agents.observability_agent import observability
from backend.agents.caching_agent import caching_agent
from backend.agents.translation_agent import translation_agent
from backend.agents.query_understanding_agent import query_understanding_agent
from backend.agents.retrieval_agent import retrieval_agent
from backend.agents.generation_agent import generation_agent
from backend.agents.post_validation_agent import post_validation_agent
from backend.agents.guardrails_agent import guardrails_agent, SanitizeAction
from backend.agents.ingestion_agent import ingestion_agent
from backend.agents.feedback_agent import feedback_agent
from backend.agents.access_control_agent import access_control_agent

logger = logging.getLogger("OrchestratorAgent")

_HV_OUT_OF_SCOPE = (
    "I'm sorry, I don't have information about Hitachi Vantara policies. "
    "HD SKYE covers HR policies for **Hitachi Digital (HD)**, "
    "**Hitachi Digital Services (HDS)**, and **GlobalLogic (GL)**. "
    "For Hitachi Vantara–specific queries, please reach out to your "
    "local HR team or Hitachi Vantara's internal HR portal."
)


@dataclass
class ChatResponse:
    answer: str
    sources: list[str]
    source_links: dict
    suggested_questions: list[str]
    session_id: str
    user_country: str | None = None
    is_manager: bool = False
    country_source: str | None = None    # where country was resolved from
    trace: list[dict] = field(default_factory=list)


class OrchestratorAgent(BaseAgent):
    """
    Root Google ADK agent — coordinates all specialized agents.
    """

    name: str = "OrchestratorAgent"
    description: str = (
        "Orchestrates the full HD SKYE RAG pipeline: translation, query "
        "understanding, retrieval, guardrails, generation, and validation."
    )

    # ─────────────────────────────────────────────────────────────────────────
    # CHAT  (query → answer)
    # ─────────────────────────────────────────────────────────────────────────
    def chat(
        self,
        question: str,
        session_id: str = "default",
        email: str | None = None,
        teams_country: str | None = None,
        teams_timezone: str | None = None,
        access_control: bool = True,
    ) -> ChatResponse:
        t0 = time.time()
        logger.info(f"[Orchestrator][{session_id}] Received: {question[:120]}")

        # ── Step 1: Guardrails — sanitize USER INPUT ──────────────────────────
        guard_in = guardrails_agent.sanitize_input(question, session_id=session_id)
        if guard_in.action == SanitizeAction.BLOCK:
            logger.warning(f"[Orchestrator][{session_id}] Input blocked by guardrails: {guard_in.flags}")
            return self._empty_response(guardrails_agent.get_blocked_input_message(), session_id)

        # ── Step 2: Translate ─────────────────────────────────────────────────
        translation = translation_agent.detect_and_translate(question, session_id=session_id)
        query_text  = translation.translated_text
        lang_code   = translation.original_language_code

        # ── Step 3: Hitachi Vantara guard ─────────────────────────────────────
        if is_hv_query(query_text):
            caching_agent.push_history(session_id, query_text, _HV_OUT_OF_SCOPE)
            return ChatResponse(_HV_OUT_OF_SCOPE, [], {}, [], session_id)

        # ── Step 4: Retrieve conversation history ─────────────────────────────
        history_text = caching_agent.format_history_text(session_id)

        # ── Step 5: Query understanding ───────────────────────────────────────
        qa = query_understanding_agent.analyze(query_text, history_text, session_id=session_id)

        # ── Step 5b: Resolve access control (location + role) ─────────────────
        effective_region = qa.target_region or "Global"
        country_source   = None
        allowed_regions  = None
        user_profile     = None

        if access_control:
            access = access_control_agent.resolve(
                email=email,
                teams_country=teams_country,
                teams_timezone=teams_timezone,
                query_region=qa.target_region,
                session_id=session_id,
            )
            effective_region = access.effective_region
            country_source   = access.country_source
            allowed_regions  = access.allowed_regions
            user_profile     = access.user_profile

            # ── Step 5c: Eligibility check — deny if unauthorized country ─────────
            if not access.eligible and access.denial_message:
                logger.warning(
                    f"[Orchestrator][{session_id}] Access denied: {access.denial_message}"
                )
                # Return immediately with access denial - no retrieval or generation
                total_ms = round((time.time() - t0) * 1000, 2)
                observability.emit(session_id, self.name, "chat", total_ms, "access_denied", {
                    "user_country": access.user_country,
                    "is_manager": access.is_manager,
                    "requested_region": qa.target_region,
                })
                return ChatResponse(
                    answer=access.denial_message,
                    sources=[],
                    source_links={},
                    suggested_questions=[],
                    session_id=session_id,
                    user_country=access.user_country,
                    is_manager=access.is_manager,
                    country_source=country_source,
                    trace=observability.get_traces(session_id),
                )
        else:
            logger.info(f"[Orchestrator][{session_id}] Access control OFF — skipping")

        # ── Step 6: Retrieve context ──────────────────────────────────────────
        results: list[dict] = []
        context_text = "No relevant context found in the knowledge base."
        opco_note    = ""

        if not qa.is_small_talk:
            results = retrieval_agent.search(
                query_text=qa.search_query,
                top_k=10,
                target_region=effective_region,
                target_group=qa.target_group,
                session_id=session_id,
                allowed_regions=allowed_regions,
            )

            if results:
                opco_note    = build_opco_context_note(results)
                context_text = "\n\n".join(
                    f"SOURCE: {r['source']}\nCONTENT: {r['text']}" for r in results
                )
            else:
                context_text = "No relevant context found for your region."

        # ── Step 7: Generate answer ───────────────────────────────────────────
        answer = generation_agent.generate(
            query=query_text,
            context_text=context_text,
            history_text=history_text,
            lang_code=lang_code,
            target_region=effective_region,
            intent=qa.intent,
            is_greeting=qa.is_small_talk,
            opco_context_note=opco_note,
            session_id=session_id,
        )

        # ── Step 8: Post-validation (with retry on fallback) ──────────────────
        def _retry_with_expanded_search() -> str:
            """Called by PostValidationAgent when first answer is a fallback."""
            expanded_results = retrieval_agent.search(
                query_text=qa.search_query,
                top_k=15,
                target_region="Global",   # Expand region on retry
                target_group="global",
                session_id=session_id,
            )
            if not expanded_results:
                return answer
            expanded_context = "\n\n".join(
                f"SOURCE: {r['source']}\nCONTENT: {r['text']}" for r in expanded_results
            )
            expanded_opco = build_opco_context_note(expanded_results)
            return generation_agent.generate(
                query=query_text,
                context_text=expanded_context,
                history_text=history_text,
                lang_code=lang_code,
                target_region=effective_region,
                intent=qa.intent,
                is_greeting=qa.is_small_talk,
                opco_context_note=expanded_opco,
                session_id=session_id,
            )

        validation = post_validation_agent.validate(
            answer=answer,
            results=results,
            target_region=effective_region,
            is_greeting=qa.is_small_talk,
            retry_fn=_retry_with_expanded_search,
            session_id=session_id,
            allowed_regions=allowed_regions,
        )
        answer  = validation.answer

        # ── Step 9: Guardrails — sanitize MODEL OUTPUT ────────────────────────
        guard_out = guardrails_agent.sanitize_output(answer, session_id=session_id)
        if guard_out.action == SanitizeAction.BLOCK:
            logger.warning(f"[Orchestrator][{session_id}] Output blocked: {guard_out.flags}")
            answer = guardrails_agent.get_blocked_output_message()
            validation.sources = []

        # ── Step 10: Persist conversation history ────────────────────────────
        caching_agent.push_history(session_id, query_text, answer)

        # ── Step 11: Generate follow-up suggestions ───────────────────────────
        suggested_questions: list[str] = []
        if validation.sources and not validation.is_no_info and not qa.is_small_talk:
            try:
                suggested_questions = self._generate_suggestions(
                    query_text, answer, context_text, effective_region, lang_code, session_id
                )
            except Exception as exc:
                logger.error(f"[Orchestrator] Suggestion generation failed: {exc}")

        total_ms = round((time.time() - t0) * 1000, 2)
        _user_country = access.user_country if access_control and 'access' in dir() else None
        _is_manager   = access.is_manager if access_control and 'access' in dir() else False
        observability.emit(session_id, self.name, "chat", total_ms, "ok", {
            "sources": len(validation.sources),
            "user_country": _user_country,
            "is_manager": _is_manager,
        })
        logger.info(f"[Orchestrator][{session_id}] Done in {total_ms}ms")

        return ChatResponse(
            answer=answer,
            sources=validation.sources,
            source_links=validation.source_links,
            suggested_questions=suggested_questions,
            session_id=session_id,
            user_country=_user_country,
            is_manager=_is_manager,
            country_source=country_source,
            trace=observability.get_traces(session_id),
        )

    # ─────────────────────────────────────────────────────────────────────────
    # INGESTION  (document pipeline trigger)
    # ─────────────────────────────────────────────────────────────────────────
    def trigger_ingestion(
        self,
        source: str = "gcs",          # "gcs" | "local"
        path: str   = "",
        session_id: str = "ingestion",
    ) -> dict:
        if source == "local":
            return ingestion_agent.ingest_from_local(path, session_id=session_id)
        return ingestion_agent.ingest_from_gcs(session_id=session_id)

    # ─────────────────────────────────────────────────────────────────────────
    # FEEDBACK
    # ─────────────────────────────────────────────────────────────────────────
    def submit_feedback(self, session_id: str, helpful: bool, comment: str = "") -> dict:
        return feedback_agent.submit(session_id, helpful, comment)

    # ── Helpers ───────────────────────────────────────────────────────────────
    def _empty_response(self, message: str, session_id: str) -> ChatResponse:
        return ChatResponse(message, [], {}, [], session_id)

    def _generate_suggestions(
        self, query, answer, context_text, region, lang_code, session_id
    ) -> list[str]:
        """Delegate to GenerativeModel (inline, same as original suggestions.py)."""
        import json, re
        from vertexai.generative_models import GenerativeModel
        from backend.common.config import GEMINI_MODEL
        import vertexai
        from backend.common.config import PROJECT_ID, REGION

        vertexai.init(project=PROJECT_ID, location=REGION)
        model = GenerativeModel(GEMINI_MODEL)
        lang_map = {"en": "English", "ja": "Japanese", "hi": "Hindi", "es": "Spanish", "vi": "Vietnamese"}
        target_lang = lang_map.get(lang_code, "the user's original language")

        prompt = f"""You are a professional HR Knowledge Assistant.
Suggest 3 follow-up questions that are:
1. Answerable ONLY from the Source Context below.
2. Relevant to the region: {region}.
3. Written in {target_lang}.
4. Different from what was just asked.

Output ONLY a raw JSON array of strings.

User Query: {query}
Assistant Answer: {answer}
Source Context: {context_text[:4500]}
"""
        response = model.generate_content(prompt)
        text = re.sub(r"```(?:json)?", "", response.text.strip()).replace("```", "").strip()
        questions = json.loads(text)
        return questions[:3] if isinstance(questions, list) else []

    # ── ADK async interface (required by BaseAgent) ───────────────────────────
    async def _run_async_impl(self, ctx: InvocationContext):
        # ADK web UI: single turn – extract question from user message
        user_message = ""
        for content in ctx.get_user_messages():
            if hasattr(content, "text"):
                user_message = content.text
                break

        session_id = ctx.session.id if ctx.session else "adk-default"
        response   = self.chat(user_message, session_id=session_id)

        yield Event(
            author=self.name,
            content={
                "answer":              response.answer,
                "sources":             response.sources,
                "source_links":        response.source_links,
                "suggested_questions": response.suggested_questions,
            },
        )


# ── ADK root agent ─────────────────────────────────────────────────────────────
# ADK discovers agents via this symbol
root_agent = OrchestratorAgent()

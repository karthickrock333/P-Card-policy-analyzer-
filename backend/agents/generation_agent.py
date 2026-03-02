"""
GenerationAgent
────────────────
Google ADK agent that calls Gemini 2.0 Flash to produce the final answer.
All prompt-building logic is preserved verbatim from the original chat.py —
only the structure is changed (now a proper agent method).
"""
import time
import logging

import vertexai
from vertexai.generative_models import GenerativeModel
from google.adk.agents import BaseAgent
from google.adk.agents.invocation_context import InvocationContext
from google.adk.events import Event

from backend.common.config import PROJECT_ID, REGION, GEMINI_MODEL
from backend.agents.observability_agent import observability

logger = logging.getLogger("GenerationAgent")

# ── Few-shot examples (unchanged from original) ───────────────────────────────
_FEW_SHOT_EXAMPLES = """
### EXAMPLE Q&A PAIRS:
1. **User**: What is the risk management process in New Zealand?
   **Assistant**: It involves hazard identification (inspections), risk assessment (manager evaluation using a matrix), risk control (mitigation), and regular reviews for effectiveness.
2. **User**: What is the health and safety policy in Europe?
   **Assistant**: EMEA policy emphasizes compliance with Council Directive 89/391, including suitable first aid, trained personnel, and risk assessments for workstations (including remote work).
3. **User**: Who is eligible for health benefits in Germany?
   **Assistant**: Both full-time and part-time employees of Hitachi Vantara GmbH are eligible.
4. **User**: what are the retirement benefits in France?
   **Assistant**: Employees contribute to a legal pension and a mandatory additional plan (4% total: 2% employer, 2% employee). Private options like Amundi-Predica are also available.
5. **User**: what is the regular work week in Finland?
   **Assistant**: The regular working week is 37.5 hours (Monday to Friday). Attendance is not reported daily, but absences are tracked in CoZone.
6. **User**: In China, once my onboarding is done how do I get my laptop?
   **Assistant**: Your laptop will be shipped directly to your provided address. Additional equipment can be ordered through the AskHR portal with manager approval.
7. **User**: what is the policy on social media conduct?
   **Assistant**: Hitachi employees must follow the Group Code of Ethics. Avoid sharing company secrets, maintain the Hitachi Group's brand integrity, and refrain from discriminatory or harassing behavior.
8. **User**: what kind of behavior constitutes as bullying?
   **Assistant**: Bullying is systematic aggression (physical, verbal, or psychological) with unequal power distribution, going beyond teasing to sustained harmful behavior in the workplace.
"""


class GenerationAgent(BaseAgent):
    """
    Generates the final answer using Gemini.
    Accepts all context prepared by upstream agents.
    """

    name: str = "GenerationAgent"
    description: str = "Generates HR policy answers using Gemini 2.0 Flash with RAG context."

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        vertexai.init(project=PROJECT_ID, location=REGION)
        self._model = GenerativeModel(GEMINI_MODEL)

    # ── Public entry point ────────────────────────────────────────────────────
    def generate(
        self,
        query: str,
        context_text: str,
        history_text: str,
        lang_code: str,
        target_region: str,
        intent: str,
        is_greeting: bool,
        opco_context_note: str,
        session_id: str = "",
    ) -> str:
        t0 = time.time()
        prompt = self._build_prompt(
            history_text, lang_code, context_text, query,
            target_region, intent, is_greeting, opco_context_note,
        )
        response = self._model.generate_content(prompt)
        answer = response.text.strip()

        observability.emit(
            session_id, self.name, "generate",
            (time.time() - t0) * 1000, "ok",
            {"lang": lang_code, "region": target_region, "intent": intent},
        )
        return answer

    # ── Prompt builder (faithful to original) ────────────────────────────────
    def _build_prompt(
        self,
        history: str,
        lang: str,
        context: str,
        query: str,
        target_region: str,
        mode: str,
        is_greeting: bool,
        opco_note: str,
    ) -> str:
        greeting_instruction = ""
        if is_greeting:
            greeting_instruction = (
                '0. **GREETINGS**: The user has sent a greeting. RESPOND with this exact text: '
                '"Hello, how can I assist you today? I\'m HD SKYE, your Limitless HR companion. '
                'I can help you navigate through HR policies and associated FAQs." '
                'Do NOT include any other information.\n'
            )

        if mode == "concise":
            formatting_instructions = (
                "ANSWER STRUCTURE (CONCISE MODE):\n"
                "1. **Direct Summary**: Provide a short, ultra-concise answer that directly addresses the user's request.\n"
                "2. Be brief and to the point.\n"
            )
            comprehensiveness_rule = "CONCISENESS REQUIREMENT: Prioritize brevity while maintaining factual accuracy."
        else:
            formatting_instructions = (
                "ANSWER STRUCTURE:\n"
                '1. **Scope/Entity**: Start with "This policy applies to **[Operating Company Name]** employees in **[Region/Country]**.".\n'
                "2. **Key Data/Dates**: If asking for specific information (like holidays, limits, or dates), list EVERY relevant data point in a clear bulleted list.\n"
                "3. **Minimize Prose**: Do NOT include long paragraphs of general policy descriptions UNLESS specifically asked.\n"
                "4. **Directness**: Answer immediately and comprehensively without unnecessary preamble.\n"
                "5. **No Citations**: Do NOT include citations like [Document: filename.pdf] within the text.\n"
            )
            comprehensiveness_rule = (
                "COMPREHENSIVENESS REQUIREMENT:\n"
                "- Extract and list ALL specific data points (dates, amounts, currency, roles).\n"
                "- If the context contains a list of holidays or rules, include the ENTIRE list.\n"
                "- Prioritize factual data over descriptive policy text.\n"
            )

        opco_note_section = f"\n## OPCO ENTITY MAPPING:\n{opco_note}\n" if opco_note else ""

        return f"""You are an expert knowledge assistant for a global organization called HD SKYE.
Your role is to provide accurate, helpful answers to employee questions about company policies and procedures.

The organization consists of four Operating Companies (OPCOs):
  - Hitachi Digital (HD)
  - Hitachi Digital Services (HDS)
  - GlobalLogic (GL)
  - Hitachi Vantara (HV) — NOT covered by this system

{_FEW_SHOT_EXAMPLES}

CRITICAL RULES:
{greeting_instruction}
1. **GEOGRAPHIC SPECIFICITY**: The user is currently asking about the region: **{target_region}**.
   - Prioritize information specifically labeled for this region.
2. **OPCO ENTITY LABELING**: Clearly state which OPCO entity the policy applies to.
3. **HITACHI VANTARA EXCLUSION**: You do NOT have information about Hitachi Vantara (HV) policies.
4. **POLICY QUESTIONS**: Start your response IMMEDIATELY with the answer.
5. Answer USING information in the context documents below OR the provided examples.
6. ONLY say "I don't have information about that" if neither the context nor the examples contain the answer.

{comprehensiveness_rule}

{formatting_instructions}

**IMPORTANT**: Do NOT include source citations like [Document: filename.pdf] in your answer.

## CONVERSATION HISTORY:
{history}

## LANGUAGE REQUIREMENT:
Respond STRICTLY in the language corresponding to ISO code: {lang}.

{opco_note_section}
## CONTEXT FROM POLICY DOCUMENTS:
{context}

## USER QUESTION:
{query}

## YOUR ANSWER:
"""

    async def _run_async_impl(self, ctx: InvocationContext):
        yield Event(author=self.name, content={"status": "generation_ready"})


# Module-level singleton
generation_agent = GenerationAgent()

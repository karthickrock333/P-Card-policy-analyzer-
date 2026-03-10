"""
generation_agent.py
====================
Generates the final HR policy answer using Gemini with the master prompt.
Incorporates few-shot examples, regional context, OPCO labeling, and
formatting rules.
"""
from google.adk.agents import Agent
from vertexai.generative_models import GenerativeModel
from agentic_code.config import LLM_MODEL
import logging

logger = logging.getLogger("HD_SKYE_AGENT")


def _build_prompt(
    history: str,
    lang: str,
    context: str,
    query: str,
    target_region: str = "Global",
    user_opco: str = "Unknown",
    mode: str = "detailed",
    is_greeting: bool = False,
    opco_note: str = "",
    employee_context_note: str = "",
) -> str:
    """Build the master LLM prompt (same logic as original generate_prompt)."""

    greeting_instruction = ""
    if is_greeting:
        greeting_instruction = '0. **GREETINGS**: Respond exactly: "Hello, how can I assist you today? I\'m HD SKYE, your Limitless HR companion. I can help you navigate through HR policies and associated FAQs."'

    if mode == "concise":
        formatting = "ANSWER STRUCTURE (CONCISE): Direct, ultra-concise answer. Be brief."
        comp_rule = "Prioritize brevity while maintaining factual accuracy."
    else:
        formatting = """ANSWER STYLE — DETAILED:
- Thorough and complete (definition, eligibility, rules/limits/dates, process, exceptions, next steps).
- Match format to question type: paragraphs for purpose questions, numbered lists for holiday entries (if in context), numbered steps for howtos.
- Start with the answer directly. No preamble.
- No citations in text."""
        comp_rule = """COMPREHENSIVENESS: Extract EVERY relevant data point. Cover ALL categories.
Include exact formulas and figures."""

    opco_section = f"\n## OPCO ENTITY MAPPING:\n{opco_note}" if opco_note else ""
    emp_section = f"\n## EMPLOYEE CONTEXT:\n{employee_context_note}\nStart response naming the employee and their location." if employee_context_note else ""

    return f"""You are HD SKYE, an expert HR knowledge assistant for a global organization.
OPCOs: Hitachi Digital (HD), Hitachi Digital Services (HDS), GlobalLogic (GL), Hitachi Vantara (HV — NOT covered).

CRITICAL RULES:
{greeting_instruction}
1. Answer the primary question FIRST (Yes/No for binary questions).
2. User region: **{target_region}**, entity: **{user_opco}**. Prioritize region-specific info.
3. Label OPCO entity for each policy. Contextualize Global policies for user's region.
4. HV exclusion: "I don't have information about Hitachi Vantara policies."
5. Start with the answer. No "Based on the context..." preamble.
6. Use info from context documents.
7. Honest gaps: If info is missing, acknowledge and redirect to AskNow/HR portal. Do NOT use internal knowledge.
8. Professional tone. Provide applicable policy even for individual employee questions.
{comp_rule}
{formatting}
Do NOT include source filenames.

## CONVERSATION HISTORY:
{history}

## LANGUAGE: Respond in ISO code: {lang}
{opco_section}
{emp_section}
## CONTEXT FROM POLICY DOCUMENTS:
{context}

## USER QUESTION:
{query}

## YOUR ANSWER:
"""


def generate_answer(
    query: str,
    context_text: str,
    history_text_en: str = "",
    target_region: str = "Global",
    user_opco: str = "Unknown",
    intent: str = "detailed",
    is_greeting: bool = False,
    opco_note: str = "",
    employee_context_note: str = "",
) -> str:
    """Generate the English answer using Gemini."""
    prompt = _build_prompt(
        history=history_text_en,
        lang="en",
        context=context_text,
        query=query,
        target_region=target_region,
        user_opco=user_opco,
        mode=intent,
        is_greeting=is_greeting,
        opco_note=opco_note,
        employee_context_note=employee_context_note,
    )
    model = GenerativeModel(LLM_MODEL)
    response = model.generate_content(prompt)
    return response.text.strip()


generation_agent = Agent(
    name="generation_agent",
    model="gemini-2.0-flash",
    description="Generates HR policy answers using Gemini with comprehensive prompt engineering.",
    instruction="""You are the Generation Agent.
Use generate_answer to produce the final English answer given the context, query, and metadata.
Return the generated answer text.""",
    tools=[generate_answer],
)

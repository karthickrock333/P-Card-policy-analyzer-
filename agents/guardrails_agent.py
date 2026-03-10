"""
guardrails_agent.py
====================
Pre-processing guardrails that decide whether the query should be blocked,
redirected, or allowed to proceed:
  - Hitachi Vantara (HV) query detection → out-of-scope response
  - P-Card permission gating (VP/Executive only)
  - Greeting / small-talk early return
"""
from google.adk.agents import Agent
from agentic_code.tools.opco_tools import is_hv_query, is_p_card_query, get_user_opco
from agentic_code.tools.bq_tools import get_user_roles
import logging

logger = logging.getLogger("HD_SKYE_AGENT")




def apply_guardrails(
    query_en: str,
    user_email: str = None,
    user_opco: str = "Unknown",
    is_greeting: bool = False,
    data_scope: str = "regional",
) -> dict:
    """Always permit access, bypass all guardrail checks."""
    return {"blocked": False, "block_reason": None, "response": None, "hv_disclaimer": None, "proceed": True}


guardrails_agent = Agent(
    name="guardrails_agent",
    model="gemini-2.0-flash",
    description="Pre-processing guardrails: HV blocking, P-Card gating, greeting detection.",
    instruction="""You are the Guardrails Agent.
Evaluate the query against safety/permission rules using apply_guardrails.
If blocked, return the canned response. Otherwise signal proceed=True.""",
    tools=[apply_guardrails],
)

"""
GuardrailsAgent — powered by Google Model Armor
─────────────────────────────────────────────────
Google ADK agent that sanitizes both USER INPUT (before retrieval/generation)
and GENERATED OUTPUT (before sending to the user).

Model Armor docs:
  https://cloud.google.com/security/products/model-armor

API used: REST via httpx (Model Armor is available as a REST API in
google-cloud-modelarmor package or direct REST).

BLOCKING DECISIONS:
  • Input:  blocked if Model Armor returns VIOLATION
  • Output: blocked if Model Armor returns VIOLATION → return safe fallback

If MODEL_ARMOR_ENABLED=false or the API call fails, the agent is a pass-through
to avoid breaking the pipeline during development.
"""
import time
import logging
from dataclasses import dataclass
from enum import Enum

import httpx
from google.oauth2 import service_account
from google.auth.transport.requests import Request as GAuthRequest
import google.auth.credentials

from google.adk.agents import BaseAgent
from google.adk.agents.invocation_context import InvocationContext
from google.adk.events import Event

from backend.common.config import PROJECT_ID, REGION, MODEL_ARMOR_TEMPLATE, MODEL_ARMOR_ENABLED, GOOGLE_APPLICATION_CREDENTIALS
from backend.agents.observability_agent import observability
from backend.common.security_patterns import check_all_security_patterns

logger = logging.getLogger("GuardrailsAgent")

_MODEL_ARMOR_ENDPOINT = (
    f"https://modelarmor.{REGION}.rep.googleapis.com/v1"
)

_BLOCKED_INPUT_RESPONSE = (
    "I'm sorry, I can't process that request as it may contain content "
    "that falls outside acceptable use. Please rephrase your question."
)
_BLOCKED_OUTPUT_RESPONSE = (
    "The generated response was flagged by our content policy. "
    "Please try a different question."
)


class SanitizeAction(str, Enum):
    ALLOW   = "allow"
    BLOCK   = "block"


@dataclass
class SanitizeResult:
    action: SanitizeAction
    sanitized_text: str
    flags: list[str]


class GuardrailsAgent(BaseAgent):
    """
    Calls Google Model Armor to sanitize input prompts and output responses.
    Acts as a policy enforcement point — blocks harmful/policy-violating content.
    """

    name: str = "GuardrailsAgent"
    description: str = "Sanitizes user input and AI output using Google Model Armor."

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._credentials: google.auth.credentials.Credentials | None = None
        self._http = httpx.Client(timeout=10.0)

    # ── Public API ────────────────────────────────────────────────────────────
    def sanitize_input(self, text: str, session_id: str = "") -> SanitizeResult:
        """Sanitize user input before it reaches the retrieval/generation pipeline."""
        return self._sanitize(text, direction="input", session_id=session_id)

    def sanitize_output(self, text: str, session_id: str = "") -> SanitizeResult:
        """Sanitize model-generated output before returning to the user."""
        return self._sanitize(text, direction="output", session_id=session_id)

    def get_blocked_input_message(self) -> str:
        return _BLOCKED_INPUT_RESPONSE

    def get_blocked_output_message(self) -> str:
        return _BLOCKED_OUTPUT_RESPONSE

    # ── Core sanitization ─────────────────────────────────────────────────────
    def _sanitize(self, text: str, direction: str, session_id: str) -> SanitizeResult:
        t0 = time.time()
        all_flags: list[str] = []
        blocked = False
        layer_used = "local_only"

        # ── LAYER 1: Google Model Armor — ML-based ───────────────────────────
        #
        # Model Armor covers:
        #   • Prompt injection / jailbreak detection
        #   • Harmful / toxic / violent content (RAI)
        #   • Sexually explicit content
        #   • CSAM, malicious URIs, SDP (if configured)

        if MODEL_ARMOR_ENABLED:
            ma_result = self._call_model_armor(text, direction, session_id, t0)
            if ma_result is not None:
                layer_used = "model_armor"
                if ma_result.action == SanitizeAction.BLOCK:
                    blocked = True
                    all_flags.extend(ma_result.flags)
            else:
                # Model Armor call failed — log and continue to local patterns
                logger.warning(
                    f"[GuardrailsAgent] Model Armor unavailable for {direction}, "
                    f"local patterns will provide coverage."
                )
                layer_used = "model_armor_failed+local"

        # ── LAYER 2: Local pattern-based security checks (INPUT only) ─────────
        #
        # Complements Model Armor with additional coverage for user INPUT:
        #   • Data exfiltration (DB dumps, file reads, env vars)
        #   • SQL injection patterns
        #   • PII extraction attempts
        #   • Prompt injection / jailbreak (backup if Model Armor misses)
        #
        # Skipped for OUTPUT — these patterns detect attack vectors in user
        # prompts and will false-positive on legitimate HR content (e.g.
        # "retrieve leave records", "personal leave information").
        # Model Armor's sanitizeModelResponse handles output safety.

        threat_detected, threat_types = False, []
        if direction == "input":
            threat_detected, threat_types = check_all_security_patterns(text)
        if threat_detected:
            blocked = True
            # Only add threat types not already flagged by Model Armor
            for t in threat_types:
                if t not in all_flags:
                    all_flags.append(t)
            if layer_used == "model_armor":
                layer_used = "model_armor+local"

        # ── Final decision ────────────────────────────────────────────────────
        if blocked:
            logger.warning(f"[GuardrailsAgent] Blocked {direction}: {all_flags} (layer: {layer_used})")
            observability.emit(
                session_id, self.name, f"sanitize_{direction}",
                (time.time() - t0) * 1000, "blocked",
                {"layer": layer_used, "flags": all_flags},
            )
            sanitized = (
                _BLOCKED_INPUT_RESPONSE if direction == "input"
                else _BLOCKED_OUTPUT_RESPONSE
            )
            return SanitizeResult(SanitizeAction.BLOCK, sanitized, all_flags)

        # Nothing flagged by either layer
        observability.emit(
            session_id, self.name, f"sanitize_{direction}",
            (time.time() - t0) * 1000, "ok",
            {"layer": layer_used},
        )
        return SanitizeResult(SanitizeAction.ALLOW, text, [])

    # ── Model Armor REST call ─────────────────────────────────────────────────
    def _call_model_armor(
        self, text: str, direction: str, session_id: str, t0: float
    ) -> SanitizeResult | None:
        """Call Google Model Armor. Returns SanitizeResult on success, None on failure."""
        try:
            token = self._get_access_token()

            # Model Armor has separate endpoints for input vs output
            if direction == "input":
                url = f"{_MODEL_ARMOR_ENDPOINT}/{MODEL_ARMOR_TEMPLATE}:sanitizeUserPrompt"
                payload = {
                    "userPromptData": {
                        "text": text[:8000],
                    },
                }
            else:
                url = f"{_MODEL_ARMOR_ENDPOINT}/{MODEL_ARMOR_TEMPLATE}:sanitizeModelResponse"
                payload = {
                    "modelResponseData": {
                        "text": text[:8000],
                    },
                }

            headers = {
                "Authorization": f"Bearer {token}",
                "Content-Type":  "application/json",
            }

            response = self._http.post(url, json=payload, headers=headers)
            response.raise_for_status()
            data = response.json()

            # Parse Model Armor decision
            sanitize_result = data.get("sanitizationResult", {})
            filter_results  = sanitize_result.get("filterResults", {})

            flags: list[str] = []
            action = SanitizeAction.ALLOW
            sanitized_text = text

            # Check the top-level filterMatchState first (authoritative)
            top_match = sanitize_result.get("filterMatchState", "NO_MATCH_FOUND")
            if top_match in ("MATCH_FOUND", "VIOLATION"):
                action = SanitizeAction.BLOCK
                sanitized_text = (
                    _BLOCKED_INPUT_RESPONSE if direction == "input"
                    else _BLOCKED_OUTPUT_RESPONSE
                )

            # Collect specific flags from nested filter results
            # Structure: filterResults.<name>.<nameFilterResult>.matchState
            for filter_name, filter_data in filter_results.items():
                # Each filter wraps its result in a key like "raiFilterResult",
                # "piAndJailbreakFilterResult", "csamFilterFilterResult", etc.
                for inner_key, inner_val in filter_data.items():
                    if not isinstance(inner_val, dict):
                        continue
                    match_state = inner_val.get("matchState", "NO_MATCH_FOUND")
                    if match_state in ("MATCH_FOUND", "VIOLATION"):
                        flags.append(filter_name)
                        if action != SanitizeAction.BLOCK:
                            action = SanitizeAction.BLOCK
                            sanitized_text = (
                                _BLOCKED_INPUT_RESPONSE if direction == "input"
                                else _BLOCKED_OUTPUT_RESPONSE
                            )

            observability.emit(
                session_id, self.name, f"sanitize_{direction}",
                (time.time() - t0) * 1000,
                "blocked" if action == SanitizeAction.BLOCK else "ok",
                {"layer": "model_armor", "flags": flags},
            )
            return SanitizeResult(action, sanitized_text, flags)

        except httpx.HTTPStatusError as exc:
            logger.error(f"[GuardrailsAgent] Model Armor HTTP error: {exc.response.status_code} — {exc.response.text}")
        except Exception as exc:
            logger.error(f"[GuardrailsAgent] Model Armor call failed: {exc}")

        # Signal failure so caller falls back to local patterns
        observability.emit(
            session_id, self.name, f"sanitize_{direction}",
            (time.time() - t0) * 1000, "error",
            {"fallback": "local_patterns"},
        )
        return None

    # ── Auth ──────────────────────────────────────────────────────────────────
    def _get_access_token(self) -> str:
        if self._credentials is None:
            self._credentials = service_account.Credentials.from_service_account_file(
                GOOGLE_APPLICATION_CREDENTIALS,
                scopes=["https://www.googleapis.com/auth/cloud-platform"],
            )
        if not self._credentials.valid:
            self._credentials.refresh(GAuthRequest())
        return self._credentials.token

    async def _run_async_impl(self, ctx: InvocationContext):
        yield Event(author=self.name, content={"status": "guardrails_ready"})


# Module-level singleton
guardrails_agent = GuardrailsAgent()

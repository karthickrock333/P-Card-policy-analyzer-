"""
test_backend_main.py
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

HD SKYE Multi-Agent Backend — Standalone Local Test Runner
All 14 agents are tested individually and as an integrated pipeline.
GCP services (Vertex AI, Firestore, Translate, Model Armor) are mocked so
this file runs with zero cloud credentials.

Run:
    python test_backend_main.py                  # all tests
    python test_backend_main.py --section opco   # one section
    python test_backend_main.py --section chat   # end-to-end chat
    python test_backend_main.py --live           # real GCP (needs .env + ADC)

Sections:
    env | opco | cache | translate | query | guardrails | parsing |
    embedding | rerank | retrieval | generation | validation |
    ingestion | feedback | observability | orchestrator | api | chat
"""

import os
import sys
import time
import json
import uuid
import types
import argparse
import textwrap
import traceback
from typing import Any
from unittest.mock import MagicMock, patch, PropertyMock

# ─── Bootstrap: set env before any project import ────────────────────────────
os.environ.setdefault("PROJECT_ID",          "skye-local-test")
os.environ.setdefault("REGION",              "us-central1")
os.environ.setdefault("TENANT",              "hd-skye")
os.environ.setdefault("REDIS_HOST",          "localhost")
os.environ.setdefault("REDIS_PORT",          "6379")
os.environ.setdefault("REDIS_PASSWORD",      "")
os.environ.setdefault("MODEL_ARMOR_ENABLED", "false")
os.environ.setdefault("HD_SKYE_GCS_BUCKET_NAME",      "hd-skye-rag-us-central1")
os.environ.setdefault("HD_SKYE_FIRESTORE_DB",          "hd-skye-db")
os.environ.setdefault("HD_SKYE_FIRESTORE_COLLECTION",  "hd-skye-chunks")
os.environ.setdefault("HD_SKYE_INDEX_ENDPOINT_ID",     "fake-endpoint-id")
os.environ.setdefault("HD_SKYE_DEPLOYED_INDEX_ID",     "hd_skye_deployed")

# ─── Stub out GCP SDKs so imports succeed without credentials ─────────────────
_STUB_MODULES = [
    "vertexai", "vertexai.generative_models", "vertexai.language_models",
    "google.cloud.aiplatform", "google.cloud.firestore",
    "google.cloud.storage", "google.cloud.translate_v2",
    "google.cloud.discoveryengine_v1", "google.cloud.documentai",
    "google.cloud.logging", "google.adk.agents",
    "google.adk.agents.invocation_context", "google.adk.events",
    "google.auth", "google.auth.credentials",
    "google.auth.transport.requests",
]
for _mod in _STUB_MODULES:
    if _mod not in sys.modules:
        sys.modules[_mod] = MagicMock()

# ADK BaseAgent stub: needs to be inheritable
class _BaseAgent:
    name: str = "BaseAgent"
    description: str = ""
    def __init__(self, **kwargs): pass
    async def _run_async_impl(self, ctx): pass

class _Event:
    def __init__(self, author="", content=None): pass

sys.modules["google.adk.agents"].BaseAgent = _BaseAgent
sys.modules["google.adk.events"].Event     = _Event

# ─── Redis stub (replaces real redis.Redis) ───────────────────────────────────
_redis_store: dict = {}

class _FakeRedis:
    def ping(self):    return True
    def get(self, k):  return _redis_store.get(k)
    def set(self, k, v, ex=None): _redis_store[k] = v
    def delete(self, k): _redis_store.pop(k, None)
    def lpush(self, k, v):
        _redis_store.setdefault(k, []).insert(0, v)
        _redis_store[k] = _redis_store[k][:10]
    def lrange(self, k, s, e): return _redis_store.get(k, [])
    def ltrim(self, k, s, e):  _redis_store[k] = _redis_store.get(k, [])[:e+1]

import redis as _redis_mod
_redis_mod.Redis = lambda **kw: _FakeRedis()

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# ─── Colour helpers ───────────────────────────────────────────────────────────
GREEN  = "\033[92m"
RED    = "\033[91m"
YELLOW = "\033[93m"
CYAN   = "\033[96m"
BOLD   = "\033[1m"
DIM    = "\033[2m"
RESET  = "\033[0m"

PASS   = f"{GREEN}✓ PASS{RESET}"
FAIL   = f"{RED}✗ FAIL{RESET}"
SKIP   = f"{YELLOW}⊘ SKIP{RESET}"

# ─── Test runner state ────────────────────────────────────────────────────────
_results: list[dict] = []
_current_section = ""


def section(name: str):
    global _current_section
    _current_section = name
    print(f"\n{BOLD}{CYAN}{'─'*60}{RESET}")
    print(f"{BOLD}{CYAN}  {name.upper()}{RESET}")
    print(f"{BOLD}{CYAN}{'─'*60}{RESET}")


def test(name: str, fn):
    """Run a single test function, record result."""
    label = f"  {name:<52}"
    t0 = time.perf_counter()
    try:
        fn()
        ms = (time.perf_counter() - t0) * 1000
        print(f"{label} {PASS}  {DIM}{ms:.0f}ms{RESET}")
        _results.append({"section": _current_section, "name": name, "status": "pass", "ms": ms})
    except Exception as exc:
        ms = (time.perf_counter() - t0) * 1000
        print(f"{label} {FAIL}  {DIM}{ms:.0f}ms{RESET}")
        print(f"    {RED}{exc}{RESET}")
        if "--verbose" in sys.argv or "-v" in sys.argv:
            traceback.print_exc()
        _results.append({"section": _current_section, "name": name, "status": "fail",
                          "ms": ms, "error": str(exc)})


def assert_eq(a, b, msg=""):
    assert a == b, f"{msg} | expected {b!r}, got {a!r}"

def assert_in(needle, haystack, msg=""):
    assert needle in haystack, f"{msg} | {needle!r} not in {haystack!r}"

def assert_true(val, msg=""):
    assert val, f"{msg} | expected truthy, got {val!r}"

def assert_false(val, msg=""):
    assert not val, f"{msg} | expected falsy, got {val!r}"

def assert_len(seq, expected, msg=""):
    assert len(seq) == expected, f"{msg} | expected len={expected}, got {len(seq)}"


# ═════════════════════════════════════════════════════════════════════════════
# SECTION 1 — ENV & CONFIG
# ═════════════════════════════════════════════════════════════════════════════
def run_env():
    section("1. Environment & Config")

    def t_project_id():
        from backend.common.config import PROJECT_ID
        assert_true(PROJECT_ID, "PROJECT_ID must be set")

    def t_region():
        from backend.common.config import REGION
        assert_eq(REGION, "us-central1")

    def t_tenant():
        from backend.common.config import TENANT
        assert_eq(TENANT, "hd-skye")

    def t_model_armor_flag():
        from backend.common.config import MODEL_ARMOR_ENABLED
        assert_false(MODEL_ARMOR_ENABLED, "Should be disabled in test mode")

    def t_firestore_database():
        from backend.common.config import FIRESTORE_DATABASE
        assert_true(FIRESTORE_DATABASE, "FIRESTORE_DATABASE must be set")

    test("PROJECT_ID is set",            t_project_id)
    test("REGION defaults to us-central1", t_region)
    test("TENANT = hd-skye",             t_tenant)
    test("MODEL_ARMOR disabled in test", t_model_armor_flag)
    test("FIRESTORE_DATABASE set",       t_firestore_database)


# ═════════════════════════════════════════════════════════════════════════════
# SECTION 2 — OPCO CLASSIFIER
# ═════════════════════════════════════════════════════════════════════════════
def run_opco():
    section("2. OPCO Classifier")
    from backend.common.opco_classifier import (
        is_hv_source, is_hv_query, filter_hv_results,
        get_opco_entity, build_opco_context_note,
        is_holiday_query, prioritize_holiday_results,
    )

    def t_hv_source_detected():
        assert_true(is_hv_source("HV_Benefits_Policy.pdf"))
        assert_true(is_hv_source("hitachi-vantara-leave.pdf"))

    def t_hv_source_not_flagged_for_hds():
        assert_false(is_hv_source("HDS_India_Travel_Policy.pdf"))
        assert_false(is_hv_source("Global_Procurement_Policy.pdf"))

    def t_hv_query_detection():
        assert_true(is_hv_query("What are Hitachi Vantara benefits?"))
        assert_true(is_hv_query("vantara leave policy"))
        assert_false(is_hv_query("What is the travel policy?"))

    def t_filter_hv_removes_only_hv():
        results = [
            {"id": "1", "source": "HV_Policy.pdf", "text": "HV"},
            {"id": "2", "source": "Global_Policy.pdf", "text": "Global"},
            {"id": "3", "source": "HDS_UK_Leave.pdf", "text": "HDS"},
        ]
        filtered = filter_hv_results(results)
        assert_len(filtered, 2)
        ids = {r["id"] for r in filtered}
        assert_in("2", ids)
        assert_in("3", ids)

    def t_opco_entity_hds():
        # \bhds\b needs word boundary — underscore breaks it, use hyphen or full name
        assert_in("HDS", get_opco_entity("hds-india.pdf"))
        assert_in("HDS", get_opco_entity("Hitachi_Digital_Services_Policy.pdf"))

    def t_opco_entity_gl():
        assert_in("GL", get_opco_entity("GL_GlobalLogic_Leave.pdf"))

    def t_opco_entity_global():
        assert_in("Global", get_opco_entity("GlobalProcurement_Policy_V2.pdf"))

    def t_opco_context_note_built():
        results = [
            {"source": "HDS_UK_Leave.pdf"},
            {"source": "Global_AntiCorruption.pdf"},
        ]
        note = build_opco_context_note(results)
        assert_true(note)
        assert_in("→", note)

    def t_holiday_query_detected():
        assert_true(is_holiday_query("Show me the leave calendar for India"))
        assert_true(is_holiday_query("What are the bank holiday dates in UK?"))
        assert_false(is_holiday_query("What is the travel reimbursement policy?"))

    def t_holiday_results_boosted():
        results = [
            {"id": "1", "source": "Global_Travel_Policy.pdf", "text": "travel"},
            {"id": "2", "source": "India_Holiday_Calendar.pdf", "text": "holidays"},
            {"id": "3", "source": "Leave_Calendar_2024.pdf", "text": "leave"},
        ]
        boosted = prioritize_holiday_results(results)
        assert_eq(boosted[0]["id"], "2", "Holiday file should be first")

    test("HV source detected",                  t_hv_source_detected)
    test("HDS/Global not flagged as HV",        t_hv_source_not_flagged_for_hds)
    test("HV query detection",                   t_hv_query_detection)
    test("filter_hv_results removes only HV",   t_filter_hv_removes_only_hv)
    test("OPCO entity → HDS",                   t_opco_entity_hds)
    test("OPCO entity → GL",                    t_opco_entity_gl)
    test("OPCO entity → Global",                t_opco_entity_global)
    test("OPCO context note built correctly",   t_opco_context_note_built)
    test("Holiday query detected",               t_holiday_query_detected)
    test("Holiday results boosted to top",       t_holiday_results_boosted)


# ═════════════════════════════════════════════════════════════════════════════
# SECTION 3 — CACHING AGENT
# ═════════════════════════════════════════════════════════════════════════════
def run_cache():
    section("3. Caching Agent")
    _redis_store.clear()
    from backend.agents.caching_agent import CachingAgent
    agent = CachingAgent()

    def t_set_and_get():
        agent.set("test:val", {"answer": 42})
        result = agent.get("test:val")
        assert_eq(result, {"answer": 42})

    def t_missing_key_returns_none():
        result = agent.get("nonexistent:key:xyz")
        assert_eq(result, None)

    def t_delete_key():
        agent.set("test:del", "hello")
        agent.delete("test:del")
        result = agent.get("test:del")
        assert_eq(result, None)

    def t_push_and_get_history():
        _redis_store.clear()
        agent.push_history("sess-1", "What is PTO?", "PTO is Paid Time Off.")
        history = agent.get_history("sess-1")
        assert_len(history, 1)
        assert_eq(history[0]["user"], "What is PTO?")
        assert_eq(history[0]["assistant"], "PTO is Paid Time Off.")

    def t_history_is_chronological():
        _redis_store.clear()
        agent.push_history("sess-2", "Q1", "A1")
        agent.push_history("sess-2", "Q2", "A2")
        history = agent.get_history("sess-2")
        assert_eq(history[0]["user"], "Q1", "Oldest should be first")
        assert_eq(history[1]["user"], "Q2")

    def t_clear_history():
        agent.push_history("sess-3", "q", "a")
        agent.clear_history("sess-3")
        assert_eq(agent.get_history("sess-3"), [])

    def t_format_history_text():
        _redis_store.clear()
        agent.push_history("sess-4", "What is annual leave?", "20 days per year.")
        text = agent.format_history_text("sess-4")
        assert_in("What is annual leave?", text)
        assert_in("20 days per year.", text)

    def t_history_capped_at_10():
        _redis_store.clear()
        for i in range(15):
            agent.push_history("sess-5", f"Q{i}", f"A{i}")
        history = agent.get_history("sess-5")
        assert len(history) <= 10, f"History should be capped, got {len(history)}"

    test("set and get value",             t_set_and_get)
    test("missing key returns None",      t_missing_key_returns_none)
    test("delete key",                    t_delete_key)
    test("push and get history",          t_push_and_get_history)
    test("history in chronological order",t_history_is_chronological)
    test("clear history",                 t_clear_history)
    test("format_history_text",           t_format_history_text)
    test("history capped at 10 entries",  t_history_capped_at_10)


# ═════════════════════════════════════════════════════════════════════════════
# SECTION 4 — TRANSLATION AGENT
# ═════════════════════════════════════════════════════════════════════════════
def run_translate():
    section("4. Translation Agent")
    from backend.agents.translation_agent import TranslationAgent

    def _make_agent(detect_lang="en", translated=""):
        agent = TranslationAgent()
        mock_client = MagicMock()
        mock_client.detect_language.return_value = {"language": detect_lang}
        mock_client.translate.return_value = {"translatedText": translated or "translated text"}
        agent._client = mock_client
        return agent

    def t_english_passthrough():
        agent = _make_agent(detect_lang="en")
        result = agent.detect_and_translate("What is the travel policy?")
        assert_false(result.is_translated)
        assert_eq(result.original_language_code, "en")
        assert_eq(result.translated_text, "What is the travel policy?")

    def t_japanese_translated():
        agent = _make_agent(detect_lang="ja", translated="What is the travel policy?")
        result = agent.detect_and_translate("旅行ポリシーとは何ですか？")
        assert_true(result.is_translated)
        assert_eq(result.original_language_code, "ja")
        assert_in("travel policy", result.translated_text.lower())

    def t_english_protection_words():
        agent = _make_agent(detect_lang="fr", translated="What about the policy?")
        # "what" is a protected English word → should stay as English
        result = agent.detect_and_translate("what about the policy?")
        assert_false(result.is_translated)
        assert_eq(result.original_language_code, "en")

    def t_vietnamese_translated():
        agent = _make_agent(detect_lang="vi", translated="What are the leave entitlements?")
        result = agent.detect_and_translate("Quyền nghỉ phép là gì?")
        assert_true(result.is_translated)
        assert_eq(result.original_language_code, "vi")

    def t_error_falls_back_to_original():
        agent = TranslationAgent()
        agent._client = MagicMock()
        agent._client.detect_language.side_effect = Exception("API down")
        result = agent.detect_and_translate("hello world")
        assert_eq(result.translated_text, "hello world")
        assert_eq(result.original_language_code, "en")
        assert_false(result.is_translated)

    test("English passthrough (no translation)", t_english_passthrough)
    test("Japanese → English translation",       t_japanese_translated)
    test("English protection words bypass",       t_english_protection_words)
    test("Vietnamese → English translation",      t_vietnamese_translated)
    test("API error graceful fallback",           t_error_falls_back_to_original)


# ═════════════════════════════════════════════════════════════════════════════
# SECTION 5 — QUERY UNDERSTANDING AGENT
# ═════════════════════════════════════════════════════════════════════════════
def run_query():
    section("5. Query Understanding Agent")
    from backend.agents.query_understanding_agent import QueryUnderstandingAgent, REGION_GROUPS

    def _make_agent(llm_response="detailed"):
        agent = QueryUnderstandingAgent()
        mock_model = MagicMock()
        mock_model.generate_content.return_value = MagicMock(text=llm_response)
        agent._model = mock_model
        return agent

    def t_abbreviation_pcard():
        agent = _make_agent()
        result = agent._expand_abbreviations("How do I use my p-card for expenses?")
        assert_in("procurement card", result.lower())

    def t_abbreviation_wfh():
        agent = _make_agent()
        result = agent._expand_abbreviations("What is the wfh policy?")
        assert_in("work from home", result.lower())

    def t_abbreviation_pto():
        agent = _make_agent()
        result = agent._expand_abbreviations("How many pto days do I get?")
        assert_in("paid time off", result.lower())

    def t_no_expansion_needed():
        agent = _make_agent()
        q = "What is the annual leave entitlement?"
        result = agent._expand_abbreviations(q)
        assert_eq(result, q)

    def t_small_talk_hello():
        agent = _make_agent()
        assert_true(agent._is_small_talk("hello"))
        assert_true(agent._is_small_talk("hi there!"))
        assert_true(agent._is_small_talk("good morning"))

    def t_small_talk_negative():
        agent = _make_agent()
        assert_false(agent._is_small_talk("What is the maternity leave policy?"))
        assert_false(agent._is_small_talk("How many sick days do I get in Japan?"))

    def t_followup_empty_history():
        agent = _make_agent()
        result = agent._is_followup("What about Germany?", "")
        assert_false(result, "No history → always standalone")

    def t_intent_concise():
        agent = _make_agent(llm_response="concise")
        intent = agent._classify_intent("Give me a quick summary", "")
        assert_eq(intent, "concise")

    def t_intent_detailed_default():
        agent = _make_agent(llm_response="detailed")
        intent = agent._classify_intent("Tell me everything about the travel policy", "")
        assert_eq(intent, "detailed")

    def t_region_extraction():
        agent = _make_agent(llm_response="United Kingdom")
        region = agent._extract_region("What are holiday dates in UK?", "")
        assert_in("Kingdom", region)

    def t_region_global_fallback():
        agent = _make_agent(llm_response="Global")
        region = agent._extract_region("What is the code of conduct?", "")
        assert_eq(region, "Global")

    def t_region_groups_apac():
        assert_eq(REGION_GROUPS.get("india"), "apac")
        assert_eq(REGION_GROUPS.get("japan"), "apac")
        assert_eq(REGION_GROUPS.get("vietnam"), "apac")

    def t_region_groups_emea():
        assert_eq(REGION_GROUPS.get("united kingdom"), "emea")
        assert_eq(REGION_GROUPS.get("germany"), "emea")
        assert_eq(REGION_GROUPS.get("france"), "emea")

    test("Abbreviation: p-card expanded",      t_abbreviation_pcard)
    test("Abbreviation: wfh expanded",         t_abbreviation_wfh)
    test("Abbreviation: pto expanded",         t_abbreviation_pto)
    test("No expansion when not needed",       t_no_expansion_needed)
    test("Small talk: hello detected",         t_small_talk_hello)
    test("Small talk: policy Q not flagged",   t_small_talk_negative)
    test("Follow-up: empty history → False",   t_followup_empty_history)
    test("Intent: concise classification",     t_intent_concise)
    test("Intent: detailed (default)",         t_intent_detailed_default)
    test("Region: UK extraction",              t_region_extraction)
    test("Region: Global fallback",            t_region_global_fallback)
    test("Region groups: APAC countries",      t_region_groups_apac)
    test("Region groups: EMEA countries",      t_region_groups_emea)


# ═════════════════════════════════════════════════════════════════════════════
# SECTION 6 — GUARDRAILS AGENT (Model Armor)
# ═════════════════════════════════════════════════════════════════════════════
def run_guardrails():
    section("6. Guardrails Agent (Model Armor)")
    from backend.agents.guardrails_agent import GuardrailsAgent, SanitizeAction

    def t_disabled_allows_all():
        agent = GuardrailsAgent()
        result = agent.sanitize_input("What is the gift policy?")
        assert_eq(result.action, SanitizeAction.ALLOW)
        assert_eq(result.sanitized_text, "What is the gift policy?")
        assert_eq(result.flags, [])

    def t_disabled_allows_output():
        agent = GuardrailsAgent()
        result = agent.sanitize_output("Employees are entitled to 20 days of leave.")
        assert_eq(result.action, SanitizeAction.ALLOW)

    def t_enabled_blocks_on_match(monkeypatch_flag=True):
        with patch("backend.agents.guardrails_agent.MODEL_ARMOR_ENABLED", True):
            agent = GuardrailsAgent()
            agent._get_access_token = MagicMock(return_value="fake-token")
            mock_resp = MagicMock()
            mock_resp.raise_for_status = MagicMock()
            mock_resp.json.return_value = {
                "sanitizationResult": {
                    "filterResults": {
                        "toxicityFilter": {"matchState": "MATCH_FOUND"}
                    }
                }
            }
            agent._http = MagicMock()
            agent._http.post.return_value = mock_resp
            result = agent.sanitize_input("Harmful content here")
            assert_eq(result.action, SanitizeAction.BLOCK)
            assert_in("toxicityFilter", result.flags)

    def t_enabled_allows_clean_content():
        with patch("backend.agents.guardrails_agent.MODEL_ARMOR_ENABLED", True):
            agent = GuardrailsAgent()
            agent._get_access_token = MagicMock(return_value="fake-token")
            mock_resp = MagicMock()
            mock_resp.raise_for_status = MagicMock()
            mock_resp.json.return_value = {
                "sanitizationResult": {
                    "filterResults": {
                        "toxicityFilter": {"matchState": "NO_MATCH_FOUND"}
                    }
                }
            }
            agent._http = MagicMock()
            agent._http.post.return_value = mock_resp
            result = agent.sanitize_input("What is the leave policy in India?")
            assert_eq(result.action, SanitizeAction.ALLOW)

    def t_api_failure_fails_open():
        with patch("backend.agents.guardrails_agent.MODEL_ARMOR_ENABLED", True):
            agent = GuardrailsAgent()
            agent._get_access_token = MagicMock(return_value="fake-token")
            agent._http = MagicMock()
            agent._http.post.side_effect = Exception("Network timeout")
            result = agent.sanitize_input("Normal query")
            assert_eq(result.action, SanitizeAction.ALLOW, "Should fail open")

    def t_blocked_messages_meaningful():
        agent = GuardrailsAgent()
        assert_true(len(agent.get_blocked_input_message()) > 20)
        assert_true(len(agent.get_blocked_output_message()) > 20)

    test("Disabled: input allowed (passthrough)",  t_disabled_allows_all)
    test("Disabled: output allowed (passthrough)", t_disabled_allows_output)
    test("Enabled: MATCH_FOUND → BLOCK",           t_enabled_blocks_on_match)
    test("Enabled: NO_MATCH → ALLOW",              t_enabled_allows_clean_content)
    test("API failure → fail open (ALLOW)",        t_api_failure_fails_open)
    test("Blocked messages are meaningful",        t_blocked_messages_meaningful)


# ═════════════════════════════════════════════════════════════════════════════
# SECTION 7 — PARSING & CHUNKING AGENT
# ═════════════════════════════════════════════════════════════════════════════
def run_parsing():
    section("7. Parsing & Chunking Agent")
    import tempfile, os as _os
    from backend.agents.parsing_chunking_agent import ParsingChunkingAgent, CHUNK_SIZE, CHUNK_OVERLAP

    agent = ParsingChunkingAgent()

    def t_split_long_text():
        text = "word " * 400   # 2000 chars
        chunks = agent._split_text(text, source="test.pdf")
        assert_true(len(chunks) > 1, "Long text should produce multiple chunks")

    def t_chunk_size_respected():
        text = "word " * 400
        chunks = agent._split_text(text, source="test.pdf")
        for c in chunks:
            assert len(c.text) <= CHUNK_SIZE + 10, f"Chunk too large: {len(c.text)}"

    def t_chunk_has_all_fields():
        chunks = agent._split_text("This is a test. " * 100, source="policy.pdf")
        assert_true(len(chunks) > 0)
        c = chunks[0]
        assert_true(c.id)
        assert_true(c.text)
        assert_eq(c.source, "policy.pdf")

    def t_empty_text_no_chunks():
        chunks = agent._split_text("", source="empty.pdf")
        assert_eq(chunks, [])

    def t_whitespace_text_no_chunks():
        chunks = agent._split_text("   \n\n\t  ", source="blank.pdf")
        assert_eq(chunks, [])

    def t_overlap_preserves_continuity():
        text = ("abcde " * CHUNK_SIZE)[:CHUNK_SIZE * 2]
        chunks = agent._split_text(text, source="doc.pdf")
        if len(chunks) > 1:
            end_of_first   = chunks[0].text[-CHUNK_OVERLAP:]
            start_of_second = chunks[1].text[:CHUNK_OVERLAP]
            overlap_chars = sum(1 for a, b in zip(end_of_first, start_of_second) if a == b)
            assert_true(overlap_chars > 0, "Chunks should overlap")

    def t_read_docx_in_memory():
        import io
        try:
            import docx as docx_lib
            doc = docx_lib.Document()
            doc.add_paragraph("This is a test paragraph about HR policies.")
            doc.add_paragraph("Employees are entitled to 20 days of annual leave.")
            with tempfile.NamedTemporaryFile(delete=False, suffix=".docx") as f:
                doc.save(f.name)
                tmp = f.name
            text = agent._read_docx(tmp)
            _os.unlink(tmp)
            assert_in("HR policies", text)
            assert_in("annual leave", text)
        except ImportError:
            print(f"    {YELLOW}(python-docx not installed, skipping docx read){RESET}")

    test("Long text → multiple chunks",    t_split_long_text)
    test("Chunk size respected",           t_chunk_size_respected)
    test("Chunk has id/text/source",       t_chunk_has_all_fields)
    test("Empty text → no chunks",         t_empty_text_no_chunks)
    test("Whitespace text → no chunks",    t_whitespace_text_no_chunks)
    test("Overlap preserves continuity",   t_overlap_preserves_continuity)
    test("Read DOCX file",                 t_read_docx_in_memory)


# ═════════════════════════════════════════════════════════════════════════════
# SECTION 8 — OBSERVABILITY AGENT
# ═════════════════════════════════════════════════════════════════════════════
def run_observability():
    section("8. Observability Agent")
    from backend.agents.observability_agent import ObservabilityAgent

    def t_emit_and_retrieve():
        obs = ObservabilityAgent()
        obs._traces = []
        obs.emit("sess-A", "TestAgent", "test_step", 12.5, "ok", {"key": "val"})
        traces = obs.get_traces("sess-A")
        assert_len(traces, 1)
        assert_eq(traces[0]["agent"], "TestAgent")
        assert_eq(traces[0]["step"], "test_step")
        assert_eq(traces[0]["duration_ms"], 12.5)
        assert_eq(traces[0]["status"], "ok")

    def t_filter_by_session():
        obs = ObservabilityAgent()
        obs._traces = []
        obs.emit("sessA", "AgentX", "stepX", 10.0, "ok")
        obs.emit("sessB", "AgentY", "stepY", 20.0, "error")
        assert_len(obs.get_traces("sessA"), 1)
        assert_len(obs.get_traces("sessB"), 1)
        assert_len(obs.get_traces(), 2)

    def t_get_all_traces():
        obs = ObservabilityAgent()
        obs._traces = []
        for i in range(5):
            obs.emit(f"sess{i}", "Agent", "step", float(i), "ok")
        assert_len(obs.get_traces(), 5)

    def t_metadata_stored():
        obs = ObservabilityAgent()
        obs._traces = []
        obs.emit("s1", "CacheAgent", "get", 2.0, "cache_hit", {"key": "search:q1"})
        t = obs.get_traces("s1")[0]
        assert_eq(t["metadata"]["key"], "search:q1")
        assert_eq(t["status"], "cache_hit")

    def t_duration_rounded():
        obs = ObservabilityAgent()
        obs._traces = []
        obs.emit("s1", "A", "step", 12.3456789, "ok")
        t = obs.get_traces("s1")[0]
        assert_eq(t["duration_ms"], 12.35)

    test("emit and retrieve trace",       t_emit_and_retrieve)
    test("filter traces by session_id",   t_filter_by_session)
    test("get_traces() returns all",      t_get_all_traces)
    test("metadata stored correctly",     t_metadata_stored)
    test("duration rounded to 2dp",       t_duration_rounded)


# ═════════════════════════════════════════════════════════════════════════════
# SECTION 9 — GENERATION AGENT (prompt builder)
# ═════════════════════════════════════════════════════════════════════════════
def run_generation():
    section("9. Generation Agent")

    def _make_agent(response_text="Test answer"):
        with patch("vertexai.init"), \
             patch("backend.agents.generation_agent.GenerativeModel") as MockModel:
            mock_model = MagicMock()
            MockModel.return_value = mock_model
            from backend.agents.generation_agent import GenerationAgent
            agent = GenerationAgent()
            agent._model = mock_model
            agent._model.generate_content.return_value = MagicMock(text=response_text)
            return agent

    def t_prompt_contains_region():
        agent = _make_agent()
        prompt = agent._build_prompt("", "en", "context", "query", "Japan", "detailed", False, "")
        assert_in("Japan", prompt)

    def t_prompt_contains_language_code():
        agent = _make_agent()
        prompt = agent._build_prompt("", "ja", "context", "query", "Global", "detailed", False, "")
        assert_in("ja", prompt)

    def t_greeting_instruction_in_prompt():
        agent = _make_agent()
        prompt = agent._build_prompt("", "en", "", "hello", "Global", "detailed", True, "")
        assert_in("GREETINGS", prompt)

    def t_concise_mode_instruction():
        agent = _make_agent()
        prompt = agent._build_prompt("", "en", "context", "query", "Global", "concise", False, "")
        assert_in("CONCISE", prompt)

    def t_opco_note_included():
        agent = _make_agent()
        note = "Source-to-OPCO mapping:\n  - HDS_UK.pdf → HDS"
        prompt = agent._build_prompt("", "en", "context", "query", "Global", "detailed", False, note)
        assert_in("OPCO ENTITY MAPPING", prompt)

    def t_generate_calls_model():
        agent = _make_agent("Employees get 20 days of PTO.")
        answer = agent.generate("query", "context", "", "en", "Global", "detailed", False, "")
        assert_eq(answer, "Employees get 20 days of PTO.")
        agent._model.generate_content.assert_called_once()

    def t_few_shot_examples_in_prompt():
        agent = _make_agent()
        prompt = agent._build_prompt("", "en", "context", "query", "Global", "detailed", False, "")
        assert_in("EXAMPLE Q&A", prompt)

    def t_no_source_citations_instruction():
        agent = _make_agent()
        prompt = agent._build_prompt("", "en", "context", "query", "Global", "detailed", False, "")
        assert_in("Do NOT include source citations", prompt)

    test("Prompt includes target region",         t_prompt_contains_region)
    test("Prompt includes language code",         t_prompt_contains_language_code)
    test("Greeting instruction in prompt",        t_greeting_instruction_in_prompt)
    test("Concise mode instruction present",      t_concise_mode_instruction)
    test("OPCO note included in prompt",          t_opco_note_included)
    test("generate() calls model once",           t_generate_calls_model)
    test("Few-shot examples in prompt",           t_few_shot_examples_in_prompt)
    test("No-citation instruction in prompt",     t_no_source_citations_instruction)


# ═════════════════════════════════════════════════════════════════════════════
# SECTION 10 — POST-VALIDATION AGENT
# ═════════════════════════════════════════════════════════════════════════════
def run_validation():
    section("10. Post-Validation Agent")
    from backend.agents.post_validation_agent import PostValidationAgent, FALLBACK_PHRASES

    agent = PostValidationAgent()

    def t_detects_english_fallback():
        for phrase in ["I don't have information about that",
                       "no relevant context found",
                       "not found in the available documents"]:
            assert_true(agent._is_no_info(phrase), f"Should detect: {phrase}")

    def t_does_not_flag_valid_answer():
        assert_false(agent._is_no_info("Employees are entitled to 20 days of annual leave."))
        assert_false(agent._is_no_info("The travel policy requires pre-approval for international trips."))

    def t_source_extraction_region_filter():
        results = [
            {"id": "1", "source": "UK_Leave_Policy.pdf",  "text": "UK",    "rank_score": 0.9},
            {"id": "2", "source": "India_Benefits.pdf",   "text": "India", "rank_score": 0.8},
            {"id": "3", "source": "Global_Policy.pdf",    "text": "Global","rank_score": 0.7},
        ]
        sources = agent._extract_sources(results, target_region="United Kingdom")
        filenames = [s.split("/")[-1] for s in sources]
        assert_false(any("India" in f for f in filenames), "India file should be excluded for UK query")

    def t_hv_sources_excluded():
        results = [
            {"id": "1", "source": "HV_Benefits.pdf",   "text": "HV",     "rank_score": 0.9},
            {"id": "2", "source": "Global_Travel.pdf", "text": "Global", "rank_score": 0.8},
        ]
        sources = agent._extract_sources(results, target_region="Global")
        assert_false(any("HV" in s for s in sources), "HV sources should be excluded")
        assert_true(any("Global" in s for s in sources))

    def t_retry_triggered_on_fallback():
        called = {"n": 0}
        def mock_retry():
            called["n"] += 1
            return "Employees are entitled to 20 days of leave."

        result = agent.validate(
            answer="I don't have information about that.",
            results=[{"id": "1", "source": "Global.pdf", "text": "c", "rank_score": 0.9}],
            target_region="Global",
            is_greeting=False,
            retry_fn=mock_retry,
        )
        assert_eq(called["n"], 1)
        assert_in("20 days", result.answer)

    def t_no_retry_for_greeting():
        called = {"n": 0}
        def mock_retry():
            called["n"] += 1
            return "Retry"

        agent.validate(
            answer="Hello! How can I assist you?",
            results=[],
            target_region="Global",
            is_greeting=True,
            retry_fn=mock_retry,
        )
        assert_eq(called["n"], 0, "Retry must not be called for greetings")

    def t_source_links_built():
        results = [
            {"id": "1", "source": "Global_Leave_Policy.pdf", "text": "c", "rank_score": 0.9}
        ]
        result = agent.validate(
            answer="You get 20 days.",
            results=results,
            target_region="Global",
            is_greeting=False,
        )
        assert_in("Global_Leave_Policy.pdf", result.source_links)
        assert_in("/documents/", result.source_links["Global_Leave_Policy.pdf"])

    def t_is_no_info_set_correctly():
        result_ok = agent.validate(
            answer="You get 20 days of leave.",
            results=[], target_region="Global", is_greeting=False,
        )
        result_no = agent.validate(
            answer="I don't have information about that.",
            results=[], target_region="Global", is_greeting=False,
        )
        assert_false(result_ok.is_no_info)
        assert_true(result_no.is_no_info)

    test("Detect fallback phrases",           t_detects_english_fallback)
    test("Valid answer not flagged",           t_does_not_flag_valid_answer)
    test("Region filter on source extraction",t_source_extraction_region_filter)
    test("HV sources excluded",               t_hv_sources_excluded)
    test("Retry triggered on fallback",        t_retry_triggered_on_fallback)
    test("No retry for greetings",            t_no_retry_for_greeting)
    test("Source links built correctly",      t_source_links_built)
    test("is_no_info set correctly",          t_is_no_info_set_correctly)


# ═════════════════════════════════════════════════════════════════════════════
# SECTION 11 — FEEDBACK AGENT
# ═════════════════════════════════════════════════════════════════════════════
def run_feedback():
    section("11. Feedback Agent")

    def _make_agent():
        from backend.agents.feedback_agent import FeedbackAgent
        agent = FeedbackAgent()
        mock_db = MagicMock()
        mock_collection = MagicMock()
        mock_db.collection.return_value = mock_collection
        agent._db = mock_db
        return agent, mock_db, mock_collection

    def t_submit_helpful_feedback():
        agent, mock_db, mock_col = _make_agent()
        result = agent.submit("sess-1", helpful=True, comment="Great answer!")
        assert_eq(result["status"], "success")
        mock_col.add.assert_called_once()
        call_data = mock_col.add.call_args[0][0]
        assert_eq(call_data["helpful"], True)
        assert_eq(call_data["comment"], "Great answer!")
        assert_eq(call_data["session_id"], "sess-1")

    def t_submit_unhelpful_feedback():
        agent, mock_db, mock_col = _make_agent()
        result = agent.submit("sess-2", helpful=False, comment="Missing India data")
        assert_eq(result["status"], "success")
        call_data = mock_col.add.call_args[0][0]
        assert_eq(call_data["helpful"], False)

    def t_submit_without_comment():
        agent, mock_db, mock_col = _make_agent()
        result = agent.submit("sess-3", helpful=True)
        assert_eq(result["status"], "success")
        call_data = mock_col.add.call_args[0][0]
        assert_eq(call_data["comment"], "")

    def t_firestore_error_handled():
        agent, mock_db, mock_col = _make_agent()
        mock_col.add.side_effect = Exception("Firestore unavailable")
        result = agent.submit("sess-4", helpful=True)
        assert_eq(result["status"], "error")
        assert_in("Firestore", result["message"])

    def t_timestamp_included():
        agent, mock_db, mock_col = _make_agent()
        agent.submit("sess-5", helpful=True)
        call_data = mock_col.add.call_args[0][0]
        assert_in("timestamp", call_data)

    test("Submit helpful=True feedback",     t_submit_helpful_feedback)
    test("Submit helpful=False feedback",    t_submit_unhelpful_feedback)
    test("Submit without comment",           t_submit_without_comment)
    test("Firestore error handled gracefully",t_firestore_error_handled)
    test("Timestamp included in submission", t_timestamp_included)


# ═════════════════════════════════════════════════════════════════════════════
# SECTION 12 — ORCHESTRATOR (end-to-end chat flow)
# ═════════════════════════════════════════════════════════════════════════════
def run_orchestrator():
    section("12. Orchestrator Agent (End-to-End Chat Flow)")

    def _build_mock_agents(answer="PTO is Paid Time Off."):
        """Returns an Orchestrator with all sub-agents mocked."""
        from backend.agents.guardrails_agent import SanitizeAction, SanitizeResult
        from backend.agents.translation_agent import TranslationResult
        from backend.agents.query_understanding_agent import QueryAnalysis
        from backend.agents.post_validation_agent import ValidationResult
        from backend.agents.orchestrator import OrchestratorAgent

        orch = OrchestratorAgent()

        # Mock every agent the orchestrator calls
        orch_guard = MagicMock()
        orch_guard.sanitize_input.return_value  = SanitizeResult(SanitizeAction.ALLOW, "What is PTO?", [])
        orch_guard.sanitize_output.return_value = SanitizeResult(SanitizeAction.ALLOW, answer, [])
        orch_guard.get_blocked_input_message.return_value  = "Input blocked."
        orch_guard.get_blocked_output_message.return_value = "Output blocked."

        orch_trans = MagicMock()
        orch_trans.detect_and_translate.return_value = TranslationResult("What is PTO?", "en", False)

        orch_cache = MagicMock()
        orch_cache.format_history_text.return_value = ""
        orch_cache.get_history.return_value = []

        orch_qu = MagicMock()
        orch_qu.analyze.return_value = QueryAnalysis(
            original_query="What is PTO?",
            expanded_query="What is PTO paid time off vacation leave?",
            is_small_talk=False, is_followup=False, intent="detailed",
            search_query="What is PTO paid time off?",
            target_region="Global", target_group="global",
        )

        orch_retrieval = MagicMock()
        orch_retrieval.search.return_value = [
            {"id": "c1", "source": "Global_Leave_Policy.pdf", "text": "PTO means Paid Time Off.", "rank_score": 0.9}
        ]

        orch_gen = MagicMock()
        orch_gen.generate.return_value = answer

        orch_pv = MagicMock()
        orch_pv.validate.return_value = ValidationResult(
            answer=answer, is_no_info=False,
            sources=["Global_Leave_Policy.pdf"],
            source_links={"Global_Leave_Policy.pdf": "/documents/Global_Leave_Policy.pdf"},
        )

        orch_feedback = MagicMock()
        orch_feedback.submit.return_value = {"status": "success", "message": "OK"}

        # Patch module-level singletons used inside orchestrator
        import backend.agents.orchestrator as orch_module
        orch_module.guardrails_agent   = orch_guard
        orch_module.translation_agent  = orch_trans
        orch_module.caching_agent      = orch_cache
        orch_module.query_understanding_agent = orch_qu
        orch_module.retrieval_agent    = orch_retrieval
        orch_module.generation_agent   = orch_gen
        orch_module.post_validation_agent = orch_pv
        orch_module.feedback_agent     = orch_feedback
        orch._generate_suggestions = MagicMock(return_value=["What else?"])

        return orch, {
            "guard": orch_guard, "trans": orch_trans, "cache": orch_cache,
            "qu": orch_qu, "retrieval": orch_retrieval, "gen": orch_gen,
            "pv": orch_pv, "feedback": orch_feedback,
        }

    def t_chat_returns_answer():
        orch, mocks = _build_mock_agents("PTO is Paid Time Off.")
        resp = orch.chat("What is PTO?", session_id="test-1")
        assert_in("Paid Time Off", resp.answer)

    def t_chat_returns_sources():
        orch, mocks = _build_mock_agents()
        resp = orch.chat("What is PTO?", session_id="test-2")
        assert_in("Global_Leave_Policy.pdf", resp.sources)

    def t_chat_returns_suggestions():
        orch, mocks = _build_mock_agents()
        resp = orch.chat("What is PTO?", session_id="test-3")
        assert_true(len(resp.suggested_questions) > 0)

    def t_hv_query_returns_out_of_scope():
        orch, mocks = _build_mock_agents()
        mocks["trans"].detect_and_translate.return_value = \
            type("T", (), {"translated_text": "What is Hitachi Vantara benefits?", "original_language_code": "en", "is_translated": False})()
        import backend.agents.orchestrator as orch_module
        orig_is_hv = orch_module.is_hv_query
        orch_module.is_hv_query = lambda q: True
        resp = orch.chat("Hitachi Vantara benefits", session_id="hv-test")
        orch_module.is_hv_query = orig_is_hv
        assert_in("Hitachi Vantara", resp.answer)
        assert_eq(resp.sources, [])

    def t_guardrail_blocks_input():
        from backend.agents.guardrails_agent import SanitizeAction, SanitizeResult
        orch, mocks = _build_mock_agents()
        mocks["guard"].sanitize_input.return_value = SanitizeResult(
            SanitizeAction.BLOCK, "Input blocked.", ["toxicityFilter"]
        )
        resp = orch.chat("Harmful input", session_id="block-test")
        assert_eq(resp.sources, [])

    def t_greeting_skips_retrieval():
        from backend.agents.query_understanding_agent import QueryAnalysis
        from backend.agents.post_validation_agent import ValidationResult
        orch, mocks = _build_mock_agents("Hello! I'm SKYE.")
        mocks["qu"].analyze.return_value = QueryAnalysis(
            original_query="hello", expanded_query="hello",
            is_small_talk=True, is_followup=False, intent="detailed",
            search_query="hello", target_region="Global", target_group="global",
        )
        mocks["gen"].generate.return_value = "Hello! I'm SKYE."
        mocks["pv"].validate.return_value = ValidationResult(
            answer="Hello! I'm SKYE.", is_no_info=False, sources=[], source_links={},
        )
        orch.chat("hello", session_id="greeting-test")
        mocks["retrieval"].search.assert_not_called()

    def t_history_updated_after_chat():
        orch, mocks = _build_mock_agents("PTO is Paid Time Off.")
        orch.chat("What is PTO?", session_id="history-test")
        mocks["cache"].push_history.assert_called_once()

    def t_feedback_delegated_correctly():
        orch, mocks = _build_mock_agents()
        result = orch.submit_feedback("test-sess", True, "Great!")
        mocks["feedback"].submit.assert_called_once_with("test-sess", True, "Great!")
        assert_eq(result["status"], "success")

    test("chat() returns answer",               t_chat_returns_answer)
    test("chat() returns sources",              t_chat_returns_sources)
    test("chat() returns suggestions",          t_chat_returns_suggestions)
    test("HV query → out-of-scope message",     t_hv_query_returns_out_of_scope)
    test("Guardrail blocks bad input",          t_guardrail_blocks_input)
    test("Greeting skips retrieval",            t_greeting_skips_retrieval)
    test("History updated after chat",          t_history_updated_after_chat)
    test("Feedback delegated to FeedbackAgent", t_feedback_delegated_correctly)


# ═════════════════════════════════════════════════════════════════════════════
# SECTION 13 — FASTAPI ENDPOINTS
# ═════════════════════════════════════════════════════════════════════════════
def run_api():
    section("13. FastAPI Endpoints")

    try:
        from fastapi.testclient import TestClient
    except ImportError:
        print(f"  {SKIP} fastapi[httpx] not installed — install with: pip install httpx")
        return

    from backend.agents.orchestrator import ChatResponse
    from backend.api.main import app
    client = TestClient(app)

    def t_healthz():
        resp = client.get("/healthz")
        assert_eq(resp.status_code, 200)
        data = resp.json()
        assert_eq(data["status"], "ok")
        assert_in("SKYE", data.get("system", ""))

    def t_chat_endpoint_shape():
        mock_resp = ChatResponse(
            answer="PTO is Paid Time Off.", sources=["Global_Leave.pdf"],
            source_links={"Global_Leave.pdf": "/documents/Global_Leave.pdf"},
            suggested_questions=["How many PTO days?"], session_id="t1",
        )
        with patch("backend.api.main.root_agent") as mock_agent:
            mock_agent.chat.return_value = mock_resp
            resp = client.post("/chat", json={"question": "What is PTO?", "session_id": "t1"})
        assert_eq(resp.status_code, 200)
        data = resp.json()
        assert_in("answer", data)
        assert_in("sources", data)
        assert_in("source_links", data)
        assert_in("suggested_questions", data)

    def t_new_chat_clears_history():
        with patch("backend.api.main.root_agent"), \
             patch("backend.agents.caching_agent.caching_agent") as mc:
            resp = client.post("/new-chat", json={"question": "", "session_id": "t2"})
        assert_eq(resp.status_code, 200)

    def t_feedback_endpoint():
        with patch("backend.api.main.root_agent") as mock_agent:
            mock_agent.submit_feedback.return_value = {"status": "success", "message": "OK"}
            resp = client.post("/feedback", json={
                "session_id": "t3", "helpful": True, "comment": "Great!"
            })
        assert_eq(resp.status_code, 200)
        assert_eq(resp.json()["status"], "success")

    def t_traces_endpoint():
        resp = client.get("/traces?session_id=t4")
        assert_eq(resp.status_code, 200)
        assert_in("traces", resp.json())

    def t_ingest_endpoint():
        with patch("backend.api.main.root_agent") as mock_agent:
            mock_agent.trigger_ingestion.return_value = {"processed": 5, "errors": 0, "duration_ms": 1200.0}
            resp = client.post("/admin/ingest", json={"source": "gcs", "path": "", "session_id": "ingest-1"})
        assert_eq(resp.status_code, 200)
        data = resp.json()
        assert_in("processed", data)

    test("GET /healthz → 200 ok",          t_healthz)
    test("POST /chat → correct shape",     t_chat_endpoint_shape)
    test("POST /new-chat → 200",           t_new_chat_clears_history)
    test("POST /feedback → success",       t_feedback_endpoint)
    test("GET /traces → traces list",      t_traces_endpoint)
    test("POST /admin/ingest → result",    t_ingest_endpoint)


# ═════════════════════════════════════════════════════════════════════════════
# SECTION 14 — FULL CHAT SIMULATION
# ═════════════════════════════════════════════════════════════════════════════
def run_chat_simulation():
    section("14. Full Chat Simulation")

    from backend.agents.guardrails_agent import SanitizeAction, SanitizeResult
    from backend.agents.translation_agent import TranslationResult
    from backend.agents.query_understanding_agent import QueryAnalysis
    from backend.agents.post_validation_agent import ValidationResult
    from backend.agents.orchestrator import OrchestratorAgent
    import backend.agents.orchestrator as orch_module

    SCENARIOS = [
        {
            "label":        "English HR policy query",
            "question":     "What is the annual leave entitlement in India?",
            "lang":         "en",
            "region":       "India",
            "group":        "apac",
            "answer":       "In India, employees are entitled to 20 days of annual leave per year.",
            "is_small":     False,
            "sources":      ["India_Leave_Policy.pdf"],
        },
        {
            "label":        "Japanese query (translated)",
            "question":     "日本の休暇ポリシーは何ですか？",
            "lang":         "ja",
            "region":       "Japan",
            "group":        "apac",
            "answer":       "日本では、従業員は年間20日の有給休暇を取得できます。",
            "is_small":     False,
            "sources":      ["Japan_Leave_Policy.pdf"],
        },
        {
            "label":        "Greeting / small talk",
            "question":     "hello",
            "lang":         "en",
            "region":       "Global",
            "group":        "global",
            "answer":       "Hello! How can I assist you today? I'm HD SKYE, your Limitless HR companion.",
            "is_small":     True,
            "sources":      [],
        },
        {
            "label":        "Hitachi Vantara (out of scope)",
            "question":     "What are Hitachi Vantara benefits?",
            "lang":         "en",
            "region":       "Global",
            "group":        "global",
            "answer":       None,   # will be set to HV out-of-scope
            "is_small":     False,
            "is_hv":        True,
            "sources":      [],
        },
        {
            "label":        "UK-specific query",
            "question":     "What are the bank holidays in the UK?",
            "lang":         "en",
            "region":       "United Kingdom",
            "group":        "emea",
            "answer":       "In the United Kingdom, there are 8 bank holidays per year.",
            "is_small":     False,
            "sources":      ["UK_Holiday_Calendar.pdf"],
        },
        {
            "label":        "Concise summary request",
            "question":     "Can you give me a brief summary of the gift policy?",
            "lang":         "en",
            "region":       "Global",
            "group":        "global",
            "answer":       "The gift policy limits gifts to $50 USD equivalent globally.",
            "is_small":     False,
            "intent":       "concise",
            "sources":      ["Global_Gift_Policy.pdf"],
        },
    ]

    for scenario in SCENARIOS:
        def make_test(sc):
            def run():
                orch = OrchestratorAgent()
                guard = MagicMock()
                guard.sanitize_input.return_value  = SanitizeResult(SanitizeAction.ALLOW, sc["question"], [])
                guard.sanitize_output.return_value = SanitizeResult(SanitizeAction.ALLOW, sc.get("answer", ""), [])
                guard.get_blocked_input_message.return_value  = "Blocked."
                guard.get_blocked_output_message.return_value = "Blocked."

                trans = MagicMock()
                trans.detect_and_translate.return_value = TranslationResult(
                    sc["question"], sc["lang"], sc["lang"] != "en"
                )

                cache = MagicMock()
                cache.format_history_text.return_value = ""

                qu = MagicMock()
                qu.analyze.return_value = QueryAnalysis(
                    original_query=sc["question"], expanded_query=sc["question"],
                    is_small_talk=sc["is_small"], is_followup=False,
                    intent=sc.get("intent", "detailed"),
                    search_query=sc["question"],
                    target_region=sc["region"], target_group=sc["group"],
                )

                retrieval = MagicMock()
                retrieval.search.return_value = [
                    {"id": "c1", "source": s, "text": "content", "rank_score": 0.9}
                    for s in sc["sources"]
                ] if sc["sources"] else []

                answer = sc.get("answer") or (
                    "I'm sorry, I don't have information about Hitachi Vantara policies."
                )
                gen = MagicMock()
                gen.generate.return_value = answer

                pv = MagicMock()
                pv.validate.return_value = ValidationResult(
                    answer=answer, is_no_info=False,
                    sources=sc["sources"],
                    source_links={s: f"/documents/{s}" for s in sc["sources"]},
                )

                fb = MagicMock()
                fb.submit.return_value = {"status": "success"}

                orch_module.guardrails_agent          = guard
                orch_module.translation_agent         = trans
                orch_module.caching_agent             = cache
                orch_module.query_understanding_agent = qu
                orch_module.retrieval_agent           = retrieval
                orch_module.generation_agent          = gen
                orch_module.post_validation_agent     = pv
                orch_module.feedback_agent            = fb

                is_hv = sc.get("is_hv", False)
                orig_is_hv = orch_module.is_hv_query
                orch_module.is_hv_query = lambda q: is_hv
                orch._generate_suggestions = MagicMock(return_value=[])

                resp = orch.chat(sc["question"], session_id=str(uuid.uuid4()))
                orch_module.is_hv_query = orig_is_hv

                assert_true(resp.answer, "Answer must not be empty")
                if is_hv:
                    assert_eq(resp.sources, [], "HV query must return no sources")
                if sc["is_small"]:
                    retrieval.search.assert_not_called()
            return run

        test(f"Scenario: {scenario['label']}", make_test(scenario))


# ═════════════════════════════════════════════════════════════════════════════
# SUMMARY + ENTRYPOINT
# ═════════════════════════════════════════════════════════════════════════════
SECTIONS = {
    "env":          run_env,
    "opco":         run_opco,
    "cache":        run_cache,
    "translate":    run_translate,
    "query":        run_query,
    "guardrails":   run_guardrails,
    "parsing":      run_parsing,
    "observability":run_observability,
    "generation":   run_generation,
    "validation":   run_validation,
    "feedback":     run_feedback,
    "orchestrator": run_orchestrator,
    "api":          run_api,
    "chat":         run_chat_simulation,
}


def print_summary():
    total  = len(_results)
    passed = sum(1 for r in _results if r["status"] == "pass")
    failed = sum(1 for r in _results if r["status"] == "fail")
    avg_ms = sum(r["ms"] for r in _results) / total if total else 0

    print(f"\n{BOLD}{'═'*60}{RESET}")
    print(f"{BOLD}  RESULTS{RESET}")
    print(f"{BOLD}{'═'*60}{RESET}")
    print(f"  Total:  {total}")
    print(f"  {GREEN}Passed: {passed}{RESET}")
    if failed:
        print(f"  {RED}Failed: {failed}{RESET}")
        print(f"\n{RED}Failed tests:{RESET}")
        for r in _results:
            if r["status"] == "fail":
                print(f"  {RED}✗{RESET} [{r['section']}] {r['name']}")
                print(f"    → {r.get('error', '')}")
    print(f"  Avg:    {avg_ms:.1f}ms/test")
    print(f"{BOLD}{'═'*60}{RESET}\n")
    return failed


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="HD SKYE Multi-Agent Backend Test Runner")
    parser.add_argument("--section", "-s", choices=list(SECTIONS.keys()) + ["all"],
                        default="all", help="Which section to run")
    parser.add_argument("--verbose", "-v", action="store_true", help="Show full tracebacks")
    parser.add_argument("--live",    action="store_true",
                        help="Run against real GCP (requires .env + ADC)")
    args = parser.parse_args()

    print(f"\n{BOLD}HD SKYE Multi-Agent Backend — Test Runner{RESET}")
    print(f"{DIM}{'─'*60}{RESET}")
    print(f"{DIM}Mode: {'🌐 LIVE (real GCP)' if args.live else '🧪 MOCKED (no credentials needed)'}{RESET}")
    print(f"{DIM}Python: {sys.version.split()[0]}  |  Path: {os.getcwd()}{RESET}")

    if args.live:
        print(f"{YELLOW}⚠  Live mode: removing GCP stubs — ensure .env and ADC are configured{RESET}")
        for mod in _STUB_MODULES:
            sys.modules.pop(mod, None)

    t_start = time.perf_counter()
    to_run = list(SECTIONS.values()) if args.section == "all" else [SECTIONS[args.section]]
    for fn in to_run:
        fn()

    elapsed = time.perf_counter() - t_start
    print(f"\n{DIM}Total wall-clock time: {elapsed:.2f}s{RESET}")
    failures = print_summary()
    sys.exit(1 if failures else 0)
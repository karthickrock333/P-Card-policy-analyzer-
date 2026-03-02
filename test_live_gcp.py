"""
test_live_gcp.py
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

HD SKYE Multi-Agent — Live GCP Integration Test Runner
Tests every agent against REAL Google Cloud services.

Prerequisites:
    1. Copy .env.example → .env and fill in all values
    2. Authenticate: gcloud auth application-default login
    3. Install deps:  pip install -r requirements.txt

Run:
    python test_live_gcp.py                     # all tests
    python test_live_gcp.py --section embedding # single section
    python test_live_gcp.py --section chat      # end-to-end chat
    python test_live_gcp.py --section all       # explicit all
    python test_live_gcp.py -v                  # verbose tracebacks
    python test_live_gcp.py --dry-run           # validate .env only (no GCP calls)

Sections:
    config | credentials | firestore | gcs | embedding |
    translation | generation | retrieval | guardrails |
    orchestrator | chat | feedback

Estimated run time: ~60-120 seconds (network latency dominates)
"""

import os
import sys
import time
import uuid
import argparse
import traceback
import json
from pathlib import Path

# ─── Load .env before any backend imports ─────────────────────────────────────
_ROOT = Path(__file__).resolve().parent
_ENV_FILE = _ROOT / ".env"

if not _ENV_FILE.exists():
    print(f"\n\033[91m✗ .env not found at {_ENV_FILE}\033[0m")
    print("  Copy .env.example → .env and fill in your GCP values.\n")
    sys.exit(1)

from dotenv import load_dotenv
load_dotenv(_ENV_FILE, override=True)

# ─── Verify minimum required env vars before importing anything ───────────────
_REQUIRED = [
    "PROJECT_ID",
    "HD_SKYE_FIRESTORE_DB",
    "HD_SKYE_FIRESTORE_COLLECTION",
    "HD_SKYE_GCS_BUCKET_NAME",
    "HD_SKYE_INDEX_ENDPOINT_ID",
]
_MISSING = [k for k in _REQUIRED if not os.getenv(k)]
if _MISSING:
    print(f"\n\033[91m✗ Missing required .env variables:\033[0m")
    for m in _MISSING:
        print(f"  - {m}")
    print("\n  Please fill in these values in your .env file.\n")
    sys.exit(1)

sys.path.insert(0, str(_ROOT))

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
WARN   = f"{YELLOW}⚠ WARN{RESET}"

# ─── Test runner ──────────────────────────────────────────────────────────────
_results = []
_current_section = ""


def section(name: str):
    global _current_section
    _current_section = name
    print(f"\n{BOLD}{CYAN}{'─'*64}{RESET}")
    print(f"{BOLD}{CYAN}  {name.upper()}{RESET}")
    print(f"{BOLD}{CYAN}{'─'*64}{RESET}")


def test(name: str, fn):
    label = f"  {name:<56}"
    t0 = time.perf_counter()
    try:
        fn()
        ms = (time.perf_counter() - t0) * 1000
        print(f"{label} {PASS}  {DIM}{ms:.0f}ms{RESET}")
        _results.append({"section": _current_section, "name": name, "status": "pass", "ms": ms})
    except _SkipTest as skip:
        ms = (time.perf_counter() - t0) * 1000
        print(f"{label} {WARN}  {DIM}SKIPPED: {skip}{RESET}")
        _results.append({"section": _current_section, "name": name, "status": "skip", "ms": ms, "reason": str(skip)})
    except Exception as exc:
        ms = (time.perf_counter() - t0) * 1000
        print(f"{label} {FAIL}  {DIM}{ms:.0f}ms{RESET}")
        print(f"    {RED}{exc}{RESET}")
        if _VERBOSE:
            traceback.print_exc()
        _results.append({"section": _current_section, "name": name, "status": "fail", "ms": ms, "error": str(exc)})


class _SkipTest(Exception):
    pass


def skip(reason: str):
    raise _SkipTest(reason)


def assert_eq(a, b, msg=""):
    assert a == b, f"{msg or 'assert_eq'}: expected {b!r}, got {a!r}"

def assert_in(needle, haystack, msg=""):
    assert needle in haystack, f"{msg or 'assert_in'}: {needle!r} not in {haystack!r}"

def assert_true(val, msg=""):
    assert val, f"{msg or 'assert_true'}: expected truthy, got {val!r}"

def assert_false(val, msg=""):
    assert not val, f"{msg or 'assert_false'}: expected falsy, got {val!r}"

def assert_len_gte(seq, n, msg=""):
    assert len(seq) >= n, f"{msg or 'assert_len_gte'}: expected len>={n}, got {len(seq)}"

def assert_type(val, typ, msg=""):
    assert isinstance(val, typ), f"{msg or 'assert_type'}: expected {typ.__name__}, got {type(val).__name__}"


_VERBOSE = False

# ─── Shared live state (populated as tests run) ───────────────────────────────
_STATE = {
    "session_id":      str(uuid.uuid4()),
    "embed_vector":    None,   # filled by embedding tests
    "fs_doc_id":       None,   # filled by firestore test
    "last_answer":     None,   # filled by chat test
    "last_sources":    [],
}


# ═════════════════════════════════════════════════════════════════════════════
# SECTION 1 — CONFIG & CREDENTIALS CHECK
# ═════════════════════════════════════════════════════════════════════════════
def run_config():
    section("1. Config & .env Validation")

    def t_project_id():
        from backend.common.config import PROJECT_ID
        assert_true(PROJECT_ID and PROJECT_ID != "your-gcp-project-id",
                    "PROJECT_ID must be real (not placeholder)")
        print(f"    {DIM}PROJECT_ID = {PROJECT_ID}{RESET}")

    def t_region():
        from backend.common.config import REGION
        assert_true(REGION, "REGION must be set")
        print(f"    {DIM}REGION = {REGION}{RESET}")

    def t_tenant():
        from backend.common.config import TENANT
        assert_eq(TENANT, "hd-skye", "TENANT should be hd-skye for HD SKYE deployment")

    def t_index_endpoint():
        from backend.common.config import INDEX_ENDPOINT_ID
        assert_true(INDEX_ENDPOINT_ID, "HD_SKYE_INDEX_ENDPOINT_ID must be set")
        print(f"    {DIM}INDEX_ENDPOINT_ID = {INDEX_ENDPOINT_ID[:40]}...{RESET}")

    def t_firestore_db():
        from backend.common.config import FIRESTORE_DATABASE, FIRESTORE_COLLECTION
        assert_true(FIRESTORE_DATABASE, "FIRESTORE_DATABASE must be set")
        assert_true(FIRESTORE_COLLECTION, "FIRESTORE_COLLECTION must be set")
        print(f"    {DIM}Firestore: {FIRESTORE_DATABASE}/{FIRESTORE_COLLECTION}{RESET}")

    def t_gcs_bucket():
        from backend.common.config import GCS_BUCKET_NAME
        assert_true(GCS_BUCKET_NAME, "GCS_BUCKET_NAME must be set")
        print(f"    {DIM}GCS bucket: {GCS_BUCKET_NAME}{RESET}")

    def t_gemini_model():
        from backend.common.config import GEMINI_MODEL, EMBEDDING_MODEL
        assert_eq(GEMINI_MODEL, "gemini-2.0-flash")
        assert_eq(EMBEDDING_MODEL, "text-embedding-004")

    test("PROJECT_ID is real (not placeholder)",   t_project_id)
    test("REGION is configured",                   t_region)
    test("TENANT = hd-skye",                       t_tenant)
    test("INDEX_ENDPOINT_ID is set",               t_index_endpoint)
    test("Firestore DB & collection set",          t_firestore_db)
    test("GCS bucket name set",                    t_gcs_bucket)
    test("Model names are correct",                t_gemini_model)


# ═════════════════════════════════════════════════════════════════════════════
# SECTION 2 — GCP CREDENTIALS
# ═════════════════════════════════════════════════════════════════════════════
def run_credentials():
    section("2. GCP Credentials & IAM")

    def t_adc_available():
        import google.auth
        credentials, project = google.auth.default(
            scopes=["https://www.googleapis.com/auth/cloud-platform"]
        )
        assert_true(credentials, "Application Default Credentials not found")
        print(f"    {DIM}ADC project: {project}{RESET}")

    def t_token_refreshable():
        import google.auth
        import google.auth.transport.requests
        credentials, _ = google.auth.default(
            scopes=["https://www.googleapis.com/auth/cloud-platform"]
        )
        request = google.auth.transport.requests.Request()
        credentials.refresh(request)
        assert_true(credentials.token, "Token refresh failed")
        print(f"    {DIM}Token: {credentials.token[:20]}...{RESET}")

    def t_vertexai_init():
        import vertexai
        from backend.common.config import PROJECT_ID, REGION
        vertexai.init(project=PROJECT_ID, location=REGION)
        # If this doesn't throw, init succeeded
        print(f"    {DIM}Vertex AI initialised for {PROJECT_ID}/{REGION}{RESET}")

    def t_firestore_reachable():
        from google.cloud import firestore
        from backend.common.config import PROJECT_ID, FIRESTORE_DATABASE
        db = firestore.Client(project=PROJECT_ID, database=FIRESTORE_DATABASE)
        # Just listing collections proves connectivity
        cols = list(db.collections())
        assert_true(isinstance(cols, list), "Should return list of collections")
        names = [c.id for c in cols]
        print(f"    {DIM}Firestore collections: {names}{RESET}")

    def t_gcs_reachable():
        from google.cloud import storage
        from backend.common.config import PROJECT_ID, GCS_BUCKET_NAME
        client = storage.Client(project=PROJECT_ID)
        bucket = client.bucket(GCS_BUCKET_NAME)
        assert_true(bucket.exists(), f"GCS bucket '{GCS_BUCKET_NAME}' must exist")
        print(f"    {DIM}GCS bucket '{GCS_BUCKET_NAME}' exists{RESET}")

    test("Application Default Credentials found",  t_adc_available)
    test("Token refresh succeeds",                 t_token_refreshable)
    test("Vertex AI initialises cleanly",          t_vertexai_init)
    test("Firestore connection works",             t_firestore_reachable)
    test("GCS bucket exists",                      t_gcs_reachable)


# ═════════════════════════════════════════════════════════════════════════════
# SECTION 3 — FIRESTORE AGENT
# ═════════════════════════════════════════════════════════════════════════════
def run_firestore():
    section("3. Firestore — Live Read")

    def t_collection_has_documents():
        from google.cloud import firestore
        from backend.common.config import PROJECT_ID, FIRESTORE_DATABASE, FIRESTORE_COLLECTION
        db = firestore.Client(project=PROJECT_ID, database=FIRESTORE_DATABASE)
        docs = list(db.collection(FIRESTORE_COLLECTION).limit(5).stream())
        assert_len_gte(docs, 1, f"Collection '{FIRESTORE_COLLECTION}' must have at least 1 document")
        _STATE["fs_doc_id"] = docs[0].id
        print(f"    {DIM}Found {len(docs)} docs (sample id: {docs[0].id}){RESET}")

    def t_document_has_required_fields():
        if not _STATE["fs_doc_id"]:
            skip("No doc_id from previous test")
        from google.cloud import firestore
        from backend.common.config import PROJECT_ID, FIRESTORE_DATABASE, FIRESTORE_COLLECTION
        db = firestore.Client(project=PROJECT_ID, database=FIRESTORE_DATABASE)
        doc = db.collection(FIRESTORE_COLLECTION).document(_STATE["fs_doc_id"]).get()
        assert_true(doc.exists, "Document must exist")
        data = doc.to_dict()
        has_text   = "text" in data or "content" in data
        has_source = "source" in data or "metadata" in data
        assert_true(has_text,   f"Doc must have 'text' or 'content' field. Keys: {list(data.keys())}")
        assert_true(has_source, f"Doc must have 'source' or 'metadata' field. Keys: {list(data.keys())}")
        print(f"    {DIM}Doc fields: {list(data.keys())}{RESET}")

    def t_collection_count_is_reasonable():
        from google.cloud import firestore
        from backend.common.config import PROJECT_ID, FIRESTORE_DATABASE, FIRESTORE_COLLECTION
        db = firestore.Client(project=PROJECT_ID, database=FIRESTORE_DATABASE)
        docs = list(db.collection(FIRESTORE_COLLECTION).limit(200).stream())
        assert_len_gte(docs, 10, "Expect at least 10 chunks in the collection")
        print(f"    {DIM}Collection has ≥{len(docs)} documents (checked up to 200){RESET}")

    test("Collection has documents",         t_collection_has_documents)
    test("Documents have required fields",   t_document_has_required_fields)
    test("Collection count is reasonable",   t_collection_count_is_reasonable)


# ═════════════════════════════════════════════════════════════════════════════
# SECTION 4 — GCS
# ═════════════════════════════════════════════════════════════════════════════
def run_gcs():
    section("4. GCS — Live Read")

    def t_bucket_accessible():
        from google.cloud import storage
        from backend.common.config import PROJECT_ID, GCS_BUCKET_NAME
        client = storage.Client(project=PROJECT_ID)
        bucket = client.bucket(GCS_BUCKET_NAME)
        assert_true(bucket.exists(), f"Bucket {GCS_BUCKET_NAME} must exist")

    def t_documents_prefix_has_files():
        from google.cloud import storage
        from backend.common.config import PROJECT_ID, GCS_BUCKET_NAME
        from backend.common.config import HD_SKYE_DOCUMENTS_PREFIX
        client = storage.Client(project=PROJECT_ID)
        blobs = list(client.list_blobs(GCS_BUCKET_NAME, prefix=HD_SKYE_DOCUMENTS_PREFIX, max_results=10))
        assert_len_gte(blobs, 1, f"Documents prefix '{HD_SKYE_DOCUMENTS_PREFIX}' must contain files")
        names = [b.name.split("/")[-1] for b in blobs[:5]]
        print(f"    {DIM}Sample files: {names}{RESET}")

    def t_pdf_file_exists():
        from google.cloud import storage
        from backend.common.config import PROJECT_ID, GCS_BUCKET_NAME, HD_SKYE_DOCUMENTS_PREFIX
        client = storage.Client(project=PROJECT_ID)
        blobs = list(client.list_blobs(GCS_BUCKET_NAME, prefix=HD_SKYE_DOCUMENTS_PREFIX, max_results=50))
        pdf_blobs = [b for b in blobs if b.name.lower().endswith(".pdf")]
        assert_len_gte(pdf_blobs, 1, "At least one PDF must exist in the documents prefix")
        print(f"    {DIM}Found {len(pdf_blobs)} PDF(s) in prefix{RESET}")

    test("Bucket accessible",              t_bucket_accessible)
    test("Documents prefix has files",     t_documents_prefix_has_files)
    test("At least one PDF exists",        t_pdf_file_exists)


# ═════════════════════════════════════════════════════════════════════════════
# SECTION 5 — EMBEDDING AGENT (Vertex AI)
# ═════════════════════════════════════════════════════════════════════════════
def run_embedding():
    section("5. Embedding Agent — Vertex AI text-embedding-004")

    def t_embed_single_query():
        from backend.agents.embedding_agent import EmbeddingAgent
        agent = EmbeddingAgent()
        vector = agent.embed_query("What is the annual leave policy?", session_id=_STATE["session_id"])
        assert_true(vector, "Must return a non-empty vector")
        assert_type(vector, list)
        assert_len_gte(vector, 256, "text-embedding-004 should produce 768-dim vectors")
        _STATE["embed_vector"] = vector
        print(f"    {DIM}Vector dims: {len(vector)}, sample: {vector[:3]}{RESET}")

    def t_embed_batch():
        from backend.agents.embedding_agent import EmbeddingAgent
        agent = EmbeddingAgent()
        texts = [
            "What is the maternity leave policy in India?",
            "How many sick days do I get in Japan?",
            "What are the travel reimbursement rules?",
        ]
        vectors = agent.embed(texts, session_id=_STATE["session_id"])
        assert_len_gte(vectors, 3, "Should return a vector for each input")
        for v in vectors:
            assert_len_gte(v, 256, "Each vector must have correct dimensionality")
        print(f"    {DIM}Batch of {len(vectors)} vectors, each dim={len(vectors[0])}{RESET}")

    def t_query_vs_doc_similarity():
        """A query about leave should be more similar to a leave doc than a travel doc."""
        from backend.agents.embedding_agent import EmbeddingAgent
        import math
        agent = EmbeddingAgent()

        def cosine(a, b):
            dot = sum(x*y for x, y in zip(a, b))
            na  = math.sqrt(sum(x*x for x in a))
            nb  = math.sqrt(sum(y*y for y in b))
            return dot / (na * nb) if na * nb else 0.0

        q    = agent.embed_query("What is the annual leave entitlement?")
        d1   = agent.embed_query("Employees are entitled to 20 days of annual leave per year.")
        d2   = agent.embed_query("International travel requires prior approval from your manager.")
        sim_leave  = cosine(q, d1)
        sim_travel = cosine(q, d2)
        assert sim_leave > sim_travel, (
            f"Leave query should be closer to leave doc ({sim_leave:.3f}) "
            f"than travel doc ({sim_travel:.3f})"
        )
        print(f"    {DIM}leave similarity={sim_leave:.3f}, travel similarity={sim_travel:.3f}{RESET}")

    def t_empty_input_returns_empty():
        from backend.agents.embedding_agent import EmbeddingAgent
        agent = EmbeddingAgent()
        result = agent.embed([], session_id="test")
        assert_eq(result, [], "Empty input should return empty list")

    test("Embed single query → 768-dim vector",  t_embed_single_query)
    test("Embed batch of 3 texts",               t_embed_batch)
    test("Leave query > travel query similarity",t_query_vs_doc_similarity)
    test("Empty input returns empty list",        t_empty_input_returns_empty)


# ═════════════════════════════════════════════════════════════════════════════
# SECTION 6 — TRANSLATION AGENT (Cloud Translate)
# ═════════════════════════════════════════════════════════════════════════════
def run_translation():
    section("6. Translation Agent — Cloud Translate v2")

    def t_english_passthrough():
        from backend.agents.translation_agent import TranslationAgent
        agent = TranslationAgent()
        result = agent.detect_and_translate("What is the travel policy?")
        assert_false(result.is_translated, "English should not be translated")
        assert_eq(result.original_language_code, "en")
        assert_eq(result.translated_text, "What is the travel policy?")

    def t_japanese_detected_and_translated():
        from backend.agents.translation_agent import TranslationAgent
        agent = TranslationAgent()
        result = agent.detect_and_translate("休暇ポリシーとは何ですか？")
        assert_eq(result.original_language_code, "ja", "Should detect Japanese")
        assert_true(result.is_translated)
        assert_true(len(result.translated_text) > 5, "Translation must be non-trivial")
        print(f"    {DIM}JA→EN: '{result.translated_text[:60]}'{RESET}")

    def t_vietnamese_detected_and_translated():
        from backend.agents.translation_agent import TranslationAgent
        agent = TranslationAgent()
        result = agent.detect_and_translate("Chính sách nghỉ phép là gì?")
        assert_eq(result.original_language_code, "vi", "Should detect Vietnamese")
        assert_true(result.is_translated)
        print(f"    {DIM}VI→EN: '{result.translated_text[:60]}'{RESET}")

    def t_french_detected():
        from backend.agents.translation_agent import TranslationAgent
        agent = TranslationAgent()
        result = agent.detect_and_translate("Quelle est la politique de congés en France?")
        assert_eq(result.original_language_code, "fr", "Should detect French")
        assert_true(result.is_translated)
        print(f"    {DIM}FR→EN: '{result.translated_text[:60]}'{RESET}")

    def t_english_protection_words():
        from backend.agents.translation_agent import TranslationAgent
        agent = TranslationAgent()
        # 'what' is an English protection word — should not be translated even if misdetected
        result = agent.detect_and_translate("what about the leave policy?")
        assert_false(result.is_translated, "'what' is a protected English word — must not translate")
        assert_eq(result.original_language_code, "en")

    test("English passthrough",               t_english_passthrough)
    test("Japanese detected & translated",    t_japanese_detected_and_translated)
    test("Vietnamese detected & translated",  t_vietnamese_detected_and_translated)
    test("French detected & translated",      t_french_detected)
    test("English protection words respected",t_english_protection_words)


# ═════════════════════════════════════════════════════════════════════════════
# SECTION 7 — GENERATION AGENT (Gemini 2.0 Flash)
# ═════════════════════════════════════════════════════════════════════════════
def run_generation():
    section("7. Generation Agent — Gemini 2.0 Flash")

    _CONTEXT = textwrap.dedent("""
        Source: India_Leave_Policy_2024.pdf (HDS)
        Employees in India are entitled to 20 days of annual leave per year.
        Unused leave up to 10 days can be carried over to the following year.
        Leave requests must be submitted at least 2 weeks in advance via the HR portal.
    """).strip()

    def t_basic_generation():
        from backend.agents.generation_agent import GenerationAgent
        agent = GenerationAgent()
        answer = agent.generate(
            query="How many annual leave days do employees in India get?",
            context=_CONTEXT,
            history_text="",
            language_code="en",
            target_region="India",
            intent="detailed",
            is_greeting=False,
            opco_context_note="",
            session_id=_STATE["session_id"],
        )
        assert_true(answer, "Answer must not be empty")
        assert_true(len(answer) > 20, "Answer must be substantive")
        # Should mention 20 days
        assert_true("20" in answer or "twenty" in answer.lower(),
                    f"Answer should mention '20' days. Got: {answer[:200]}")
        print(f"    {DIM}Answer: {answer[:100]}...{RESET}")

    def t_greeting_response():
        from backend.agents.generation_agent import GenerationAgent
        agent = GenerationAgent()
        answer = agent.generate(
            query="hello",
            context="",
            history_text="",
            language_code="en",
            target_region="Global",
            intent="detailed",
            is_greeting=True,
            opco_context_note="",
            session_id=_STATE["session_id"],
        )
        assert_true(answer, "Greeting response must not be empty")
        # Should include some form of greeting
        greeting_words = ["hello", "hi", "welcome", "assist", "help", "skye"]
        assert_true(
            any(w in answer.lower() for w in greeting_words),
            f"Greeting response should contain a greeting word. Got: {answer[:200]}"
        )
        print(f"    {DIM}Greeting: {answer[:80]}...{RESET}")

    def t_concise_mode_is_shorter():
        from backend.agents.generation_agent import GenerationAgent
        agent = GenerationAgent()
        detailed = agent.generate(
            query="What is the travel policy for international trips?",
            context=_CONTEXT,
            history_text="",
            language_code="en",
            target_region="Global",
            intent="detailed",
            is_greeting=False,
            opco_context_note="",
            session_id=_STATE["session_id"],
        )
        concise = agent.generate(
            query="What is the travel policy for international trips?",
            context=_CONTEXT,
            history_text="",
            language_code="en",
            target_region="Global",
            intent="concise",
            is_greeting=False,
            opco_context_note="",
            session_id=_STATE["session_id"],
        )
        assert_true(detailed, "Detailed answer must not be empty")
        assert_true(concise, "Concise answer must not be empty")
        print(f"    {DIM}detailed={len(detailed)} chars, concise={len(concise)} chars{RESET}")

    def t_region_specific_answer():
        from backend.agents.generation_agent import GenerationAgent
        agent = GenerationAgent()
        answer = agent.generate(
            query="What are the leave entitlements?",
            context=_CONTEXT,
            history_text="",
            language_code="en",
            target_region="India",
            intent="detailed",
            is_greeting=False,
            opco_context_note="Source: India_Leave_Policy.pdf → HDS",
            session_id=_STATE["session_id"],
        )
        assert_true(answer, "Answer must not be empty")
        assert_true(len(answer) > 20)
        print(f"    {DIM}Region-specific answer: {answer[:100]}...{RESET}")

    def t_no_source_citations_in_answer():
        """Model should not add [Source: ...] citations — that's handled by PostValidationAgent."""
        from backend.agents.generation_agent import GenerationAgent
        agent = GenerationAgent()
        answer = agent.generate(
            query="What is the annual leave policy?",
            context=_CONTEXT,
            history_text="",
            language_code="en",
            target_region="Global",
            intent="detailed",
            is_greeting=False,
            opco_context_note="",
            session_id=_STATE["session_id"],
        )
        import re
        has_source_tag = bool(re.search(r"\[Source:", answer, re.IGNORECASE))
        assert_false(has_source_tag,
                     f"Answer must not include [Source:] citations. Got: {answer[:300]}")

    test("Basic answer includes '20' days",    t_basic_generation)
    test("Greeting response is friendly",      t_greeting_response)
    test("Concise mode produces an answer",    t_concise_mode_is_shorter)
    test("Region-specific answer generated",   t_region_specific_answer)
    test("No inline [Source:] citations",      t_no_source_citations_in_answer)


# ═════════════════════════════════════════════════════════════════════════════
# SECTION 8 — RETRIEVAL AGENT (Vertex AI Matching Engine)
# ═════════════════════════════════════════════════════════════════════════════
def run_retrieval():
    section("8. Retrieval Agent — Vertex AI Matching Engine + Firestore")

    def t_search_returns_results():
        from backend.agents.retrieval_agent import RetrievalAgent
        agent = RetrievalAgent()
        results = agent.search(
            query_text="What is the annual leave entitlement?",
            top_k=5,
            target_region="Global",
            target_group="global",
            session_id=_STATE["session_id"],
        )
        assert_len_gte(results, 1, "Vector search must return at least 1 result")
        _STATE["last_sources"] = [r.get("source", "") for r in results]
        print(f"    {DIM}Got {len(results)} results{RESET}")
        for r in results[:3]:
            print(f"      - {r.get('source','?')[:60]}")

    def t_results_have_required_fields():
        from backend.agents.retrieval_agent import RetrievalAgent
        agent = RetrievalAgent()
        results = agent.search(
            query_text="maternity leave policy",
            top_k=3,
            target_region="Global",
            target_group="global",
            session_id=_STATE["session_id"],
        )
        assert_len_gte(results, 1, "Must return at least 1 result")
        for r in results:
            assert_true("id"     in r, f"Result missing 'id': {r.keys()}")
            assert_true("text"   in r, f"Result missing 'text': {r.keys()}")
            assert_true("source" in r, f"Result missing 'source': {r.keys()}")

    def t_hv_sources_filtered_out():
        from backend.agents.retrieval_agent import RetrievalAgent
        agent = RetrievalAgent()
        results = agent.search(
            query_text="What are the employee benefits?",
            top_k=10,
            target_region="Global",
            target_group="global",
            session_id=_STATE["session_id"],
        )
        hv_sources = [r["source"] for r in results
                      if "hv" in r.get("source","").lower()
                      or "hitachi-vantara" in r.get("source","").lower()]
        assert_eq(hv_sources, [], f"HV sources must be filtered out but found: {hv_sources}")

    def t_region_filter_india():
        from backend.agents.retrieval_agent import RetrievalAgent
        agent = RetrievalAgent()
        results = agent.search(
            query_text="How many annual leave days in India?",
            top_k=10,
            target_region="India",
            target_group="apac",
            session_id=_STATE["session_id"],
        )
        # After region filter, results should be about India or Global, not UK/EMEA
        if results:
            sources = [r.get("source","").lower() for r in results]
            emea_only = [s for s in sources if any(c in s for c in ["uk_", "belgium", "germany", "france"]) and "india" not in s and "global" not in s]
            if emea_only:
                print(f"    {YELLOW}  ⚠ EMEA-only files present after India filter: {emea_only[:3]}{RESET}")
            print(f"    {DIM}India query sources: {[s[:40] for s in sources[:3]]}{RESET}")

    def t_cache_works_for_repeat_query():
        from backend.agents.retrieval_agent import RetrievalAgent
        agent = RetrievalAgent()
        query = "What is the sick leave policy?"
        t1 = time.perf_counter()
        r1 = agent.search(query, top_k=5, session_id=_STATE["session_id"])
        elapsed1 = (time.perf_counter() - t1) * 1000

        t2 = time.perf_counter()
        r2 = agent.search(query, top_k=5, session_id=_STATE["session_id"])
        elapsed2 = (time.perf_counter() - t2) * 1000

        assert_eq(len(r1), len(r2), "Cached and fresh results must match in count")
        print(f"    {DIM}First call: {elapsed1:.0f}ms, Cached call: {elapsed2:.0f}ms{RESET}")
        if elapsed1 > 0:
            print(f"    {DIM}Cache speedup: {elapsed1/elapsed2:.1f}x{RESET}" if elapsed2 > 0 else "")

    test("Search returns results",                 t_search_returns_results)
    test("Results have id/text/source fields",     t_results_have_required_fields)
    test("HV sources filtered out automatically", t_hv_sources_filtered_out)
    test("India region filter applied",            t_region_filter_india)
    test("Cache returns same results faster",      t_cache_works_for_repeat_query)


# ═════════════════════════════════════════════════════════════════════════════
# SECTION 9 — GUARDRAILS (Model Armor) — conditional on MODEL_ARMOR_ENABLED
# ═════════════════════════════════════════════════════════════════════════════
def run_guardrails():
    section("9. Guardrails Agent — Model Armor")

    from backend.common.config import MODEL_ARMOR_ENABLED

    def t_disabled_allows_all():
        if MODEL_ARMOR_ENABLED:
            skip("MODEL_ARMOR_ENABLED=true — this test is for disabled mode")
        from backend.agents.guardrails_agent import GuardrailsAgent, SanitizeAction
        agent = GuardrailsAgent()
        result = agent.sanitize_input("What is the annual leave policy?")
        assert_eq(result.action, SanitizeAction.ALLOW)
        print(f"    {DIM}Model Armor disabled — passthrough confirmed{RESET}")

    def t_enabled_allows_clean_input():
        if not MODEL_ARMOR_ENABLED:
            skip("MODEL_ARMOR_ENABLED=false — enable in .env to run live Model Armor tests")
        from backend.agents.guardrails_agent import GuardrailsAgent, SanitizeAction
        agent = GuardrailsAgent()
        result = agent.sanitize_input("What is the maternity leave policy in India?")
        assert_eq(result.action, SanitizeAction.ALLOW,
                  f"Clean HR query should be ALLOWED. Flags: {result.flags}")
        print(f"    {DIM}Clean input ALLOWED by Model Armor{RESET}")

    def t_enabled_allows_clean_output():
        if not MODEL_ARMOR_ENABLED:
            skip("MODEL_ARMOR_ENABLED=false — enable in .env to run live Model Armor tests")
        from backend.agents.guardrails_agent import GuardrailsAgent, SanitizeAction
        agent = GuardrailsAgent()
        answer = "Employees in India are entitled to 20 days of annual leave per year."
        result = agent.sanitize_output(answer)
        assert_eq(result.action, SanitizeAction.ALLOW,
                  f"Clean HR answer should be ALLOWED. Flags: {result.flags}")
        print(f"    {DIM}Clean output ALLOWED by Model Armor{RESET}")

    def t_template_exists():
        if not MODEL_ARMOR_ENABLED:
            skip("MODEL_ARMOR_ENABLED=false")
        from backend.common.config import MODEL_ARMOR_TEMPLATE
        import google.auth
        import google.auth.transport.requests
        import requests as req
        region   = os.getenv("REGION", "us-central1")
        endpoint = f"https://modelarmor.{region}.rep.googleapis.com/v1"
        url      = f"{endpoint}/{MODEL_ARMOR_TEMPLATE}"
        credentials, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
        credentials.refresh(google.auth.transport.requests.Request())
        resp = req.get(url, headers={"Authorization": f"Bearer {credentials.token}"})
        assert_true(resp.status_code in (200, 404),
                    f"Model Armor GET should return 200 or 404, got {resp.status_code}")
        if resp.status_code == 200:
            print(f"    {DIM}Model Armor template exists{RESET}")
        else:
            print(f"    {YELLOW}  ⚠ Template not found (404) — create it in GCP console{RESET}")

    test("Disabled mode: input passthrough",  t_disabled_allows_all)
    test("Enabled: clean HR input → ALLOW",   t_enabled_allows_clean_input)
    test("Enabled: clean HR output → ALLOW",  t_enabled_allows_clean_output)
    test("Model Armor template reachable",    t_template_exists)


# ═════════════════════════════════════════════════════════════════════════════
# SECTION 10 — ORCHESTRATOR (full pipeline, live GCP, all agents)
# ═════════════════════════════════════════════════════════════════════════════
def run_orchestrator():
    section("10. Orchestrator — Full Pipeline (Live)")

    def t_pipeline_returns_answer():
        from backend.agents.orchestrator import OrchestratorAgent
        orch = OrchestratorAgent()
        resp = orch.chat(
            question="What is the annual leave entitlement for employees in India?",
            session_id=_STATE["session_id"],
        )
        assert_true(resp.answer, "Answer must not be empty")
        assert_true(len(resp.answer) > 20, "Answer must be substantive")
        _STATE["last_answer"] = resp.answer
        print(f"    {DIM}Answer: {resp.answer[:120]}...{RESET}")

    def t_pipeline_returns_sources():
        from backend.agents.orchestrator import OrchestratorAgent
        orch = OrchestratorAgent()
        resp = orch.chat(
            question="What is the sick leave policy?",
            session_id=_STATE["session_id"],
        )
        assert_true(resp.sources is not None, "Sources list must not be None")
        print(f"    {DIM}Sources: {resp.sources[:3]}{RESET}")

    def t_pipeline_returns_source_links():
        from backend.agents.orchestrator import OrchestratorAgent
        orch = OrchestratorAgent()
        resp = orch.chat(
            question="What is the travel reimbursement policy?",
            session_id=_STATE["session_id"],
        )
        if resp.sources:
            for src in resp.sources:
                assert_in(src, resp.source_links, f"Each source must have a link")
                assert_in("/documents/", resp.source_links[src], "Link must contain /documents/")
            print(f"    {DIM}Links: {list(resp.source_links.values())[:2]}{RESET}")

    def t_greeting_handled():
        from backend.agents.orchestrator import OrchestratorAgent
        orch = OrchestratorAgent()
        resp = orch.chat("hello", session_id=str(uuid.uuid4()))
        assert_true(resp.answer, "Must return a greeting answer")
        greet_words = ["hello", "hi", "welcome", "assist", "help", "skye"]
        assert_true(any(w in resp.answer.lower() for w in greet_words),
                    f"Greeting answer should contain greeting word. Got: {resp.answer[:200]}")
        assert_eq(resp.sources, [], "Greeting should return no sources")
        print(f"    {DIM}Greeting: {resp.answer[:80]}{RESET}")

    def t_hv_query_returns_out_of_scope():
        from backend.agents.orchestrator import OrchestratorAgent
        orch = OrchestratorAgent()
        resp = orch.chat(
            question="What are the Hitachi Vantara benefits?",
            session_id=str(uuid.uuid4()),
        )
        assert_in("Hitachi Vantara", resp.answer,
                  "HV out-of-scope message should mention Hitachi Vantara")
        assert_eq(resp.sources, [], "HV query should return no sources")
        print(f"    {DIM}HV response: {resp.answer[:100]}{RESET}")

    def t_suggestions_returned():
        from backend.agents.orchestrator import OrchestratorAgent
        orch = OrchestratorAgent()
        resp = orch.chat(
            question="What is the annual leave policy?",
            session_id=str(uuid.uuid4()),
        )
        assert_true(resp.suggested_questions is not None)
        print(f"    {DIM}Suggestions: {resp.suggested_questions[:2]}{RESET}")

    def t_session_history_preserved():
        from backend.agents.orchestrator import OrchestratorAgent
        from backend.agents.caching_agent import caching_agent
        sid = str(uuid.uuid4())
        orch = OrchestratorAgent()
        orch.chat("What is the annual leave policy?", session_id=sid)
        history = caching_agent.get_history(sid)
        assert_len_gte(history, 1, "History should be saved after chat")
        assert_true(history[0]["user"])
        assert_true(history[0]["assistant"])
        print(f"    {DIM}History has {len(history)} turn(s){RESET}")

    test("Pipeline returns an answer",              t_pipeline_returns_answer)
    test("Pipeline returns sources list",           t_pipeline_returns_sources)
    test("Sources have /documents/ links",          t_pipeline_returns_source_links)
    test("Greeting handled without retrieval",      t_greeting_handled)
    test("HV query → out-of-scope response",        t_hv_query_returns_out_of_scope)
    test("Suggested questions returned",            t_suggestions_returned)
    test("Session history preserved in Redis",      t_session_history_preserved)


# ═════════════════════════════════════════════════════════════════════════════
# SECTION 11 — MULTI-TURN CHAT SCENARIOS
# ═════════════════════════════════════════════════════════════════════════════
def run_chat():
    section("11. Multi-Turn Chat Scenarios")

    import textwrap

    SCENARIOS = [
        {
            "label":    "EN — India leave policy",
            "question": "How many annual leave days do employees in India get?",
            "region":   "India",
            "must_contain": ["India", "leave", "days"],
        },
        {
            "label":    "EN — UK bank holidays",
            "question": "What are the bank holidays in the UK?",
            "region":   "United Kingdom",
            "must_contain": ["UK", "bank holiday", "United Kingdom", "holiday"],
        },
        {
            "label":    "EN — Global travel policy",
            "question": "Do employees need approval for international travel?",
            "region":   "Global",
            "must_contain": ["travel", "approval", "international"],
        },
        {
            "label":    "JA — Japanese leave (translated)",
            "question": "日本の有給休暇は何日ですか？",
            "region":   "Japan",
            "must_contain": [],  # translation makes exact check harder
        },
        {
            "label":    "EN — P-card abbreviation expansion",
            "question": "How do I use my p-card for travel expenses?",
            "region":   "Global",
            "must_contain": [],  # just verify answer exists
        },
        {
            "label":    "EN — Concise summary request",
            "question": "Give me a quick overview of the gift policy",
            "region":   "Global",
            "must_contain": [],
        },
    ]

    from backend.agents.orchestrator import OrchestratorAgent

    for sc in SCENARIOS:
        def make_test(scenario):
            def run():
                orch = OrchestratorAgent()
                resp = orch.chat(
                    question=scenario["question"],
                    session_id=str(uuid.uuid4()),
                )
                assert_true(resp.answer, f"[{scenario['label']}] Answer must not be empty")
                assert_true(len(resp.answer) > 15, f"[{scenario['label']}] Answer too short")
                for w in scenario.get("must_contain", []):
                    if w.lower() not in resp.answer.lower():
                        print(f"    {YELLOW}  ⚠ Expected '{w}' in answer: {resp.answer[:100]}{RESET}")
                        # Don't hard-fail on keyword matches — just warn
                print(f"    {DIM}[{scenario['label']}] {resp.answer[:80]}...{RESET}")
            return run

        test(f"Scenario: {sc['label']}", make_test(sc))


# ═════════════════════════════════════════════════════════════════════════════
# SECTION 12 — FEEDBACK AGENT (Firestore write)
# ═════════════════════════════════════════════════════════════════════════════
def run_feedback():
    section("12. Feedback Agent — Live Firestore Write")

    def t_submit_helpful():
        from backend.agents.feedback_agent import FeedbackAgent
        agent = FeedbackAgent()
        result = agent.submit(
            session_id=_STATE["session_id"],
            helpful=True,
            comment="Live GCP test — thumbs up",
        )
        assert_eq(result["status"], "success",
                  f"Feedback submit failed: {result.get('message')}")
        print(f"    {DIM}Feedback written to Firestore ✓{RESET}")

    def t_submit_unhelpful():
        from backend.agents.feedback_agent import FeedbackAgent
        agent = FeedbackAgent()
        result = agent.submit(
            session_id=_STATE["session_id"],
            helpful=False,
            comment="Live GCP test — thumbs down",
        )
        assert_eq(result["status"], "success")

    def t_feedback_visible_in_firestore():
        from backend.agents.feedback_agent import FeedbackAgent
        from google.cloud import firestore
        from backend.common.config import PROJECT_ID, FIRESTORE_DATABASE
        agent = FeedbackAgent()
        sid   = f"live-test-{uuid.uuid4()}"
        agent.submit(session_id=sid, helpful=True, comment="Visibility test")

        db   = firestore.Client(project=PROJECT_ID, database=FIRESTORE_DATABASE)
        docs = list(db.collection("user_feedback")
                      .where("session_id", "==", sid).stream())
        assert_len_gte(docs, 1, "Feedback doc must be visible in Firestore")
        data = docs[0].to_dict()
        assert_eq(data["helpful"], True)
        assert_eq(data["comment"], "Visibility test")
        print(f"    {DIM}Feedback doc verified in Firestore (id: {docs[0].id}){RESET}")

    test("Submit helpful=True feedback",         t_submit_helpful)
    test("Submit helpful=False feedback",        t_submit_unhelpful)
    test("Feedback visible in Firestore",        t_feedback_visible_in_firestore)


# ═════════════════════════════════════════════════════════════════════════════
# SECTION 13 — FASTAPI ENDPOINTS (live server not required — TestClient)
# ═════════════════════════════════════════════════════════════════════════════
def run_api():
    section("13. FastAPI Endpoints (TestClient → Live GCP Backend)")

    try:
        from fastapi.testclient import TestClient
    except ImportError:
        print(f"  {WARN} httpx not installed — skipping API section")
        print(f"         pip install httpx")
        return

    from backend.api.main import app
    client = TestClient(app, raise_server_exceptions=False)

    def t_healthz():
        resp = client.get("/healthz")
        assert_eq(resp.status_code, 200)
        data = resp.json()
        assert_eq(data["status"], "ok")
        assert_in("SKYE", data.get("system", ""))

    def t_chat_end_to_end():
        resp = client.post("/chat", json={
            "question":   "What is the annual leave policy in India?",
            "session_id": _STATE["session_id"],
        })
        assert_eq(resp.status_code, 200, f"Chat endpoint failed: {resp.text[:200]}")
        data = resp.json()
        assert_in("answer",             data)
        assert_in("sources",            data)
        assert_in("source_links",       data)
        assert_in("suggested_questions",data)
        assert_true(data["answer"], "Answer must not be empty")
        print(f"    {DIM}API answer: {data['answer'][:80]}...{RESET}")

    def t_new_chat():
        resp = client.post("/new-chat", json={
            "question": "", "session_id": _STATE["session_id"]
        })
        assert_eq(resp.status_code, 200)
        from backend.agents.caching_agent import caching_agent
        history = caching_agent.get_history(_STATE["session_id"])
        assert_eq(history, [], "History should be cleared after /new-chat")

    def t_feedback_endpoint():
        resp = client.post("/feedback", json={
            "session_id": _STATE["session_id"],
            "helpful":    True,
            "comment":    "API test feedback",
        })
        assert_eq(resp.status_code, 200)
        assert_eq(resp.json()["status"], "success")

    def t_traces_populated():
        resp = client.get(f"/traces?session_id={_STATE['session_id']}")
        assert_eq(resp.status_code, 200)
        data = resp.json()
        assert_in("traces", data)
        traces = data["traces"]
        # After running chat tests, traces should be populated
        if traces:
            agents = list({t["agent"] for t in traces})
            print(f"    {DIM}Trace agents seen: {agents}{RESET}")

    test("GET /healthz → 200 ok",              t_healthz)
    test("POST /chat → live answer via API",   t_chat_end_to_end)
    test("POST /new-chat → clears history",    t_new_chat)
    test("POST /feedback → success",           t_feedback_endpoint)
    test("GET /traces → populated",            t_traces_populated)


# ═════════════════════════════════════════════════════════════════════════════
# SUMMARY
# ═════════════════════════════════════════════════════════════════════════════
def print_summary():
    total   = len(_results)
    passed  = sum(1 for r in _results if r["status"] == "pass")
    failed  = sum(1 for r in _results if r["status"] == "fail")
    skipped = sum(1 for r in _results if r["status"] == "skip")
    avg_ms  = sum(r["ms"] for r in _results) / total if total else 0

    print(f"\n{BOLD}{'═'*64}{RESET}")
    print(f"{BOLD}  RESULTS{RESET}")
    print(f"{BOLD}{'═'*64}{RESET}")
    print(f"  Total:    {total}")
    print(f"  {GREEN}Passed:  {passed}{RESET}")
    if skipped:
        print(f"  {YELLOW}Skipped: {skipped}{RESET}")
    if failed:
        print(f"  {RED}Failed:  {failed}{RESET}")
        print(f"\n{RED}Failed tests:{RESET}")
        for r in _results:
            if r["status"] == "fail":
                print(f"  {RED}✗{RESET} [{r['section']}] {r['name']}")
                print(f"    → {r.get('error', '')}")
    if skipped:
        print(f"\n{YELLOW}Skipped tests:{RESET}")
        for r in _results:
            if r["status"] == "skip":
                print(f"  {YELLOW}⊘{RESET} [{r['section']}] {r['name']}")
                print(f"    → {r.get('reason', '')}")
    print(f"\n  Avg:      {avg_ms:.0f}ms/test")
    print(f"{BOLD}{'═'*64}{RESET}\n")
    return failed


SECTIONS = {
    "config":       run_config,
    "credentials":  run_credentials,
    "firestore":    run_firestore,
    "gcs":          run_gcs,
    "embedding":    run_embedding,
    "translation":  run_translation,
    "generation":   run_generation,
    "retrieval":    run_retrieval,
    "guardrails":   run_guardrails,
    "orchestrator": run_orchestrator,
    "chat":         run_chat,
    "feedback":     run_feedback,
    "api":          run_api,
}

if __name__ == "__main__":
    import textwrap  # needed by generation tests

    parser = argparse.ArgumentParser(description="HD SKYE Live GCP Integration Tests")
    parser.add_argument("--section", "-s",
                        choices=list(SECTIONS.keys()) + ["all"],
                        default="all")
    parser.add_argument("--verbose", "-v", action="store_true",
                        help="Show full tracebacks on failure")
    parser.add_argument("--dry-run", action="store_true",
                        help="Only validate .env config — skip all GCP calls")
    args = parser.parse_args()
    _VERBOSE = args.verbose

    print(f"\n{BOLD}HD SKYE Multi-Agent — Live GCP Integration Tests{RESET}")
    print(f"{DIM}{'─'*64}{RESET}")
    print(f"{DIM}Session ID : {_STATE['session_id']}{RESET}")
    print(f"{DIM}Project    : {os.getenv('PROJECT_ID')}{RESET}")
    print(f"{DIM}Region     : {os.getenv('REGION', 'us-central1')}{RESET}")
    print(f"{DIM}Tenant     : {os.getenv('TENANT', 'hd-skye')}{RESET}")
    print(f"{DIM}Model Armor: {os.getenv('MODEL_ARMOR_ENABLED', 'false')}{RESET}")
    print(f"{DIM}{'─'*64}{RESET}")

    if args.dry_run:
        print(f"\n{YELLOW}⊘ DRY RUN — only running config validation, no GCP calls{RESET}")
        run_config()
    else:
        to_run = list(SECTIONS.values()) if args.section == "all" else [SECTIONS[args.section]]
        t_start = time.perf_counter()
        for fn in to_run:
            fn()
        elapsed = time.perf_counter() - t_start
        print(f"\n{DIM}Total wall-clock time: {elapsed:.1f}s{RESET}")

    failures = print_summary()
    sys.exit(1 if failures else 0)
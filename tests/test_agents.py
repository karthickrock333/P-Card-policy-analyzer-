"""
HD SKYE Multi-Agent System — Local Test Suite
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

Run:
    pytest tests/ -v --tb=short

Prerequisites:
    • Redis running on localhost:6379
    • .env file populated with GCP credentials
    • ADK installed: pip install google-adk
    • gcloud auth application-default login

Tests use monkeypatching where GCP API calls are not needed,
so most tests run without a live GCP connection.
"""

import json
import os
import sys
import time
import pytest
from unittest.mock import MagicMock, patch, PropertyMock

# Ensure the project root is on path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


# ─────────────────────────────────────────────────────────────────────────────
# FIXTURES
# ─────────────────────────────────────────────────────────────────────────────

@pytest.fixture
def mock_env(monkeypatch):
    """Minimal environment for unit tests."""
    monkeypatch.setenv("PROJECT_ID",         "test-project")
    monkeypatch.setenv("REGION",             "us-central1")
    monkeypatch.setenv("TENANT",             "hd-skye")
    monkeypatch.setenv("MODEL_ARMOR_ENABLED","false")


@pytest.fixture
def session_id():
    import uuid
    return str(uuid.uuid4())


# ─────────────────────────────────────────────────────────────────────────────
# 1. OPCO CLASSIFIER
# ─────────────────────────────────────────────────────────────────────────────

class TestOPCOClassifier:
    def test_hv_source_detected(self):
        from backend.common.opco_classifier import is_hv_source
        assert is_hv_source("HV_Policy_2024.pdf") is True
        assert is_hv_source("hitachi-vantara-benefits.pdf") is True

    def test_hv_source_not_matched_for_hds(self):
        from backend.common.opco_classifier import is_hv_source
        assert is_hv_source("HDS_Travel_Policy.pdf") is False

    def test_hv_query_detection(self):
        from backend.common.opco_classifier import is_hv_query
        assert is_hv_query("What are Hitachi Vantara benefits?") is True
        assert is_hv_query("What is the travel policy?") is False

    def test_filter_hv_results(self):
        from backend.common.opco_classifier import filter_hv_results
        results = [
            {"id": "1", "source": "HV_Policy.pdf", "text": "HV content"},
            {"id": "2", "source": "Global_Policy.pdf", "text": "Global content"},
        ]
        filtered = filter_hv_results(results)
        assert len(filtered) == 1
        assert filtered[0]["id"] == "2"

    def test_opco_entity_mapping(self):
        from backend.common.opco_classifier import get_opco_entity
        assert "HDS" in get_opco_entity("HDS_India_Leave_Policy.pdf")
        assert "GlobalLogic" in get_opco_entity("GL_Employee_Benefits.pdf")
        assert "Global" in get_opco_entity("GlobalProcurement_Policy.pdf")

    def test_holiday_query_detection(self):
        from backend.common.opco_classifier import is_holiday_query
        assert is_holiday_query("What are the public holidays in Japan?") is True
        assert is_holiday_query("What is the travel reimbursement policy?") is False

    def test_build_opco_context_note(self):
        from backend.common.opco_classifier import build_opco_context_note
        results = [
            {"source": "HD_UK_Leave_Policy.pdf"},
            {"source": "Global_AntiCorruption.pdf"},
        ]
        note = build_opco_context_note(results)
        assert "Hitachi Digital" in note or "HD" in note
        assert "Global" in note


# ─────────────────────────────────────────────────────────────────────────────
# 2. CACHING AGENT
# ─────────────────────────────────────────────────────────────────────────────

class TestCachingAgent:
    @pytest.fixture(autouse=True)
    def mock_redis(self):
        """Use a simple in-memory dict to simulate Redis."""
        from backend.common import cache as cache_module
        mock_client = MagicMock()
        _store: dict = {}

        def mock_get(key):
            return _store.get(key)

        def mock_set(key, val, ex=None):
            _store[key] = val

        def mock_delete(key):
            _store.pop(key, None)

        def mock_lpush(key, val):
            if key not in _store:
                _store[key] = []
            _store[key].insert(0, val)
            _store[key] = _store[key][:10]

        def mock_lrange(key, start, end):
            return _store.get(key, [])

        def mock_ltrim(key, start, end):
            _store[key] = _store.get(key, [])[:end+1]

        mock_client.ping.return_value = True
        mock_client.get.side_effect = mock_get
        mock_client.set.side_effect = mock_set
        mock_client.delete.side_effect = mock_delete
        mock_client.lpush.side_effect = mock_lpush
        mock_client.lrange.side_effect = mock_lrange
        mock_client.ltrim.side_effect = mock_ltrim

        cache_module.cache.client = mock_client
        return cache_module.cache

    def test_set_and_get(self, mock_redis):
        from backend.agents.caching_agent import CachingAgent
        agent = CachingAgent()
        agent.set("test:key", {"value": 42})
        result = agent.get("test:key")
        assert result == {"value": 42}

    def test_get_missing_key_returns_none(self, mock_redis):
        from backend.agents.caching_agent import CachingAgent
        agent = CachingAgent()
        result = agent.get("nonexistent:key")
        assert result is None

    def test_push_and_get_history(self, mock_redis):
        from backend.agents.caching_agent import CachingAgent
        agent = CachingAgent()
        agent.push_history("sess1", "hello", "hi there")
        history = agent.get_history("sess1")
        assert len(history) == 1
        assert history[0]["user"] == "hello"
        assert history[0]["assistant"] == "hi there"

    def test_clear_history(self, mock_redis):
        from backend.agents.caching_agent import CachingAgent
        agent = CachingAgent()
        agent.push_history("sess2", "q", "a")
        agent.clear_history("sess2")
        history = agent.get_history("sess2")
        assert history == []

    def test_format_history_text(self, mock_redis):
        from backend.agents.caching_agent import CachingAgent
        agent = CachingAgent()
        agent.push_history("sess3", "What is PTO?", "PTO stands for Paid Time Off.")
        text = agent.format_history_text("sess3")
        assert "What is PTO?" in text
        assert "Paid Time Off" in text


# ─────────────────────────────────────────────────────────────────────────────
# 3. TRANSLATION AGENT
# ─────────────────────────────────────────────────────────────────────────────

class TestTranslationAgent:
    @pytest.fixture
    def agent(self):
        with patch("google.cloud.translate_v2.Client") as MockClient:
            mock_client = MagicMock()
            MockClient.return_value = mock_client
            from backend.agents import translation_agent as ta_module
            # Rebind the client
            ta_module.translation_agent._client = mock_client
            yield ta_module.translation_agent, mock_client

    def test_english_passthrough(self, agent):
        ta, mock_client = agent
        mock_client.detect_language.return_value = {"language": "en"}
        result = ta.detect_and_translate("What is the travel policy?")
        assert result.original_language_code == "en"
        assert result.is_translated is False

    def test_non_english_translation(self, agent):
        ta, mock_client = agent
        mock_client.detect_language.return_value = {"language": "ja"}
        mock_client.translate.return_value = {"translatedText": "What is the travel policy?"}
        result = ta.detect_and_translate("旅行ポリシーとは何ですか？")
        assert result.original_language_code == "ja"
        assert result.is_translated is True
        assert "travel policy" in result.translated_text.lower()

    def test_english_protection_words(self, agent):
        ta, mock_client = agent
        mock_client.detect_language.return_value = {"language": "fr"}
        mock_client.translate.return_value = {"translatedText": "What about the policy?"}
        # "what" is in english protection words → should be kept as English
        result = ta.detect_and_translate("what about the policy?")
        assert result.original_language_code == "en"
        assert result.is_translated is False

    def test_translation_error_fallback(self, agent):
        ta, mock_client = agent
        mock_client.detect_language.side_effect = Exception("API error")
        result = ta.detect_and_translate("some query")
        assert result.translated_text == "some query"
        assert result.original_language_code == "en"


# ─────────────────────────────────────────────────────────────────────────────
# 4. QUERY UNDERSTANDING AGENT
# ─────────────────────────────────────────────────────────────────────────────

class TestQueryUnderstandingAgent:
    @pytest.fixture
    def agent_with_mock_llm(self):
        with patch("backend.agents.query_understanding_agent.GenerativeModel") as MockModel:
            mock_model = MagicMock()
            MockModel.return_value = mock_model
            from backend.agents.query_understanding_agent import QueryUnderstandingAgent
            agent = QueryUnderstandingAgent()
            agent._model = mock_model
            yield agent, mock_model

    def test_abbreviation_expansion_pcard(self, agent_with_mock_llm):
        agent, _ = agent_with_mock_llm
        result = agent._expand_abbreviations("How do I use my p-card?")
        assert "procurement card" in result.lower()

    def test_abbreviation_expansion_wfh(self, agent_with_mock_llm):
        agent, _ = agent_with_mock_llm
        result = agent._expand_abbreviations("What is the wfh policy?")
        assert "work from home" in result.lower()

    def test_small_talk_detection_hello(self, agent_with_mock_llm):
        agent, _ = agent_with_mock_llm
        assert agent._is_small_talk("hello") is True
        assert agent._is_small_talk("hi there") is True

    def test_small_talk_negative(self, agent_with_mock_llm):
        agent, _ = agent_with_mock_llm
        assert agent._is_small_talk("What is the maternity leave policy?") is False

    def test_region_extraction_uk(self, agent_with_mock_llm):
        agent, mock_model = agent_with_mock_llm
        mock_model.generate_content.return_value = MagicMock(text="United Kingdom")
        region = agent._extract_region("What are the holiday dates in the UK?", "")
        assert "United Kingdom" in region or "UK" in region

    def test_intent_classification_concise(self, agent_with_mock_llm):
        agent, mock_model = agent_with_mock_llm
        mock_model.generate_content.return_value = MagicMock(text="concise")
        intent = agent._classify_intent("Give me a summary", "")
        assert intent == "concise"

    def test_intent_classification_detailed(self, agent_with_mock_llm):
        agent, mock_model = agent_with_mock_llm
        mock_model.generate_content.return_value = MagicMock(text="detailed")
        intent = agent._classify_intent("Tell me everything about the travel policy", "")
        assert intent == "detailed"

    def test_followup_detection_empty_history(self, agent_with_mock_llm):
        agent, _ = agent_with_mock_llm
        result = agent._is_followup("What about Germany?", "")
        # No history → always False
        assert result is False


# ─────────────────────────────────────────────────────────────────────────────
# 5. GUARDRAILS AGENT (Model Armor)
# ─────────────────────────────────────────────────────────────────────────────

class TestGuardrailsAgent:
    @pytest.fixture
    def agent_disabled(self, monkeypatch):
        monkeypatch.setenv("MODEL_ARMOR_ENABLED", "false")
        with patch.dict(os.environ, {"MODEL_ARMOR_ENABLED": "false"}):
            from backend.agents.guardrails_agent import GuardrailsAgent
            agent = GuardrailsAgent()
            return agent

    @pytest.fixture
    def agent_enabled_mock(self):
        with patch("backend.agents.guardrails_agent.MODEL_ARMOR_ENABLED", True):
            from backend.agents.guardrails_agent import GuardrailsAgent, SanitizeAction
            agent = GuardrailsAgent()
            yield agent, SanitizeAction

    def test_disabled_allows_all(self, agent_disabled):
        from backend.agents.guardrails_agent import SanitizeAction
        result = agent_disabled.sanitize_input("Any text here")
        assert result.action == SanitizeAction.ALLOW
        assert result.sanitized_text == "Any text here"

    def test_enabled_passes_through_on_api_failure(self, agent_enabled_mock):
        agent, SanitizeAction = agent_enabled_mock
        # Mock HTTP client to raise an exception
        agent._http = MagicMock()
        agent._http.post.side_effect = Exception("Network error")
        agent._get_access_token = MagicMock(return_value="fake-token")
        result = agent.sanitize_input("Normal HR query")
        # Should fail open (pass through)
        assert result.action == SanitizeAction.ALLOW

    def test_model_armor_blocks_content(self, agent_enabled_mock):
        agent, SanitizeAction = agent_enabled_mock
        agent._get_access_token = MagicMock(return_value="fake-token")
        mock_response = MagicMock()
        mock_response.raise_for_status = MagicMock()
        mock_response.json.return_value = {
            "sanitizationResult": {
                "filterResults": {
                    "toxicityFilter": {"matchState": "MATCH_FOUND"}
                }
            }
        }
        agent._http = MagicMock()
        agent._http.post.return_value = mock_response
        result = agent.sanitize_input("Harmful content here")
        assert result.action == SanitizeAction.BLOCK
        assert "toxicityFilter" in result.flags

    def test_blocked_input_message(self):
        from backend.agents.guardrails_agent import GuardrailsAgent
        agent = GuardrailsAgent()
        msg = agent.get_blocked_input_message()
        assert len(msg) > 10  # Should return a meaningful message


# ─────────────────────────────────────────────────────────────────────────────
# 6. POST VALIDATION AGENT
# ─────────────────────────────────────────────────────────────────────────────

class TestPostValidationAgent:
    @pytest.fixture
    def agent(self):
        from backend.agents.post_validation_agent import PostValidationAgent
        return PostValidationAgent()

    def test_detects_no_info_response(self, agent):
        assert agent._is_no_info("I don't have information about that topic.") is True
        assert agent._is_no_info("No relevant context found.") is True

    def test_does_not_flag_valid_answer(self, agent):
        assert agent._is_no_info("Employees are entitled to 20 days of annual leave.") is False

    def test_source_extraction_with_region_filter(self, agent):
        results = [
            {"id": "1", "source": "UK_Leave_Policy.pdf", "text": "UK content", "rank_score": 0.9},
            {"id": "2", "source": "India_Benefits.pdf", "text": "India content", "rank_score": 0.8},
            {"id": "3", "source": "Global_Policy.pdf", "text": "Global content", "rank_score": 0.7},
        ]
        sources = agent._extract_sources(results, target_region="United Kingdom")
        filenames = [s.split("/")[-1] for s in sources]
        # UK-specific should be included; India-specific should be excluded
        assert not any("India" in f for f in filenames)

    def test_hv_sources_excluded(self, agent):
        results = [
            {"id": "1", "source": "HV_Benefits.pdf", "text": "HV content", "rank_score": 0.9},
            {"id": "2", "source": "Global_Travel.pdf", "text": "Global content", "rank_score": 0.8},
        ]
        sources = agent._extract_sources(results, target_region="Global")
        assert not any("HV" in s for s in sources)

    def test_validate_triggers_retry_on_fallback(self, agent):
        retry_called = {"count": 0}
        def mock_retry():
            retry_called["count"] += 1
            return "Employees are entitled to 20 days of annual leave."

        result = agent.validate(
            answer="I don't have information about that.",
            results=[{"id": "1", "source": "Global.pdf", "text": "content", "rank_score": 0.9}],
            target_region="Global",
            is_greeting=False,
            retry_fn=mock_retry,
        )
        assert retry_called["count"] == 1
        assert "annual leave" in result.answer

    def test_validate_no_retry_for_greeting(self, agent):
        retry_called = {"count": 0}
        def mock_retry():
            retry_called["count"] += 1
            return "Retry response"

        agent.validate(
            answer="Hello! How can I assist you?",
            results=[],
            target_region="Global",
            is_greeting=True,
            retry_fn=mock_retry,
        )
        assert retry_called["count"] == 0


# ─────────────────────────────────────────────────────────────────────────────
# 7. PARSING + CHUNKING AGENT
# ─────────────────────────────────────────────────────────────────────────────

class TestParsingChunkingAgent:
    @pytest.fixture
    def agent(self, tmp_path):
        from backend.agents.parsing_chunking_agent import ParsingChunkingAgent
        return ParsingChunkingAgent()

    def test_split_text_produces_chunks(self, agent):
        long_text = "word " * 300  # 1500 chars
        chunks = agent._split_text(long_text, source="test.pdf")
        assert len(chunks) > 1

    def test_chunk_size_constraint(self, agent):
        from backend.agents.parsing_chunking_agent import CHUNK_SIZE
        text = "word " * 300
        chunks = agent._split_text(text, source="test.pdf")
        for chunk in chunks:
            assert len(chunk.text) <= CHUNK_SIZE + 50  # small tolerance

    def test_chunk_has_required_fields(self, agent):
        chunks = agent._split_text("This is a test document." * 50, source="doc.pdf")
        for chunk in chunks:
            assert chunk.id
            assert chunk.text
            assert chunk.source == "doc.pdf"

    def test_empty_text_returns_no_chunks(self, agent):
        chunks = agent._split_text("", source="empty.pdf")
        assert chunks == []

    def test_read_docx(self, agent, tmp_path):
        """Create a real DOCX in memory and parse it."""
        import docx as docx_lib
        doc_path = tmp_path / "test.docx"
        doc = docx_lib.Document()
        doc.add_paragraph("This is a test paragraph about HR policies.")
        doc.save(str(doc_path))
        text = agent._read_docx(str(doc_path))
        assert "HR policies" in text


# ─────────────────────────────────────────────────────────────────────────────
# 8. OBSERVABILITY AGENT
# ─────────────────────────────────────────────────────────────────────────────

class TestObservabilityAgent:
    def test_emit_and_retrieve(self):
        from backend.agents.observability_agent import ObservabilityAgent
        obs = ObservabilityAgent()
        obs._traces = []  # Fresh instance
        obs.emit("sess1", "TestAgent", "test_step", 12.5, "ok", {"key": "val"})
        traces = obs.get_traces("sess1")
        assert len(traces) == 1
        assert traces[0]["agent"] == "TestAgent"
        assert traces[0]["duration_ms"] == 12.5

    def test_filter_by_session_id(self):
        from backend.agents.observability_agent import ObservabilityAgent
        obs = ObservabilityAgent()
        obs._traces = []
        obs.emit("sessA", "Agent1", "step1", 10.0, "ok")
        obs.emit("sessB", "Agent2", "step2", 20.0, "ok")
        assert len(obs.get_traces("sessA")) == 1
        assert len(obs.get_traces("sessB")) == 1
        assert len(obs.get_traces()) == 2


# ─────────────────────────────────────────────────────────────────────────────
# 9. GENERATION AGENT (prompt builder)
# ─────────────────────────────────────────────────────────────────────────────

class TestGenerationAgent:
    @pytest.fixture
    def agent(self):
        with patch("vertexai.init"), patch("vertexai.generative_models.GenerativeModel"):
            from backend.agents.generation_agent import GenerationAgent
            agent = GenerationAgent()
            agent._model = MagicMock()
            return agent

    def test_prompt_contains_region(self, agent):
        prompt = agent._build_prompt("", "en", "context", "query", "Japan", "detailed", False, "")
        assert "Japan" in prompt

    def test_prompt_contains_language(self, agent):
        prompt = agent._build_prompt("", "ja", "context", "query", "Global", "detailed", False, "")
        assert "ja" in prompt

    def test_greeting_response_in_prompt(self, agent):
        prompt = agent._build_prompt("", "en", "", "hello", "Global", "detailed", True, "")
        assert "GREETINGS" in prompt

    def test_concise_mode_in_prompt(self, agent):
        prompt = agent._build_prompt("", "en", "context", "query", "Global", "concise", False, "")
        assert "CONCISE" in prompt

    def test_generate_calls_model(self, agent):
        agent._model.generate_content.return_value = MagicMock(text="Answer text")
        answer = agent.generate("query", "context", "", "en", "Global", "detailed", False, "")
        assert answer == "Answer text"
        agent._model.generate_content.assert_called_once()


# ─────────────────────────────────────────────────────────────────────────────
# 10. ORCHESTRATOR (integration-style, all GCP mocked)
# ─────────────────────────────────────────────────────────────────────────────

class TestOrchestrator:
    @pytest.fixture
    def orchestrator(self):
        """Create orchestrator with all sub-agents mocked."""
        with (
            patch("backend.agents.orchestrator.guardrails_agent")    as mock_guard,
            patch("backend.agents.orchestrator.translation_agent")   as mock_trans,
            patch("backend.agents.orchestrator.query_understanding_agent") as mock_qu,
            patch("backend.agents.orchestrator.retrieval_agent")     as mock_retrieval,
            patch("backend.agents.orchestrator.generation_agent")    as mock_gen,
            patch("backend.agents.orchestrator.post_validation_agent") as mock_pv,
            patch("backend.agents.orchestrator.caching_agent")       as mock_cache,
            patch("backend.agents.orchestrator.feedback_agent")      as mock_feedback,
        ):
            from backend.agents.guardrails_agent import SanitizeAction, SanitizeResult
            from backend.agents.translation_agent import TranslationResult
            from backend.agents.query_understanding_agent import QueryAnalysis
            from backend.agents.post_validation_agent import ValidationResult

            # Default mock returns
            mock_guard.sanitize_input.return_value  = SanitizeResult(SanitizeAction.ALLOW, "What is PTO?", [])
            mock_guard.sanitize_output.return_value = SanitizeResult(SanitizeAction.ALLOW, "PTO is Paid Time Off.", [])
            mock_trans.detect_and_translate.return_value = TranslationResult("What is PTO?", "en", False)
            mock_cache.format_history_text.return_value = ""
            mock_cache.get_history.return_value = []

            mock_qu.analyze.return_value = QueryAnalysis(
                original_query="What is PTO?",
                expanded_query="What is PTO paid time off vacation leave?",
                is_small_talk=False,
                is_followup=False,
                intent="detailed",
                search_query="What is PTO paid time off?",
                target_region="Global",
                target_group="global",
            )
            mock_retrieval.search.return_value = [
                {"id": "c1", "source": "Global_Leave_Policy.pdf", "text": "PTO means Paid Time Off.", "rank_score": 0.9}
            ]
            mock_gen.generate.return_value = "PTO stands for Paid Time Off. Employees are entitled to 20 days."
            mock_pv.validate.return_value = ValidationResult(
                answer="PTO stands for Paid Time Off. Employees are entitled to 20 days.",
                is_no_info=False,
                sources=["Global_Leave_Policy.pdf"],
                source_links={"Global_Leave_Policy.pdf": "/documents/Global_Leave_Policy.pdf"},
            )

            from backend.agents.orchestrator import OrchestratorAgent
            agent = OrchestratorAgent()
            yield agent, {
                "guard": mock_guard, "trans": mock_trans, "qu": mock_qu,
                "retrieval": mock_retrieval, "gen": mock_gen, "pv": mock_pv,
                "cache": mock_cache, "feedback": mock_feedback,
            }

    def test_chat_returns_answer(self, orchestrator):
        agent, mocks = orchestrator
        with patch.object(agent, "_generate_suggestions", return_value=["What is annual leave?"]):
            response = agent.chat("What is PTO?", session_id="test-sess")
        assert "Paid Time Off" in response.answer

    def test_chat_returns_sources(self, orchestrator):
        agent, mocks = orchestrator
        with patch.object(agent, "_generate_suggestions", return_value=[]):
            response = agent.chat("What is PTO?", session_id="test-sess")
        assert "Global_Leave_Policy.pdf" in response.sources

    def test_hv_query_returns_out_of_scope(self, orchestrator):
        agent, mocks = orchestrator
        mocks["trans"].detect_and_translate.return_value = type(
            "T", (), {"translated_text": "What is Hitachi Vantara benefits?", "original_language_code": "en", "is_translated": False}
        )()
        with patch("backend.agents.orchestrator.is_hv_query", return_value=True):
            response = agent.chat("What is Hitachi Vantara benefits?", session_id="test-hv")
        assert "Hitachi Vantara" in response.answer
        assert response.sources == []

    def test_guardrail_blocks_input(self, orchestrator):
        from backend.agents.guardrails_agent import SanitizeAction, SanitizeResult
        agent, mocks = orchestrator
        mocks["guard"].sanitize_input.return_value = SanitizeResult(
            SanitizeAction.BLOCK, "I can't process that.", ["toxicityFilter"]
        )
        mocks["guard"].get_blocked_input_message.return_value = "Blocked: policy violation."
        response = agent.chat("Harmful input here", session_id="blocked-sess")
        assert response.sources == []

    def test_feedback_delegates_to_feedback_agent(self, orchestrator):
        agent, mocks = orchestrator
        mocks["feedback"].submit.return_value = {"status": "success", "message": "Feedback submitted."}
        result = agent.submit_feedback("sess1", True, "Great answer!")
        mocks["feedback"].submit.assert_called_once_with("sess1", True, "Great answer!")
        assert result["status"] == "success"

    def test_chat_with_greeting(self, orchestrator):
        from backend.agents.query_understanding_agent import QueryAnalysis
        from backend.agents.post_validation_agent import ValidationResult
        agent, mocks = orchestrator
        mocks["qu"].analyze.return_value = QueryAnalysis(
            original_query="hello", expanded_query="hello",
            is_small_talk=True, is_followup=False, intent="detailed",
            search_query="hello", target_region="Global", target_group="global",
        )
        mocks["gen"].generate.return_value = "Hello! I'm SKYE, your HR companion."
        mocks["pv"].validate.return_value = ValidationResult(
            answer="Hello! I'm SKYE, your HR companion.",
            is_no_info=False, sources=[], source_links={},
        )
        response = agent.chat("hello", session_id="greeting-sess")
        # For greetings, retrieval should NOT be called
        mocks["retrieval"].search.assert_not_called()
        assert "SKYE" in response.answer


# ─────────────────────────────────────────────────────────────────────────────
# 11. FASTAPI ENDPOINTS
# ─────────────────────────────────────────────────────────────────────────────

class TestFastAPIEndpoints:
    @pytest.fixture
    def client(self):
        from fastapi.testclient import TestClient
        from backend.api.main import app
        return TestClient(app)

    def test_health_check(self, client):
        response = client.get("/healthz")
        assert response.status_code == 200
        assert response.json()["status"] == "ok"

    def test_chat_endpoint(self, client):
        from backend.agents.orchestrator import ChatResponse
        mock_response = ChatResponse(
            answer="PTO is Paid Time Off.",
            sources=["Global_Leave_Policy.pdf"],
            source_links={},
            suggested_questions=["How many PTO days do I get?"],
            session_id="test",
        )
        with patch("backend.api.main.root_agent") as mock_agent:
            mock_agent.chat.return_value = mock_response
            response = client.post("/chat", json={"question": "What is PTO?", "session_id": "test"})
        assert response.status_code == 200
        data = response.json()
        assert "answer" in data
        assert "sources" in data

    def test_new_chat_endpoint(self, client):
        with patch("backend.api.main.root_agent"), \
             patch("backend.agents.caching_agent.caching_agent") as mock_cache:
            response = client.post("/new-chat", json={"question": "", "session_id": "test"})
        assert response.status_code == 200

    def test_feedback_endpoint(self, client):
        with patch("backend.api.main.root_agent") as mock_agent:
            mock_agent.submit_feedback.return_value = {"status": "success", "message": "OK"}
            response = client.post("/feedback", json={
                "session_id": "test", "helpful": True, "comment": "Good answer"
            })
        assert response.status_code == 200

    def test_traces_endpoint(self, client):
        response = client.get("/traces?session_id=test")
        assert response.status_code == 200
        assert "traces" in response.json()


# ─────────────────────────────────────────────────────────────────────────────
# 12. REGION GROUP MAPPING
# ─────────────────────────────────────────────────────────────────────────────

class TestRegionGroupMapping:
    def test_apac_countries(self):
        from backend.agents.query_understanding_agent import REGION_GROUPS
        assert REGION_GROUPS.get("india")   == "apac"
        assert REGION_GROUPS.get("japan")   == "apac"
        assert REGION_GROUPS.get("vietnam") == "apac"

    def test_emea_countries(self):
        from backend.agents.query_understanding_agent import REGION_GROUPS
        assert REGION_GROUPS.get("united kingdom") == "emea"
        assert REGION_GROUPS.get("germany")        == "emea"
        assert REGION_GROUPS.get("france")         == "emea"

    def test_unknown_country_returns_itself(self):
        from backend.agents.query_understanding_agent import REGION_GROUPS
        result = REGION_GROUPS.get("canada", "canada")
        assert result == "canada"

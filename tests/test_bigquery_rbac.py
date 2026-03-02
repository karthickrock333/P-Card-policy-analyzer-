"""
Tests for BigQuery user lookup + role-based access control integration.
All BQ calls are mocked — no real BigQuery needed.
"""
import pytest
from unittest.mock import patch, MagicMock
from dataclasses import asdict


# ─────────────────────────────────────────────────────────────────────────────
# 1. UserProfile dataclass
# ─────────────────────────────────────────────────────────────────────────────

class TestUserProfile:
    def test_defaults(self):
        from backend.common.bigquery_client import UserProfile
        p = UserProfile(email="test@hd.com")
        assert p.email == "test@hd.com"
        assert p.country is None
        assert p.is_manager is False
        assert p.direct_report_countries is None

    def test_full_profile(self):
        from backend.common.bigquery_client import UserProfile
        p = UserProfile(
            email="mgr@hd.com", name="Jane", country="India",
            location="Bangalore", job_title="VP", department="HR",
            is_manager=True, direct_report_countries=["India", "Japan"],
        )
        assert p.is_manager is True
        assert "India" in p.direct_report_countries


# ─────────────────────────────────────────────────────────────────────────────
# 2. check_is_manager
# ─────────────────────────────────────────────────────────────────────────────

class TestCheckIsManager:
    @patch("backend.common.bigquery_client.cache")
    @patch("backend.common.bigquery_client._get_bq_client")
    def test_returns_true_when_found(self, mock_client_fn, mock_cache):
        mock_cache.get.return_value = None   # cache miss
        mock_row = MagicMock()
        mock_row.cnt = 1
        mock_client = MagicMock()
        mock_client.query.return_value.result.return_value = iter([mock_row])
        mock_client_fn.return_value = mock_client

        from backend.common.bigquery_client import check_is_manager
        assert check_is_manager("mgr@hd.com") is True
        mock_cache.set.assert_called_once()

    @patch("backend.common.bigquery_client.cache")
    @patch("backend.common.bigquery_client._get_bq_client")
    def test_returns_false_when_not_found(self, mock_client_fn, mock_cache):
        mock_cache.get.return_value = None
        mock_row = MagicMock()
        mock_row.cnt = 0
        mock_client = MagicMock()
        mock_client.query.return_value.result.return_value = iter([mock_row])
        mock_client_fn.return_value = mock_client

        from backend.common.bigquery_client import check_is_manager
        assert check_is_manager("user@hd.com") is False

    @patch("backend.common.bigquery_client.cache")
    def test_returns_cached_value(self, mock_cache):
        mock_cache.get.return_value = 1  # cached as manager

        from backend.common.bigquery_client import check_is_manager
        assert check_is_manager("cached@hd.com") is True

    def test_empty_email(self):
        from backend.common.bigquery_client import check_is_manager
        assert check_is_manager("") is False
        assert check_is_manager(None) is False


# ─────────────────────────────────────────────────────────────────────────────
# 3. get_user_details
# ─────────────────────────────────────────────────────────────────────────────

class TestGetUserDetails:
    @patch("backend.common.bigquery_client.cache")
    @patch("backend.common.bigquery_client._get_bq_client")
    def test_returns_user_details(self, mock_client_fn, mock_cache):
        mock_cache.get.return_value = None
        mock_row = MagicMock()
        mock_row.items.return_value = [
            ("EMPLOYEE_NAME", "Alice"),
            ("EMPLOYING_COUNTRY", "United Kingdom"),
            ("WORK_LOCATION_NAME", "London"),
            ("JOB_TITLE", "Analyst"),
            ("DEPARTMENT", "Finance"),
        ]
        mock_client = MagicMock()
        mock_client.query.return_value.result.return_value = iter([mock_row])
        mock_client_fn.return_value = mock_client

        from backend.common.bigquery_client import get_user_details
        details = get_user_details("alice@hd.com")
        assert details["name"] == "Alice"
        assert details["country"] == "United Kingdom"
        assert details["job_title"] == "Analyst"

    @patch("backend.common.bigquery_client.cache")
    @patch("backend.common.bigquery_client._get_bq_client")
    def test_returns_none_for_unknown_user(self, mock_client_fn, mock_cache):
        mock_cache.get.return_value = None
        mock_client = MagicMock()
        mock_client.query.return_value.result.return_value = iter([])  # no rows
        mock_client_fn.return_value = mock_client

        from backend.common.bigquery_client import get_user_details
        assert get_user_details("nobody@hd.com") is None


# ─────────────────────────────────────────────────────────────────────────────
# 4. resolve_user_profile  (composite)
# ─────────────────────────────────────────────────────────────────────────────

class TestResolveUserProfile:
    @patch("backend.common.bigquery_client.get_direct_reports_countries")
    @patch("backend.common.bigquery_client.check_is_manager")
    @patch("backend.common.bigquery_client.get_user_details")
    def test_regular_user(self, mock_details, mock_is_mgr, mock_reports):
        mock_details.return_value = {
            "name": "Bob", "country": "India",
            "location": "Pune", "job_title": "Engineer", "department": "IT",
        }
        mock_is_mgr.return_value = False

        from backend.common.bigquery_client import resolve_user_profile
        profile = resolve_user_profile("bob@hd.com")
        assert profile.country == "India"
        assert profile.is_manager is False
        assert profile.direct_report_countries is None
        mock_reports.assert_not_called()  # not a manager, skip

    @patch("backend.common.bigquery_client.get_direct_reports_countries")
    @patch("backend.common.bigquery_client.check_is_manager")
    @patch("backend.common.bigquery_client.get_user_details")
    def test_manager_with_reports(self, mock_details, mock_is_mgr, mock_reports):
        mock_details.return_value = {
            "name": "Jane", "country": "Japan",
            "location": "Tokyo", "job_title": "Director", "department": "HR",
        }
        mock_is_mgr.return_value = True
        mock_reports.return_value = ["Japan", "India", "Vietnam"]

        from backend.common.bigquery_client import resolve_user_profile
        profile = resolve_user_profile("jane@hd.com")
        assert profile.is_manager is True
        assert "India" in profile.direct_report_countries
        assert "Japan" in profile.direct_report_countries

    @patch("backend.common.bigquery_client.get_direct_reports_countries")
    @patch("backend.common.bigquery_client.check_is_manager")
    @patch("backend.common.bigquery_client.get_user_details")
    def test_unknown_user_returns_empty_profile(self, mock_details, mock_is_mgr, mock_reports):
        mock_details.return_value = None
        mock_is_mgr.return_value = False

        from backend.common.bigquery_client import resolve_user_profile
        profile = resolve_user_profile("unknown@hd.com")
        assert profile.email == "unknown@hd.com"
        assert profile.country is None
        assert profile.is_manager is False


# ─────────────────────────────────────────────────────────────────────────────
# 5. Orchestrator integration — country override + role-based scope
# ─────────────────────────────────────────────────────────────────────────────

class TestOrchestratorWithEmail:
    @pytest.fixture
    def orchestrator_with_profile(self):
        """Create orchestrator with all sub-agents mocked + resolve_user_profile mocked."""
        with (
            patch("backend.agents.orchestrator.guardrails_agent")    as mock_guard,
            patch("backend.agents.orchestrator.translation_agent")   as mock_trans,
            patch("backend.agents.orchestrator.query_understanding_agent") as mock_qa,
            patch("backend.agents.orchestrator.retrieval_agent")     as mock_ret,
            patch("backend.agents.orchestrator.generation_agent")    as mock_gen,
            patch("backend.agents.orchestrator.post_validation_agent") as mock_post,
            patch("backend.agents.orchestrator.caching_agent")       as mock_cache,
            patch("backend.agents.orchestrator.feedback_agent")      as mock_fb,
            patch("backend.agents.orchestrator.resolve_user_profile") as mock_resolve,
        ):
            from backend.agents.orchestrator import OrchestratorAgent
            from backend.agents.guardrails_agent import SanitizeAction, SanitizeResult

            agent = OrchestratorAgent()
            yield {
                "agent": agent,
                "mock_guard": mock_guard,
                "mock_trans": mock_trans,
                "mock_qa": mock_qa,
                "mock_ret": mock_ret,
                "mock_gen": mock_gen,
                "mock_post": mock_post,
                "mock_cache": mock_cache,
                "mock_resolve": mock_resolve,
                "SanitizeAction": SanitizeAction,
                "SanitizeResult": SanitizeResult,
            }

    def test_uses_bq_country_when_query_has_no_region(self, orchestrator_with_profile):
        ctx = orchestrator_with_profile
        agent = ctx["agent"]
        SanitizeAction = ctx["SanitizeAction"]
        SanitizeResult = ctx["SanitizeResult"]

        from backend.common.bigquery_client import UserProfile

        # Setup user profile — India user
        ctx["mock_resolve"].return_value = UserProfile(
            email="alice@hd.com", name="Alice", country="India",
            is_manager=False,
        )

        # Guardrails pass-through
        ctx["mock_guard"].sanitize_input.return_value = SanitizeResult(SanitizeAction.ALLOW, "leave policy?", [])
        ctx["mock_guard"].sanitize_output.return_value = SanitizeResult(SanitizeAction.ALLOW, "Answer", [])

        # Translation pass-through
        ctx["mock_trans"].detect_and_translate.return_value = MagicMock(
            translated_text="leave policy?", original_language_code="en"
        )

        # QA — returns Global (no explicit region in query)
        ctx["mock_qa"].analyze.return_value = MagicMock(
            search_query="leave policy", target_region="Global",
            target_group="global", intent="concise", is_small_talk=False,
        )

        # Retrieval
        ctx["mock_ret"].search.return_value = [
            {"source": "India_Leave.pdf", "text": "Leave is 20 days"}
        ]

        # Generation
        ctx["mock_gen"].generate.return_value = "You get 20 days leave."

        # Post-validation
        ctx["mock_post"].validate.return_value = MagicMock(
            answer="You get 20 days leave.", sources=["India_Leave.pdf"],
            source_links={}, is_no_info=False,
        )

        resp = agent.chat("leave policy?", session_id="test", email="alice@hd.com")

        # Verify retrieval used India (from BQ) instead of Global
        ctx["mock_ret"].search.assert_called_once()
        call_kwargs = ctx["mock_ret"].search.call_args
        assert call_kwargs.kwargs.get("target_region") == "India"

        # Response should include user country
        assert resp.user_country == "India"
        assert resp.is_manager is False

    def test_no_email_falls_back_to_query_region(self, orchestrator_with_profile):
        ctx = orchestrator_with_profile
        agent = ctx["agent"]
        SanitizeAction = ctx["SanitizeAction"]
        SanitizeResult = ctx["SanitizeResult"]

        ctx["mock_guard"].sanitize_input.return_value = SanitizeResult(SanitizeAction.ALLOW, "UK leave?", [])
        ctx["mock_guard"].sanitize_output.return_value = SanitizeResult(SanitizeAction.ALLOW, "Answer", [])
        ctx["mock_trans"].detect_and_translate.return_value = MagicMock(
            translated_text="UK leave?", original_language_code="en"
        )
        ctx["mock_qa"].analyze.return_value = MagicMock(
            search_query="UK leave", target_region="United Kingdom",
            target_group="emea", intent="concise", is_small_talk=False,
        )
        ctx["mock_ret"].search.return_value = []
        ctx["mock_gen"].generate.return_value = "No info found."
        ctx["mock_post"].validate.return_value = MagicMock(
            answer="No info found.", sources=[], source_links={}, is_no_info=True,
        )

        resp = agent.chat("UK leave?", session_id="test")  # No email

        # resolve_user_profile NOT called
        ctx["mock_resolve"].assert_not_called()
        assert resp.user_country is None
        assert resp.is_manager is False

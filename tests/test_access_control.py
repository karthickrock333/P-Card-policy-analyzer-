"""
Tests for AccessControlAgent — location-aware & role-based access.
"""
import os
import sys
import pytest
from unittest.mock import patch, MagicMock

# Ensure project root is on the path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Set env before imports
os.environ.setdefault("PROJECT_ID", "test-project-local")
os.environ.setdefault("REGION", "us-central1")
os.environ.setdefault("TENANT", "hd-skye")
os.environ.setdefault("MODEL_ARMOR_ENABLED", "false")

from backend.common.bigquery_client import UserProfile
from backend.agents.access_control_agent import AccessControlAgent, AccessDecision


@pytest.fixture
def agent():
    return AccessControlAgent()


# ─── Country resolution priority tests ────────────────────────────────────────

class TestCountryResolution:
    """Test the 5-level country resolution chain."""

    def test_priority_1_query_region_overrides_all(self, agent):
        """Query-mentioned country is highest priority."""
        profile = UserProfile(email="a@b.com", country="IN")
        with patch("backend.agents.access_control_agent.resolve_user_profile", return_value=profile):
            decision = agent.resolve(
                email="a@b.com",
                teams_country="GB",
                teams_timezone="America/New_York",
                query_region="Japan",
            )
        assert decision.effective_region == "Japan"
        assert decision.country_source == "query"

    def test_priority_2_bigquery_country(self, agent):
        """BQ country used when no query region."""
        profile = UserProfile(email="a@b.com", country="IN")
        with patch("backend.agents.access_control_agent.resolve_user_profile", return_value=profile):
            decision = agent.resolve(email="a@b.com", query_region="Global")
        assert decision.effective_region == "IN"
        assert decision.country_source == "bigquery"

    def test_priority_3_teams_country(self, agent):
        """Teams country used when BQ has no country."""
        profile = UserProfile(email="a@b.com", country=None)
        with patch("backend.agents.access_control_agent.resolve_user_profile", return_value=profile):
            decision = agent.resolve(
                email="a@b.com",
                teams_country="gb",
            )
        assert decision.effective_region == "GB"
        assert decision.country_source == "teams_country"

    def test_priority_4_teams_timezone(self, agent):
        """Timezone→country mapping when BQ and Teams country are empty."""
        profile = UserProfile(email="a@b.com", country=None)
        with patch("backend.agents.access_control_agent.resolve_user_profile", return_value=profile):
            with patch("backend.agents.access_control_agent.timezone_to_country", return_value="JP"):
                decision = agent.resolve(
                    email="a@b.com",
                    teams_timezone="Asia/Tokyo",
                )
        assert decision.effective_region == "JP"
        assert decision.country_source == "teams_timezone"

    def test_priority_5_global_default(self, agent):
        """Falls to Global when nothing is available."""
        profile = UserProfile(email="a@b.com", country=None)
        with patch("backend.agents.access_control_agent.resolve_user_profile", return_value=profile):
            decision = agent.resolve(email="a@b.com")
        assert decision.effective_region == "Global"
        assert decision.country_source is None

    def test_no_email_anonymous_user(self, agent):
        """No email → anonymous user, Global region."""
        decision = agent.resolve()
        assert decision.user_profile is None
        assert decision.effective_region == "Global"
        assert decision.country_source is None

    def test_bq_lookup_failure_falls_to_teams(self, agent):
        """BQ exception → falls to Teams country."""
        with patch("backend.agents.access_control_agent.resolve_user_profile", side_effect=Exception("BQ down")):
            decision = agent.resolve(
                email="a@b.com",
                teams_country="DE",
            )
        assert decision.effective_region == "DE"
        assert decision.country_source == "teams_country"
        assert decision.user_profile is None

    def test_query_region_global_is_ignored(self, agent):
        """query_region='Global' should not be treated as explicit country."""
        profile = UserProfile(email="a@b.com", country="IN")
        with patch("backend.agents.access_control_agent.resolve_user_profile", return_value=profile):
            decision = agent.resolve(email="a@b.com", query_region="global")
        assert decision.effective_region == "IN"
        assert decision.country_source == "bigquery"


# ─── Manager scope tests ─────────────────────────────────────────────────────

class TestManagerScope:
    """Test manager scope expansion."""

    def test_manager_gets_expanded_regions(self, agent):
        """Manager with direct reports in multiple countries gets expanded scope."""
        profile = UserProfile(
            email="mgr@b.com",
            country="IN",
            is_manager=True,
            direct_report_countries=["IN", "GB", "US"],
        )
        with patch("backend.agents.access_control_agent.resolve_user_profile", return_value=profile):
            decision = agent.resolve(email="mgr@b.com")
        assert decision.is_manager is True
        assert sorted(decision.allowed_regions) == ["GB", "IN", "US"]

    def test_regular_employee_no_expanded_regions(self, agent):
        """Regular employee gets no allowed_regions (None)."""
        profile = UserProfile(email="emp@b.com", country="IN", is_manager=False)
        with patch("backend.agents.access_control_agent.resolve_user_profile", return_value=profile):
            decision = agent.resolve(email="emp@b.com")
        assert decision.is_manager is False
        assert decision.allowed_regions is None

    def test_manager_no_country_data(self, agent):
        """Manager with no country data gets None allowed_regions."""
        profile = UserProfile(
            email="mgr@b.com",
            country=None,
            is_manager=True,
            direct_report_countries=None,
        )
        with patch("backend.agents.access_control_agent.resolve_user_profile", return_value=profile):
            decision = agent.resolve(email="mgr@b.com")
        assert decision.is_manager is True
        assert decision.allowed_regions is None

    def test_manager_country_included_in_scope(self, agent):
        """Manager's own country is always included in allowed_regions."""
        profile = UserProfile(
            email="mgr@b.com",
            country="JP",
            is_manager=True,
            direct_report_countries=["IN"],
        )
        with patch("backend.agents.access_control_agent.resolve_user_profile", return_value=profile):
            decision = agent.resolve(email="mgr@b.com")
        assert "JP" in decision.allowed_regions
        assert "IN" in decision.allowed_regions


# ─── AccessDecision data tests ───────────────────────────────────────────────

class TestAccessDecision:
    """Test the AccessDecision dataclass."""

    def test_decision_has_user_country(self, agent):
        """Decision includes user_country from profile."""
        profile = UserProfile(email="a@b.com", country="IN")
        with patch("backend.agents.access_control_agent.resolve_user_profile", return_value=profile):
            decision = agent.resolve(email="a@b.com")
        assert decision.user_country == "IN"

    def test_decision_defaults(self):
        """Default AccessDecision has sensible defaults."""
        d = AccessDecision()
        assert d.effective_region == "Global"
        assert d.country_source is None
        assert d.is_manager is False
        assert d.allowed_regions is None
        assert d.user_profile is None
        assert d.eligible is True
        assert d.denial_message is None


# ─── Country eligibility tests ────────────────────────────────────────────────

class TestCountryEligibility:
    """Test that users can only access countries they're authorized for."""

    def test_employee_queries_own_country_allowed(self, agent):
        """Employee querying their own country is allowed."""
        profile = UserProfile(email="a@b.com", country="IN", is_manager=False)
        with patch("backend.agents.access_control_agent.resolve_user_profile", return_value=profile):
            decision = agent.resolve(email="a@b.com", query_region="India")
        assert decision.eligible is True
        assert decision.effective_region == "India"
        assert decision.denial_message is None

    def test_employee_queries_other_country_denied(self, agent):
        """Employee querying a different country is denied."""
        profile = UserProfile(email="a@b.com", country="IN", is_manager=False)
        with patch("backend.agents.access_control_agent.resolve_user_profile", return_value=profile):
            decision = agent.resolve(email="a@b.com", query_region="Japan")
        assert decision.eligible is False
        assert decision.effective_region == "IN"  # restricted to own country
        assert "don't have access to Japan" in decision.denial_message

    def test_employee_queries_own_country_by_code_allowed(self, agent):
        """Employee querying own country by ISO code is allowed."""
        profile = UserProfile(email="a@b.com", country="IN", is_manager=False)
        with patch("backend.agents.access_control_agent.resolve_user_profile", return_value=profile):
            decision = agent.resolve(email="a@b.com", query_region="IN")
        assert decision.eligible is True

    def test_manager_queries_reportee_country_allowed(self, agent):
        """Manager can access a reportee's country."""
        profile = UserProfile(
            email="mgr@b.com", country="IN", is_manager=True,
            direct_report_countries=["IN", "GB", "US"],
        )
        with patch("backend.agents.access_control_agent.resolve_user_profile", return_value=profile):
            decision = agent.resolve(email="mgr@b.com", query_region="UK")
        assert decision.eligible is True
        assert decision.effective_region == "UK"

    def test_manager_queries_unauthorized_country_denied(self, agent):
        """Manager querying a country NOT in their scope is denied."""
        profile = UserProfile(
            email="mgr@b.com", country="IN", is_manager=True,
            direct_report_countries=["IN", "GB"],
        )
        with patch("backend.agents.access_control_agent.resolve_user_profile", return_value=profile):
            decision = agent.resolve(email="mgr@b.com", query_region="Japan")
        assert decision.eligible is False
        assert decision.effective_region == "IN"
        assert "As a manager" in decision.denial_message

    def test_no_query_region_no_eligibility_check(self, agent):
        """If user doesn't mention a country, no eligibility enforcement."""
        profile = UserProfile(email="a@b.com", country="IN", is_manager=False)
        with patch("backend.agents.access_control_agent.resolve_user_profile", return_value=profile):
            decision = agent.resolve(email="a@b.com", query_region=None)
        assert decision.eligible is True

    def test_query_region_global_no_eligibility_check(self, agent):
        """Querying 'Global' doesn't trigger eligibility enforcement."""
        profile = UserProfile(email="a@b.com", country="IN", is_manager=False)
        with patch("backend.agents.access_control_agent.resolve_user_profile", return_value=profile):
            decision = agent.resolve(email="a@b.com", query_region="Global")
        assert decision.eligible is True

    def test_anonymous_user_denied_specific_country(self, agent):
        """Anonymous user (no profile) can't access specific countries."""
        decision = agent.resolve(query_region="Japan")
        assert decision.eligible is False
        assert decision.effective_region == "Global"
        assert "couldn't verify your identity" in decision.denial_message

    def test_employee_country_name_matches_code(self, agent):
        """Employee in GB querying 'UK' (alias) is allowed."""
        profile = UserProfile(email="a@b.com", country="GB", is_manager=False)
        with patch("backend.agents.access_control_agent.resolve_user_profile", return_value=profile):
            decision = agent.resolve(email="a@b.com", query_region="UK")
        assert decision.eligible is True

    def test_employee_country_name_matches_full_name(self, agent):
        """Employee in US querying 'United States' (full name) is allowed."""
        profile = UserProfile(email="a@b.com", country="US", is_manager=False)
        with patch("backend.agents.access_control_agent.resolve_user_profile", return_value=profile):
            decision = agent.resolve(email="a@b.com", query_region="United States")
        assert decision.eligible is True

"""
AccessControlAgent — Location-Aware & Role-Based Access
────────────────────────────────────────────────────────
Dedicated agent responsible for:
  1. Resolving user identity & profile from BigQuery
  2. Determining user country via a 5-level priority chain
  3. Checking manager status & expanding scope for managers
  4. Producing an AccessDecision used by the orchestrator

Country Resolution Priority:
  1. User mentions country in the query   → highest
  2. BQ EMPLOYING_COUNTRY                 → most authoritative data source
  3. Teams profile country                → from MS Teams sign-in
  4. Teams timezone → country mapping     → fallback conversion
  5. "Global"                             → ultimate default

Manager Scope Expansion:
  • Regular employees see policies for their own country only.
  • Managers also see policies for all countries their direct reports are in.
"""
import logging
from dataclasses import dataclass, field

from google.adk.agents import BaseAgent
from google.adk.agents.invocation_context import InvocationContext
from google.adk.events import Event

from backend.common.bigquery_client import resolve_user_profile, UserProfile
from backend.common.timezone_country import timezone_to_country
from backend.agents.observability_agent import observability

logger = logging.getLogger("AccessControlAgent")


# ── Country code ↔ name normalization (shared with retrieval_agent) ───────────
_COUNTRY_NORMALIZE: dict[str, list[str]] = {
    "IN": ["india"],
    "GB": ["uk", "united kingdom"],
    "US": ["united states", "usa", "america"],
    "JP": ["japan"],
    "VN": ["vietnam"],
    "TH": ["thailand"],
    "SG": ["singapore"],
    "MY": ["malaysia"],
    "CN": ["china"],
    "KR": ["korea"],
    "AU": ["australia"],
    "NZ": ["new zealand"],
    "HK": ["hong kong"],
    "TW": ["taiwan"],
    "PL": ["poland"],
    "BE": ["belgium"],
    "DE": ["germany"],
    "FR": ["france"],
    "NL": ["netherlands"],
    "ES": ["spain"],
    "CA": ["canada"],
    "MX": ["mexico"],
    "BR": ["brazil"],
    "AE": ["uae", "dubai"],
    "ZA": ["south africa"],
    "IL": ["israel"],
    "IT": ["italy"],
    "SE": ["sweden"],
    "RO": ["romania"],
    "CZ": ["czech"],
    "PH": ["philippines"],
    "ID": ["indonesia"],
}

# Reverse map: name → code
_NAME_TO_CODE: dict[str, str] = {}
for _code, _names in _COUNTRY_NORMALIZE.items():
    _NAME_TO_CODE[_code.lower()] = _code
    for _n in _names:
        _NAME_TO_CODE[_n.lower()] = _code


def _normalize_country(value: str) -> str:
    """Normalize a country name/code to its ISO 2-letter code. Returns uppercase code or original."""
    return _NAME_TO_CODE.get(value.strip().lower(), value.strip().upper())


@dataclass
class AccessDecision:
    """The output of the access control agent — used by the orchestrator."""

    # User identity
    user_profile: UserProfile | None = None

    # Resolved country & source
    effective_region: str = "Global"
    country_source: str | None = None  # "query" | "bigquery" | "teams_country" | "teams_timezone" | None

    # Manager scope
    is_manager: bool = False
    allowed_regions: list[str] | None = None  # None = no restriction; list = restrict to these

    # Eligibility
    eligible: bool = True            # False = user is NOT authorized for the requested region
    denial_message: str | None = None  # Human-readable reason when eligible=False

    # Metadata
    user_country: str | None = None


class AccessControlAgent(BaseAgent):
    """
    Resolves the user's identity, location, and role-based access scope.

    Called once per request, before retrieval, to determine:
      • Who the user is (name, email, country)
      • What region to search (effective_region)
      • What additional regions are allowed (for managers)
    """

    name: str = "AccessControlAgent"
    description: str = (
        "Resolves user identity, location, and role-based access scope "
        "using BigQuery profiles and Teams context."
    )

    def resolve(
        self,
        email: str | None = None,
        teams_country: str | None = None,
        teams_timezone: str | None = None,
        query_region: str | None = None,
        session_id: str = "",
    ) -> AccessDecision:
        """
        Main entry point — resolves user access for a single request.

        Parameters
        ----------
        email : str | None
            User's email address (for BQ lookup).
        teams_country : str | None
            Country from MS Teams profile.
        teams_timezone : str | None
            Timezone from MS Teams profile (IANA format).
        query_region : str | None
            Region/country extracted from the user's query by QueryUnderstandingAgent.
        session_id : str
            For logging and observability.

        Returns
        -------
        AccessDecision
            Contains effective_region, allowed_regions, user profile, etc.
        """
        decision = AccessDecision()

        # ── Step 1: Resolve user profile from BigQuery ────────────────────────
        user_profile = self._resolve_profile(email, session_id)
        decision.user_profile = user_profile

        # ── Step 2a: Resolve the user's HOME country (BQ → Teams → TZ) ───────
        # This ALWAYS runs, regardless of query_region, so that:
        #   - profile.country gets backfilled from Teams/timezone if BQ is empty
        #   - eligibility has a valid authorized set to enforce against
        home_country, home_source = self._resolve_home_country(
            user_profile=user_profile,
            teams_country=teams_country,
            teams_timezone=teams_timezone,
            session_id=session_id,
        )
        decision.user_country = home_country if home_country != "Global" else None

        # ── Step 2b: Determine effective_region for search ────────────────────
        # If user mentioned a specific country → use that (Priority 1).
        # Otherwise → fall through to home_country.
        if query_region and query_region.lower() != "global":
            decision.effective_region = query_region
            decision.country_source = "query"
        else:
            decision.effective_region = home_country
            decision.country_source = home_source

        # ── Step 3: Manager scope expansion ───────────────────────────────────
        if user_profile and user_profile.is_manager:
            decision.is_manager = True
            decision.allowed_regions = self._expand_manager_scope(
                user_profile, session_id
            )

        # ── Step 4: Eligibility check ─────────────────────────────────────────
        # If user mentioned a country in the query, verify they're authorized.
        # Employees can only access their own country.
        # Managers can access own country + reportee countries.
        # If no profile exists (anonymous), allow Global only.
        self._check_eligibility(decision, query_region, session_id)

        logger.info(
            f"[AccessControl][{session_id}] Decision: "
            f"region={decision.effective_region}, source={decision.country_source}, "
            f"is_manager={decision.is_manager}, eligible={decision.eligible}, "
            f"allowed_regions={decision.allowed_regions}"
        )

        observability.emit(
            session_id, self.name, "resolve",
            0, "ok",
            {
                "effective_region": decision.effective_region,
                "country_source": decision.country_source,
                "is_manager": decision.is_manager,
                "allowed_regions": decision.allowed_regions,
                "eligible": decision.eligible,
            },
        )

        return decision

    # ── Step 1: Profile resolution ────────────────────────────────────────────

    def _resolve_profile(
        self, email: str | None, session_id: str
    ) -> UserProfile | None:
        """Look up the user in BigQuery and return their profile."""
        if not email:
            logger.info(f"[AccessControl][{session_id}] No email provided — anonymous user")
            return None

        try:
            profile = resolve_user_profile(email)
            logger.info(
                f"[AccessControl][{session_id}] BQ profile: "
                f"name={profile.name}, country={profile.country}, "
                f"is_manager={profile.is_manager}"
            )
            return profile
        except Exception as exc:
            logger.warning(
                f"[AccessControl][{session_id}] BQ lookup failed for {email}: {exc}"
            )
            return None

    # ── Step 2a: Resolve user's HOME country ──────────────────────────────────

    def _resolve_home_country(
        self,
        user_profile: UserProfile | None,
        teams_country: str | None,
        teams_timezone: str | None,
        session_id: str,
    ) -> tuple[str, str | None]:
        """
        Resolve the user's home country using the fallback chain:
          BQ → Teams country → Teams timezone → Global

        This intentionally SKIPS query_region because we need to know
        the user's actual country for eligibility enforcement.
        Backfills user_profile.country when a fallback provides it.

        Returns (home_country_code, source).
        """

        # Priority 2: BQ EMPLOYING_COUNTRY
        if user_profile and user_profile.country:
            logger.info(
                f"[AccessControl][{session_id}] Home country from BQ: {user_profile.country}"
            )
            return user_profile.country, "bigquery"

        # Priority 3: Teams profile country
        if teams_country:
            country = teams_country.strip().upper()
            logger.info(
                f"[AccessControl][{session_id}] Home country from Teams profile: {country}"
            )
            # Backfill BQ profile so eligibility/scope can use it
            if user_profile:
                user_profile.country = country
            return country, "teams_country"

        # Priority 4: Teams timezone → country mapping
        if teams_timezone:
            tz_country = timezone_to_country(teams_timezone)
            if tz_country:
                logger.info(
                    f"[AccessControl][{session_id}] Home country from timezone "
                    f"'{teams_timezone}': {tz_country}"
                )
                if user_profile:
                    user_profile.country = tz_country
                return tz_country, "teams_timezone"

        # Priority 5: Global default
        logger.info(f"[AccessControl][{session_id}] No home country resolved — using Global")
        return "Global", None

    # ── Step 3: Manager scope expansion ───────────────────────────────────────

    def _expand_manager_scope(
        self, profile: UserProfile, session_id: str
    ) -> list[str] | None:
        """
        For managers, return the list of countries they can access:
          own country + all direct-report countries.

        Returns None if no restriction applies (e.g. no country data).
        """
        countries: set[str] = set()

        if profile.country:
            countries.add(profile.country)

        if profile.direct_report_countries:
            countries.update(profile.direct_report_countries)

        if countries:
            regions = sorted(countries)
            logger.info(
                f"[AccessControl][{session_id}] Manager scope: {regions}"
            )
            return regions

        logger.info(
            f"[AccessControl][{session_id}] Manager has no country data — no region restriction"
        )
        return None

    # ── Step 4: Eligibility enforcement ────────────────────────────────────

    def _check_eligibility(
        self,
        decision: AccessDecision,
        query_region: str | None,
        session_id: str,
    ) -> None:
        """
        Validates that the user is authorized to access the requested country.

        Rules:
          • If user did NOT mention a country in the query → eligible (uses resolved country)
          • If user mentioned a country:
              - Employee: eligible only if it matches their own country
              - Manager:  eligible only if it's in their allowed_regions
              - Anonymous (no profile): eligible only for Global
          • If not eligible → rewrite effective_region to their own country
            and set denial_message
        """
        # Only enforce when user explicitly asked for a specific country
        if not query_region or query_region.lower() == "global":
            return  # no enforcement needed

        requested_code = _normalize_country(query_region)
        profile = decision.user_profile

        # Anonymous user — no profile, allow only Global
        if not profile:
            logger.warning(
                f"[AccessControl][{session_id}] Anonymous user requested '{query_region}' "
                f"— restricting to Global"
            )
            decision.eligible = False
            decision.effective_region = "Global"
            decision.denial_message = (
                f"I couldn't verify your identity to access {query_region} policies. "
                f"Please ensure your email is available through Teams integration."
            )
            return

        # Build the set of countries this user can access
        authorized: set[str] = set()
        if profile.country:
            authorized.add(_normalize_country(profile.country))

        if decision.is_manager and decision.allowed_regions:
            for r in decision.allowed_regions:
                authorized.add(_normalize_country(r))

        # If we have no country data at all — restrict to Global
        if not authorized:
            logger.warning(
                f"[AccessControl][{session_id}] No country data for user — "
                f"cannot authorize '{query_region}'. Restricting to Global."
            )
            decision.eligible = False
            decision.effective_region = "Global"
            decision.denial_message = (
                f"Your country could not be determined from any source. "
                f"Cannot verify access to {query_region} policies. "
                f"Please ensure your Teams profile has a valid timezone or country."
            )
            return

        # Check if requested country is in authorized set
        if requested_code in authorized:
            logger.info(
                f"[AccessControl][{session_id}] Eligibility OK: "
                f"'{query_region}' ({requested_code}) is in {sorted(authorized)}"
            )
            return

        # NOT eligible — deny and rewrite to user's own country
        own_country = profile.country or "Global"
        logger.warning(
            f"[AccessControl][{session_id}] Eligibility DENIED: "
            f"'{query_region}' ({requested_code}) not in authorized {sorted(authorized)}. "
            f"Restricting to {own_country}."
        )
        decision.eligible = False
        decision.effective_region = own_country
        decision.country_source = "eligibility_override"

        if decision.is_manager:
            region_list = ", ".join(sorted(authorized))
            decision.denial_message = (
                f"You don't have access to {query_region} policies. "
                f"As a manager, you can access policies for: {region_list}. "
                f"Showing results for {own_country} instead."
            )
        else:
            decision.denial_message = (
                f"You don't have access to {query_region} policies. "
                f"As an employee based in {own_country}, you can only access "
                f"{own_country} policies. Showing results for {own_country} instead."
            )

    # ── ADK async interface (required by BaseAgent) ───────────────────────────
    async def _run_async_impl(self, ctx: InvocationContext):
        yield Event(author=self.name, content={"status": "access_control_ready"})


# Module-level singleton
access_control_agent = AccessControlAgent()

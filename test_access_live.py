"""
Live Access Control Test — Real BigQuery + Teams Simulation
────────────────────────────────────────────────────────────
Tests the full 5-level country resolution chain with real BQ data:

  Priority 1: User mentions country in query
  Priority 2: BQ EMPLOYING_COUNTRY
  Priority 3: Teams profile country (passed via teams_country)
  Priority 4: Teams timezone → country conversion (passed via teams_timezone)
  Priority 5: "Global" default

User profiles (simulating real Teams integration):
  • Sharon Lee      — BQ has country=SG.  Teams sends country=SG (location from Teams).
  • Vinay Rao       — BQ has country=IN.  No Teams context needed (BQ is authoritative).
  • Poornima R.     — BQ has NO country.  Teams timezone=Europe/London → resolves to GB.
  • Deepanjan Maiti — BQ has NO country.  Teams timezone=America/New_York → resolves to US.

Usage:
    python test_access_live.py
"""
import os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

os.environ.setdefault("PROJECT_ID", "hd-procurement-poc-gemini")
os.environ.setdefault("REGION", "us-central1")
os.environ.setdefault("TENANT", "hd-skye")
os.environ.setdefault("MODEL_ARMOR_ENABLED", "false")

from backend.agents.access_control_agent import AccessControlAgent, AccessDecision  # noqa: E402

agent = AccessControlAgent()

passed = 0
failed = 0
total = 0


def divider(char="─", width=90):
    print(char * width)


def print_decision(label: str, d: AccessDecision, expect_eligible: bool | None = None,
                   expect_region: str | None = None):
    global passed, failed, total
    total += 1

    icon = "✅" if d.eligible else "🚫"
    elig_check = ""
    region_check = ""

    if expect_eligible is not None:
        if d.eligible == expect_eligible:
            elig_check = "  ✓"
            passed_elig = True
        else:
            elig_check = f"  ✗ expected {expect_eligible}"
            passed_elig = False

    if expect_region is not None:
        if d.effective_region == expect_region:
            region_check = "  ✓"
            passed_region = True
        else:
            region_check = f"  ✗ expected {expect_region}"
            passed_region = False

    both_ok = True
    if expect_eligible is not None and not passed_elig:
        both_ok = False
    if expect_region is not None and not passed_region:
        both_ok = False

    if both_ok:
        passed += 1
    else:
        failed += 1

    status = "PASS" if both_ok else "FAIL"
    print(f"    {icon} [{label}]  [{status}]")
    print(f"       Region:    {d.effective_region}{region_check}")
    print(f"       Source:    {d.country_source}")
    print(f"       Eligible:  {d.eligible}{elig_check}")
    if d.denial_message:
        print(f"       Denial:    {d.denial_message}")


def print_profile(d: AccessDecision):
    p = d.user_profile
    if not p:
        print("  ⚠️  BQ lookup returned no profile")
        return
    print(f"  Name:             {p.name}")
    print(f"  BQ Country:       {p.country}")
    print(f"  Location:         {p.location}")
    print(f"  Job Title:        {p.job_title}")
    print(f"  Department:       {p.department}")
    print(f"  Is Manager:       {p.is_manager}")
    if p.direct_report_countries:
        print(f"  Report Countries: {p.direct_report_countries}")


# ══════════════════════════════════════════════════════════════════════════════
#  USER 1: Sharon Lee — Manager, BQ country=SG, Teams country=SG
#  Reportees in: MY, SG, IN, AU
#  Expected: can access SG, MY, IN, AU. Denied for UK, JP, US.
# ══════════════════════════════════════════════════════════════════════════════

def test_sharon():
    email = "sharon.lee@hitachidigital.com"
    teams_country = "SG"  # Teams sends her location as Singapore

    divider("═")
    print(f"  USER 1: Sharon Lee — {email}")
    print(f"  Teams context: country={teams_country}")
    divider("─")

    # Profile lookup
    d0 = agent.resolve(email=email, teams_country=teams_country,
                       session_id="sharon-profile")
    print_profile(d0)
    print()
    print("  Scenarios:")

    # A: No country in query → should use BQ country (SG)
    d = agent.resolve(email=email, teams_country=teams_country,
                      session_id="sharon-A")
    print_decision("No country in query → BQ country SG", d,
                   expect_eligible=True, expect_region="SG")

    # B: Query own country SG → ALLOWED
    d = agent.resolve(email=email, teams_country=teams_country,
                      query_region="SG", session_id="sharon-B")
    print_decision("Query own country 'SG' → ALLOWED", d,
                   expect_eligible=True, expect_region="SG")

    # C: Query 'Singapore' (full name) → ALLOWED
    d = agent.resolve(email=email, teams_country=teams_country,
                      query_region="Singapore", session_id="sharon-C")
    print_decision("Query 'Singapore' → ALLOWED", d,
                   expect_eligible=True, expect_region="Singapore")

    # D: Query 'India' (reportee country) → ALLOWED
    d = agent.resolve(email=email, teams_country=teams_country,
                      query_region="India", session_id="sharon-D")
    print_decision("Query 'India' (reportee) → ALLOWED", d,
                   expect_eligible=True, expect_region="India")

    # E: Query 'Australia' (reportee country) → ALLOWED
    d = agent.resolve(email=email, teams_country=teams_country,
                      query_region="Australia", session_id="sharon-E")
    print_decision("Query 'Australia' (reportee) → ALLOWED", d,
                   expect_eligible=True, expect_region="Australia")

    # F: Query 'Malaysia' (reportee country) → ALLOWED
    d = agent.resolve(email=email, teams_country=teams_country,
                      query_region="Malaysia", session_id="sharon-F")
    print_decision("Query 'Malaysia' (reportee) → ALLOWED", d,
                   expect_eligible=True, expect_region="Malaysia")

    # G: Query 'UK' → DENIED (not in SG/MY/IN/AU)
    d = agent.resolve(email=email, teams_country=teams_country,
                      query_region="UK", session_id="sharon-G")
    print_decision("Query 'UK' → DENIED", d,
                   expect_eligible=False, expect_region="SG")

    # H: Query 'Japan' → DENIED
    d = agent.resolve(email=email, teams_country=teams_country,
                      query_region="Japan", session_id="sharon-H")
    print_decision("Query 'Japan' → DENIED", d,
                   expect_eligible=False, expect_region="SG")

    # I: Query 'United States' → DENIED
    d = agent.resolve(email=email, teams_country=teams_country,
                      query_region="United States", session_id="sharon-I")
    print_decision("Query 'United States' → DENIED", d,
                   expect_eligible=False, expect_region="SG")

    # J: Query 'Global' → No enforcement, uses BQ country
    d = agent.resolve(email=email, teams_country=teams_country,
                      query_region="Global", session_id="sharon-J")
    print_decision("Query 'Global' → no enforcement", d,
                   expect_eligible=True, expect_region="SG")

    print()


# ══════════════════════════════════════════════════════════════════════════════
#  USER 2: Vinay Rao — Manager, BQ country=IN, no Teams context needed
#  Reportees in: GB, IN
#  Expected: can access IN, GB (UK). Denied for JP, US, SG.
# ══════════════════════════════════════════════════════════════════════════════

def test_vinay():
    email = "vinay.rao@hitachidigital.com"

    divider("═")
    print(f"  USER 2: Vinay Rao — {email}")
    print(f"  Teams context: (none) — BQ has country=IN")
    divider("─")

    d0 = agent.resolve(email=email, session_id="vinay-profile")
    print_profile(d0)
    print()
    print("  Scenarios:")

    # A: No query country → BQ country IN
    d = agent.resolve(email=email, session_id="vinay-A")
    print_decision("No country in query → BQ country IN", d,
                   expect_eligible=True, expect_region="IN")

    # B: Query 'India' → ALLOWED (own country)
    d = agent.resolve(email=email, query_region="India",
                      session_id="vinay-B")
    print_decision("Query 'India' (own) → ALLOWED", d,
                   expect_eligible=True, expect_region="India")

    # C: Query 'UK' → ALLOWED (reportee country GB)
    d = agent.resolve(email=email, query_region="UK",
                      session_id="vinay-C")
    print_decision("Query 'UK' (reportee GB) → ALLOWED", d,
                   expect_eligible=True, expect_region="UK")

    # D: Query 'GB' → ALLOWED (ISO code)
    d = agent.resolve(email=email, query_region="GB",
                      session_id="vinay-D")
    print_decision("Query 'GB' (ISO code) → ALLOWED", d,
                   expect_eligible=True, expect_region="GB")

    # E: Query 'Japan' → DENIED
    d = agent.resolve(email=email, query_region="Japan",
                      session_id="vinay-E")
    print_decision("Query 'Japan' → DENIED", d,
                   expect_eligible=False, expect_region="IN")

    # F: Query 'United States' → DENIED
    d = agent.resolve(email=email, query_region="United States",
                      session_id="vinay-F")
    print_decision("Query 'United States' → DENIED", d,
                   expect_eligible=False, expect_region="IN")

    # G: Query 'Singapore' → DENIED
    d = agent.resolve(email=email, query_region="Singapore",
                      session_id="vinay-G")
    print_decision("Query 'Singapore' → DENIED", d,
                   expect_eligible=False, expect_region="IN")

    # H: Query 'Global' → No enforcement
    d = agent.resolve(email=email, query_region="Global",
                      session_id="vinay-H")
    print_decision("Query 'Global' → no enforcement", d,
                   expect_eligible=True, expect_region="IN")

    print()


# ══════════════════════════════════════════════════════════════════════════════
#  USER 3: Poornima Ramaswamy — Employee, BQ has NO country
#  Teams timezone = Europe/London → resolves to GB
#  Expected: can access GB (UK) only. Denied for IN, JP, US.
# ══════════════════════════════════════════════════════════════════════════════

def test_poornima():
    email = "poornima.ramaswamy@hitachidigital.com"
    teams_tz = "Europe/London"  # timezone from Teams → converts to GB

    divider("═")
    print(f"  USER 3: Poornima Ramaswamy — {email}")
    print(f"  Teams context: timezone={teams_tz} → country=GB")
    divider("─")

    d0 = agent.resolve(email=email, teams_timezone=teams_tz,
                       session_id="poornima-profile")
    print_profile(d0)
    print()
    print("  Scenarios:")

    # A: No query country → timezone resolves to GB
    d = agent.resolve(email=email, teams_timezone=teams_tz,
                      session_id="poornima-A")
    print_decision("No country in query → timezone→GB", d,
                   expect_eligible=True, expect_region="GB")

    # B: Query 'UK' → ALLOWED (matches timezone country GB)
    d = agent.resolve(email=email, teams_timezone=teams_tz,
                      query_region="UK", session_id="poornima-B")
    print_decision("Query 'UK' → ALLOWED (matches tz→GB)", d,
                   expect_eligible=True, expect_region="UK")

    # C: Query 'GB' → ALLOWED
    d = agent.resolve(email=email, teams_timezone=teams_tz,
                      query_region="GB", session_id="poornima-C")
    print_decision("Query 'GB' → ALLOWED", d,
                   expect_eligible=True, expect_region="GB")

    # D: Query 'United Kingdom' → ALLOWED
    d = agent.resolve(email=email, teams_timezone=teams_tz,
                      query_region="United Kingdom", session_id="poornima-D")
    print_decision("Query 'United Kingdom' → ALLOWED", d,
                   expect_eligible=True, expect_region="United Kingdom")

    # E: Query 'India' → DENIED (timezone says GB, not IN)
    d = agent.resolve(email=email, teams_timezone=teams_tz,
                      query_region="India", session_id="poornima-E")
    print_decision("Query 'India' → DENIED (tz=GB)", d,
                   expect_eligible=False, expect_region="GB")

    # F: Query 'Japan' → DENIED
    d = agent.resolve(email=email, teams_timezone=teams_tz,
                      query_region="Japan", session_id="poornima-F")
    print_decision("Query 'Japan' → DENIED (tz=GB)", d,
                   expect_eligible=False, expect_region="GB")

    # G: Query 'United States' → DENIED
    d = agent.resolve(email=email, teams_timezone=teams_tz,
                      query_region="United States", session_id="poornima-G")
    print_decision("Query 'United States' → DENIED (tz=GB)", d,
                   expect_eligible=False, expect_region="GB")

    # H: Query 'Global' → No enforcement, uses timezone country
    d = agent.resolve(email=email, teams_timezone=teams_tz,
                      query_region="Global", session_id="poornima-H")
    print_decision("Query 'Global' → no enforcement", d,
                   expect_eligible=True, expect_region="GB")

    print()


# ══════════════════════════════════════════════════════════════════════════════
#  USER 4: Deepanjan Maiti — Manager (no reportees), BQ has NO country
#  Teams timezone = America/New_York → resolves to US
#  Expected: can access US only. Denied for IN, GB, JP. (No reportees)
# ══════════════════════════════════════════════════════════════════════════════

def test_deepanjan():
    email = "deepanjan.maiti@hitachidigital.com"
    teams_tz = "America/New_York"  # timezone from Teams → converts to US

    divider("═")
    print(f"  USER 4: Deepanjan Maiti — {email}")
    print(f"  Teams context: timezone={teams_tz} → country=US")
    divider("─")

    d0 = agent.resolve(email=email, teams_timezone=teams_tz,
                       session_id="deepanjan-profile")
    print_profile(d0)
    print()
    print("  Scenarios:")

    # A: No query country → timezone resolves to US
    d = agent.resolve(email=email, teams_timezone=teams_tz,
                      session_id="deepanjan-A")
    print_decision("No country in query → timezone→US", d,
                   expect_eligible=True, expect_region="US")

    # B: Query 'United States' → ALLOWED (matches tz→US)
    d = agent.resolve(email=email, teams_timezone=teams_tz,
                      query_region="United States", session_id="deepanjan-B")
    print_decision("Query 'United States' → ALLOWED", d,
                   expect_eligible=True, expect_region="United States")

    # C: Query 'US' → ALLOWED (ISO code)
    d = agent.resolve(email=email, teams_timezone=teams_tz,
                      query_region="US", session_id="deepanjan-C")
    print_decision("Query 'US' → ALLOWED", d,
                   expect_eligible=True, expect_region="US")

    # D: Query 'USA' → ALLOWED (alias)
    d = agent.resolve(email=email, teams_timezone=teams_tz,
                      query_region="USA", session_id="deepanjan-D")
    print_decision("Query 'USA' → ALLOWED (alias)", d,
                   expect_eligible=True, expect_region="USA")

    # E: Query 'India' → DENIED (tz=US, no reportees)
    d = agent.resolve(email=email, teams_timezone=teams_tz,
                      query_region="India", session_id="deepanjan-E")
    print_decision("Query 'India' → DENIED (tz=US)", d,
                   expect_eligible=False, expect_region="US")

    # F: Query 'UK' → DENIED
    d = agent.resolve(email=email, teams_timezone=teams_tz,
                      query_region="UK", session_id="deepanjan-F")
    print_decision("Query 'UK' → DENIED (tz=US)", d,
                   expect_eligible=False, expect_region="US")

    # G: Query 'Japan' → DENIED
    d = agent.resolve(email=email, teams_timezone=teams_tz,
                      query_region="Japan", session_id="deepanjan-G")
    print_decision("Query 'Japan' → DENIED (tz=US)", d,
                   expect_eligible=False, expect_region="US")

    # H: Query 'Singapore' → DENIED
    d = agent.resolve(email=email, teams_timezone=teams_tz,
                      query_region="Singapore", session_id="deepanjan-H")
    print_decision("Query 'Singapore' → DENIED (tz=US)", d,
                   expect_eligible=False, expect_region="US")

    # I: Query 'Global' → No enforcement
    d = agent.resolve(email=email, teams_timezone=teams_tz,
                      query_region="Global", session_id="deepanjan-I")
    print_decision("Query 'Global' → no enforcement", d,
                   expect_eligible=True, expect_region="US")

    print()


# ── Main ──────────────────────────────────────────────────────────────────────

def main():
    print()
    divider("═")
    print("  LIVE ACCESS CONTROL TEST — BigQuery + Teams Timezone + Eligibility")
    print("  5-level priority chain: Query → BQ → Teams Country → Teams TZ → Global")
    divider("═")
    print()

    test_sharon()
    test_vinay()
    test_poornima()
    test_deepanjan()

    divider("═")
    print(f"  RESULTS: {passed} passed, {failed} failed  (out of {total} scenarios)")
    divider("═")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    exit(main())

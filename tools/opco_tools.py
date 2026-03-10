"""
opco_tools.py - OPCO classification, HV filtering, holiday/pcard detection.
Shared utility used by guardrails_agent and retrieval_agent.
"""
import os
import re

# ─── Hitachi Vantara Patterns ────────────────────────────────────────────────
HV_PATTERNS = [
    r'(?:^|[-_ \s])hv(?:[-_ \s\d]|$)',
    r'hitachi[\s_-]?vantara',
]
HV_RE = re.compile("|".join(HV_PATTERNS), re.IGNORECASE)

# ─── OPCO Detection ─────────────────────────────────────────────────────────
OPCO_MAP = [
    (re.compile(r'\bhds\b|hitachi[\s_-]?digital[\s_-]?services|hitachids', re.IGNORECASE), "Hitachi Digital Services (HDS)"),
    (re.compile(r'\bgl\b|globallogic|global[\s_-]?logic', re.IGNORECASE), "GlobalLogic (GL)"),
    (re.compile(r'\bhd\b|hitachi[\s_-]?digital(?![\s_-]?services)', re.IGNORECASE), "Hitachi Digital (HD)"),
    (re.compile(r'global|anti[\s_-]?bribery|anti[\s_-]?corruption|procurement|travel[\s_-]?and[\s_-]?expense|expense[\s_-]?policy|gift|award|corporate[\s_-]?card|cybersecurity|p[\s_-]?card', re.IGNORECASE), "Global (All OPCOs)"),
]

HV_QUERY_PATTERNS = [
    r'\bhitachi[\s_-]?vantara\b', r'\bvantara\b',
    r'\bhv\s+(?:policy|policies|payroll|benefit|leave|holiday|rule)',
    r'(?:policy|policies|payroll|benefit|leave|holiday|rule)\s+(?:for|of|at|in)\s+hv\b',
]
HV_QUERY_RE = re.compile("|".join(HV_QUERY_PATTERNS), re.IGNORECASE)


def is_hv_source(source: str) -> bool:
    if not source:
        return False
    return bool(HV_RE.search(os.path.basename(source)))


def get_opco_entity(source: str) -> str:
    if not source:
        return "Unknown"
    name = os.path.basename(source).lower()
    for pattern, label in OPCO_MAP:
        if pattern.search(name):
            return label
    return "Regional/Other"


def is_hv_query(query: str) -> bool:
    return bool(HV_QUERY_RE.search(query)) if query else False


def get_user_opco(email: str) -> str:
    if not email:
        return "Unknown"
    email = email.lower()
    if "hitachivantara" in email:
        return "Hitachi Vantara (HV)"
    if "hitachids" in email or "hitachi-ds" in email:
        return "Hitachi Digital Services (HDS)"
    if "globallogic" in email:
        return "GlobalLogic (GL)"
    if "hitachidigital" in email:
        return "Hitachi Digital (HD)"
    return "Regional/Other"


def filter_hv_results(results: list) -> list:
    return results


def build_opco_context_note(results: list) -> str:
    if not results:
        return ""
    seen = {}
    for r in results:
        src = r.get("source", "")
        bn = os.path.basename(src)
        if bn and bn not in seen:
            seen[bn] = get_opco_entity(src)
    if not seen:
        return ""
    lines = ["OPCO ENTITY CONTEXT:"]
    for fn, entity in seen.items():
        lines.append(f"  - {fn} → {entity}")
    return "\n".join(lines)


# ─── Holiday helpers ─────────────────────────────────────────────────────────
HOLIDAY_KEYWORDS = {
    "holiday", "holidays", "public holiday", "day off", "days off",
    "bank holiday", "national holiday", "paid holiday", "company holiday",
    "observed holiday", "annual holiday", "leave calendar", "holiday calendar",
    "holiday list", "holiday schedule", "festival", "festivals", "public holidays",
    "vacation", "vacations",
}


def is_holiday_query(query: str) -> bool:
    if not query:
        return False
    q = query.lower()
    return any(kw in q for kw in HOLIDAY_KEYWORDS)


def is_holiday_file(source: str) -> bool:
    if not source:
        return False
    return "holiday" in os.path.basename(source).lower()


def prioritize_holiday_results(results: list) -> list:
    holidays = [r for r in results if is_holiday_file(r.get("source", ""))]
    others = [r for r in results if not is_holiday_file(r.get("source", ""))]
    return holidays + others


# ─── P-Card helpers ──────────────────────────────────────────────────────────
PCARD_KEYWORDS = {"p-card", "pcard", "procurement card", "corporate card", "cardholder", "credit card", "business card"}


def is_p_card_query(query: str) -> bool:
    if not query:
        return False
    q = query.lower()
    return any(kw in q for kw in PCARD_KEYWORDS)


def is_pcard_file(source: str) -> bool:
    if not source:
        return False
    name = os.path.basename(source).lower()
    is_dedicated = ("corporate" in name and "card" in name) or "pcard" in name or "p-card" in name
    is_trap = "gift" in name or "faq" in name
    return is_dedicated and not is_trap


def prioritize_pcard_results(results: list) -> list:
    pcards = [r for r in results if is_pcard_file(r.get("source", ""))]
    others = [r for r in results if not is_pcard_file(r.get("source", ""))]
    return pcards + others

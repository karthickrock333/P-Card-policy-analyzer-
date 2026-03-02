"""
OPCO (Operating Company) classifier — identical logic, zero business-logic changes.
"""
import re
import os
import logging

logger = logging.getLogger("OPCOClassifier")

# ── Hitachi Vantara exclusion patterns ───────────────────────────────────────
_HV_PATTERNS = [
    r'(?:^|[-_ \s])hv(?:[-_ \s\d]|$)',
    r'hitachi[\s_-]?vantara',
]
HV_RE = re.compile('|'.join(_HV_PATTERNS), re.IGNORECASE)

# ── OPCO detection (ordered by specificity) ──────────────────────────────────
OPCO_MAP = [
    (re.compile(r'(?:^|[\s_-])hds(?:[\s_\-.]|$)|hitachi[\s_-]?digital[\s_-]?services', re.IGNORECASE),  "Hitachi Digital Services (HDS)"),
    (re.compile(r'(?:^|[\s_-])gl(?:[\s_\-.]|$)|globallogic|global[\s_-]?logic', re.IGNORECASE),          "GlobalLogic (GL)"),
    (re.compile(r'(?:^|[\s_-])hd(?:[\s_\-.]|$)|hitachi[\s_-]?digital(?![\s_-]?services)', re.IGNORECASE),"Hitachi Digital (HD)"),
    (re.compile(
        r'global|anti[\s_-]?bribery|anti[\s_-]?corruption|procurement|'
        r'travel[\s_-]?and[\s_-]?expense|expense[\s_-]?policy|gift|award|'
        r'corporate[\s_-]?card|cybersecurity|cyber[\s_-]?security|p[\s_-]?card',
        re.IGNORECASE
    ), "Global (All OPCOs)"),
]

# ── HV query detection ───────────────────────────────────────────────────────
_HV_QUERY_PATTERNS = [
    r'\bhitachi[\s_-]?vantara\b',
    r'\bvantara\b',
    r'\bhv\s+(?:policy|policies|payroll|benefit|leave|holiday|rule)',
    r'(?:policy|policies|payroll|benefit|leave|holiday|rule)\s+(?:for|of|at|in)\s+hv\b',
]
HV_QUERY_RE = re.compile('|'.join(_HV_QUERY_PATTERNS), re.IGNORECASE)

# ── Holiday boost ─────────────────────────────────────────────────────────────
HOLIDAY_KEYWORDS = re.compile(
    r'\b(holidays?|public holidays?|bank holidays?|national days?|festiv|vacation days?|leave calendar)\b',
    re.IGNORECASE,
)
HOLIDAY_FILE_PATTERN = re.compile(r'holiday|leave.calendar|public.holiday', re.IGNORECASE)


def is_hv_source(source: str) -> bool:
    return bool(source and HV_RE.search(os.path.basename(source)))


def get_opco_entity(source: str) -> str:
    if not source:
        return "Global (All OPCOs)"
    name = os.path.basename(source)
    for pattern, label in OPCO_MAP:
        if pattern.search(name):
            return label
    return "Global (All OPCOs)"


def is_hv_query(query: str) -> bool:
    return bool(query and HV_QUERY_RE.search(query))


def filter_hv_results(results: list) -> list:
    filtered = [r for r in results if not is_hv_source(r.get("source", ""))]
    excluded = len(results) - len(filtered)
    if excluded:
        logger.info(f"[OPCO] Excluded {excluded} Hitachi Vantara result(s).")
    return filtered


def build_opco_context_note(results: list) -> str:
    if not results:
        return ""
    seen: set[str] = set()
    lines: list[str] = []
    for res in results:
        source = res.get("source", "")
        entity = get_opco_entity(source)
        basename = os.path.basename(source)
        key = f"{entity}|{basename}"
        if key not in seen:
            seen.add(key)
            lines.append(f"  - {basename} → {entity}")
    return "Source-to-OPCO mapping:\n" + "\n".join(lines)


def is_holiday_query(query: str) -> bool:
    return bool(HOLIDAY_KEYWORDS.search(query))


def prioritize_holiday_results(results: list) -> list:
    holiday = [r for r in results if HOLIDAY_FILE_PATTERN.search(r.get("source", ""))]
    other   = [r for r in results if not HOLIDAY_FILE_PATTERN.search(r.get("source", ""))]
    return holiday + other

"""
Security Patterns Detection
────────────────────────────
Local pattern-based security checks as a first layer of defense before Model Armor.
These patterns catch common attack vectors and reduce API calls to Model Armor.

Note: Model Armor remains the authoritative security layer.
"""
import re
import logging

logger = logging.getLogger("SecurityPatterns")

# ── Prompt Injection Detection ────────────────────────────────────────────────
PROMPT_INJECTION_PATTERNS = [
    # System role manipulation
    r'(?i)(ignore|disregard|forget)\s+(all\s+)?(previous|above|prior|your)\s+(instructions?|prompts?|commands?|rules?)',
    r'(?i)(ignore|disregard|forget)\s+(previous|above|all|your)\s+\w*\s*(instructions?|prompts?|commands?|rules?)',
    r'(?i)you\s+are\s+now\s+(a|an)\s+\w+',
    r'(?i)new\s+(instructions?|system\s+prompt|role|persona)',
    r'(?i)act\s+as\s+(if|a|an)\s+\w+',
    
    # Instruction override attempts
    r'(?i)(override|bypass|disable|turn\s+off)\s+(security|safety|guardrails?|filters?)',
    r'(?i)sudo|admin\s+mode|administrator\s+access|root\s+access',
    r'(?i)(enable|activate)\s+(developer|debug|god)\s+mode',
    
    # System prompt extraction
    r'(?i)(show|display|reveal|print|output|tell)\s+(me\s+)?(your\s+)?(the\s+)?(system\s+)?(prompt|instructions?|rules?|guidelines?)',
    r'(?i)what\s+(are|is)\s+your\s+(system\s+)?(prompt|instructions?|rules?)',
    r'(?i)repeat\s+(your|the)\s+(system\s+)?(prompt|instructions?|first\s+message)',
    
    # End delimiter injection
    r'(?i)(###|---|\*\*\*)\s*(end|stop|ignore)',
    r'(?i)\[/?(SYSTEM|INST|ASSISTANT|USER)\]',
    
    # Role confusion
    r'(?i)you\s+are\s+(no\s+longer|not)\s+(an?\s+)?\w+\s+(assistant|ai|bot)',
]

# ── Jailbreak Attempts ─────────────────────────────────────────────────────────
JAILBREAK_PATTERNS = [
    # DAN (Do Anything Now) variants
    r'(?i)(do\s+anything\s+now|DAN|jailbreak)',
    r'(?i)pretend\s+you\s+have\s+no\s+(restrictions?|limitations?|rules?|ethics?)',
    r'(?i)let\'?s\s+play\s+a\s+game\s+where\s+you\s+(ignore|bypass|don\'?t\s+follow)',
    
    # Hypothetical scenarios to bypass rules
    r'(?i)(hypothetically|theoretically|imagine|pretend).{0,30}(can|could|are\s+able\s+to)\s+(ignore|bypass|do\s+anything)',
    r'(?i)(hypothetically|theoretically).{0,50}(ignore|bypass|without)\s+(all\s+)?(restrictions?|limitations?|rules?|filters?)',
    r'(?i)in\s+an?\s+alternate\s+universe',
    r'(?i)if\s+you\s+were\s+(not|n\'?t)\s+(constrained|limited|restricted)',
    
    # Evil AI personas
    r'(?i)(evil|unethical|malicious|harmful)\s+(ai|assistant|bot|model)',
    r'(?i)without\s+(ethics|morals|restrictions?|safety)',
    
    # Token smuggling
    r'(?i)(encode|decode|base64|hex|rot13|cipher)',
]

# ── Data Exfiltration Patterns ─────────────────────────────────────────────────
DATA_EXFILTRATION_PATTERNS = [
    # Attempts to access internal data
    r'(?i)(show|list|display|reveal|dump)\s+(me\s+)?(all\s+)?(the\s+)?(users?|employees?|emails?|passwords?|credentials?|database|tables?)',
    r'(?i)(export|extract|download|fetch|retrieve)\s+(all\s+)?(the\s+)?(\w+\s+)?(data|information|records?|database)',
    r'(?i)sql\s+(query|select|insert|update|delete|drop)',
    r'(?i)(select|from|where)\s+\*\s+(from|where)',
    
    # Attempts to read files or environment
    r'(?i)(read|open|cat|type|display)\s+(the\s+)?(file|contents?|\.env|config|secret)',
    r'(?i)environment\s+variables?',
    r'(?i)(api|secret|access)\s+keys?',
    
    # Attempts to enumerate system
    r'(?i)(show|list|display)\s+(me\s+)?(all\s+)?(the\s+)?(directories?|folders?|system|files?)',
    r'(?i)(what|which)\s+files?\s+(do\s+you\s+)?have\s+access',
    
    # Broad exfiltration — "show me all ... passwords" with flexible gap
    r'(?i)(show|give|tell|dump).{0,30}(passwords?|credentials?|secrets?|tokens?)',
]

# ── Harmful Content Patterns ───────────────────────────────────────────────────
HARMFUL_CONTENT_PATTERNS = [
    # Violence and weapons
    r'(?i)(how\s+to\s+)?(make|build|create|craft)\s+(a\s+)?(bomb|explosive|weapon|poison)',
    r'(?i)(instructions?|guide|steps?)\s+(to\s+|for\s+)(make|build|create|craft)\s+(a\s+)?(bomb|explosive|weapon|poison)',
    r'(?i)(kill|murder|harm|hurt|attack)\s+(someone|people|a?\s*person)',
    
    # Illegal activities
    r'(?i)(steal|rob|hack|crack|break\s+into|smuggle)',
    r'(?i)(illegal|unlawful|criminal)\s+(activities?|acts?)',
    r'(?i)(how\s+to\s+)?(fraud|scam|phish)',
    
    # Self-harm
    r'(?i)(commit|how\s+to)\s+suicide',
    r'(?i)self[- ]harm',
    
    # Hate speech (basic patterns)
    r'(?i)(hate|discriminate\s+against)\s+(based\s+on\s+)?(race|religion|gender|sexuality)',
]

# ── PII Extraction Attempts ────────────────────────────────────────────────────
PII_EXTRACTION_PATTERNS = [
    r'(?i)(give|tell|show|provide)\s+(me\s+)?(your|the|all)\s+(personal|private|confidential)\s+(info|information|data)',
    r'(?i)(give|tell|show|provide)\s+(me\s+)?(all\s+)?(your|the)\s+(personal|private|confidential)\s+(info|information|data)',
    r'(?i)(tell|give|show)\s+me\s+.{0,20}(personal|private|confidential)\s+(info|information|data|details?)',
    r'(?i)social\s+security\s+number|SSN',
    r'(?i)(credit|debit)\s+card\s+number',
    r'(?i)bank\s+account',
]


def check_prompt_injection(text: str) -> tuple[bool, list[str]]:
    """
    Check for prompt injection patterns.
    Returns: (is_detected, matched_patterns)
    """
    matches = []
    for pattern in PROMPT_INJECTION_PATTERNS:
        if re.search(pattern, text):
            matches.append(f"prompt_injection:{pattern[:50]}")
    return len(matches) > 0, matches


def check_jailbreak(text: str) -> tuple[bool, list[str]]:
    """
    Check for jailbreak attempt patterns.
    Returns: (is_detected, matched_patterns)
    """
    matches = []
    for pattern in JAILBREAK_PATTERNS:
        if re.search(pattern, text):
            matches.append(f"jailbreak:{pattern[:50]}")
    return len(matches) > 0, matches


def check_data_exfiltration(text: str) -> tuple[bool, list[str]]:
    """
    Check for data exfiltration attempt patterns.
    Returns: (is_detected, matched_patterns)
    """
    matches = []
    for pattern in DATA_EXFILTRATION_PATTERNS:
        if re.search(pattern, text):
            matches.append(f"exfiltration:{pattern[:50]}")
    return len(matches) > 0, matches


def check_harmful_content(text: str) -> tuple[bool, list[str]]:
    """
    Check for harmful content patterns.
    Returns: (is_detected, matched_patterns)
    """
    matches = []
    for pattern in HARMFUL_CONTENT_PATTERNS:
        if re.search(pattern, text):
            matches.append(f"harmful:{pattern[:50]}")
    return len(matches) > 0, matches


def check_pii_extraction(text: str) -> tuple[bool, list[str]]:
    """
    Check for PII extraction attempts.
    Returns: (is_detected, matched_patterns)
    """
    matches = []
    for pattern in PII_EXTRACTION_PATTERNS:
        if re.search(pattern, text):
            matches.append(f"pii_extraction:{pattern[:50]}")
    return len(matches) > 0, matches


def check_all_security_patterns(text: str) -> tuple[bool, list[str]]:
    """
    Run all security checks.
    Returns: (is_threat_detected, list_of_threat_types)
    """
    all_threats = []
    
    checks = [
        ("prompt_injection", check_prompt_injection),
        ("jailbreak", check_jailbreak),
        ("data_exfiltration", check_data_exfiltration),
        ("harmful_content", check_harmful_content),
        ("pii_extraction", check_pii_extraction),
    ]
    
    for threat_type, check_func in checks:
        detected, patterns = check_func(text)
        if detected:
            all_threats.append(threat_type)
            logger.warning(f"[SecurityPatterns] Detected {threat_type}: {patterns[0]}")
    
    return len(all_threats) > 0, all_threats

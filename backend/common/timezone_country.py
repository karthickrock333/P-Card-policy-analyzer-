git ls-files | findstr hd-onedata"""
Timezone → Country mapping
──────────────────────────
Converts IANA timezone strings (from Microsoft Teams) to ISO 3166-1
alpha-2 country codes.  Used as a FALLBACK when BigQuery has no record
for the user.

The mapping covers the most common HD / HDS / GL operating countries.
"""

# Timezone → country-code mapping for HD group operating countries
# Microsoft Teams uses Windows timezone IDs; we map both IANA and Windows names.
_TZ_TO_COUNTRY: dict[str, str] = {
    # ── India ──────────────────────────────────────────────────────────────
    "Asia/Kolkata":                "IN",
    "Asia/Calcutta":               "IN",
    "India Standard Time":         "IN",

    # ── United Kingdom ────────────────────────────────────────────────────
    "Europe/London":               "GB",
    "GMT Standard Time":           "GB",

    # ── United States ─────────────────────────────────────────────────────
    "America/New_York":            "US",
    "America/Chicago":             "US",
    "America/Denver":              "US",
    "America/Los_Angeles":         "US",
    "America/Phoenix":             "US",
    "America/Anchorage":           "US",
    "America/Honolulu":            "US",
    "Eastern Standard Time":       "US",
    "Central Standard Time":       "US",
    "Mountain Standard Time":      "US",
    "Pacific Standard Time":       "US",
    "US Eastern Standard Time":    "US",

    # ── Japan ─────────────────────────────────────────────────────────────
    "Asia/Tokyo":                  "JP",
    "Tokyo Standard Time":         "JP",

    # ── Australia ─────────────────────────────────────────────────────────
    "Australia/Sydney":            "AU",
    "Australia/Melbourne":         "AU",
    "Australia/Brisbane":          "AU",
    "Australia/Perth":             "AU",
    "AUS Eastern Standard Time":   "AU",
    "Cen. Australia Standard Time":"AU",
    "W. Australia Standard Time":  "AU",

    # ── Germany ───────────────────────────────────────────────────────────
    "Europe/Berlin":               "DE",
    "W. Europe Standard Time":     "DE",

    # ── France ────────────────────────────────────────────────────────────
    "Europe/Paris":                "FR",
    "Romance Standard Time":       "FR",

    # ── Singapore ─────────────────────────────────────────────────────────
    "Asia/Singapore":              "SG",
    "Singapore Standard Time":     "SG",

    # ── Canada ────────────────────────────────────────────────────────────
    "America/Toronto":             "CA",
    "America/Vancouver":           "CA",
    "America/Edmonton":            "CA",
    "America/Winnipeg":            "CA",
    "Canada Central Standard Time":"CA",

    # ── Mexico ────────────────────────────────────────────────────────────
    "America/Mexico_City":         "MX",
    "Central Standard Time (Mexico)": "MX",

    # ── Brazil ────────────────────────────────────────────────────────────
    "America/Sao_Paulo":           "BR",
    "E. South America Standard Time": "BR",

    # ── China ─────────────────────────────────────────────────────────────
    "Asia/Shanghai":               "CN",
    "Asia/Hong_Kong":              "HK",
    "China Standard Time":         "CN",

    # ── South Korea ───────────────────────────────────────────────────────
    "Asia/Seoul":                  "KR",
    "Korea Standard Time":         "KR",

    # ── Vietnam ───────────────────────────────────────────────────────────
    "Asia/Ho_Chi_Minh":            "VN",
    "Asia/Saigon":                 "VN",

    # ── Philippines ───────────────────────────────────────────────────────
    "Asia/Manila":                 "PH",

    # ── Thailand ──────────────────────────────────────────────────────────
    "Asia/Bangkok":                "TH",
    "SE Asia Standard Time":       "TH",

    # ── Malaysia ──────────────────────────────────────────────────────────
    "Asia/Kuala_Lumpur":           "MY",

    # ── Indonesia ─────────────────────────────────────────────────────────
    "Asia/Jakarta":                "ID",

    # ── UAE ───────────────────────────────────────────────────────────────
    "Asia/Dubai":                  "AE",
    "Arabian Standard Time":       "AE",

    # ── Netherlands ───────────────────────────────────────────────────────
    "Europe/Amsterdam":            "NL",

    # ── Italy ─────────────────────────────────────────────────────────────
    "Europe/Rome":                 "IT",

    # ── Spain ─────────────────────────────────────────────────────────────
    "Europe/Madrid":               "ES",

    # ── Poland ────────────────────────────────────────────────────────────
    "Europe/Warsaw":               "PL",
    "Central European Standard Time": "PL",

    # ── Sweden ────────────────────────────────────────────────────────────
    "Europe/Stockholm":            "SE",

    # ── Romania ───────────────────────────────────────────────────────────
    "Europe/Bucharest":            "RO",

    # ── Czech Republic ────────────────────────────────────────────────────
    "Europe/Prague":               "CZ",

    # ── Israel ────────────────────────────────────────────────────────────
    "Asia/Jerusalem":              "IL",
    "Israel Standard Time":        "IL",

    # ── South Africa ──────────────────────────────────────────────────────
    "Africa/Johannesburg":         "ZA",
    "South Africa Standard Time":  "ZA",

    # ── Argentina ─────────────────────────────────────────────────────────
    "America/Argentina/Buenos_Aires": "AR",
    "Argentina Standard Time":     "AR",

    # ── Colombia ──────────────────────────────────────────────────────────
    "America/Bogota":              "CO",
    "SA Pacific Standard Time":    "CO",

    # ── New Zealand ───────────────────────────────────────────────────────
    "Pacific/Auckland":            "NZ",
    "New Zealand Standard Time":   "NZ",
}


def timezone_to_country(timezone: str) -> str | None:
    """Convert a timezone string (IANA or Windows) to an ISO country code.

    Returns None if the timezone is not in our mapping.
    """
    if not timezone:
        return None
    # Try exact match first, then case-insensitive
    country = _TZ_TO_COUNTRY.get(timezone)
    if country:
        return country
    tz_lower = timezone.lower().strip()
    for tz_key, cc in _TZ_TO_COUNTRY.items():
        if tz_key.lower() == tz_lower:
            return cc
    return None

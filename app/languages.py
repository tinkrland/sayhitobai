"""Language routing.

Two languages are in play on every job and they are deliberately independent:

* the household language - what the family speaks to us in, and what we speak
  back in (Sarvam handles this side);
* the call language - what CALL-E speaks to the worker or agency on the phone.

CALL-E currently speaks Hindi, Tamil, Bengali, Urdu and Indian English for
India. Everything else Sarvam understands has to borrow the nearest supported
call language, and we record that so nobody is surprised by a Hindi call to a
Malayalam-speaking worker.
"""

from __future__ import annotations

from dataclasses import dataclass

# Languages Sarvam accepts on speech and text endpoints (BCP-47).
SARVAM_LANGUAGES: dict[str, str] = {
    "hi-IN": "Hindi",
    "bn-IN": "Bengali",
    "ta-IN": "Tamil",
    "te-IN": "Telugu",
    "gu-IN": "Gujarati",
    "kn-IN": "Kannada",
    "ml-IN": "Malayalam",
    "mr-IN": "Marathi",
    "pa-IN": "Punjabi",
    "od-IN": "Odia",
    "en-IN": "Indian English",
}

DEFAULT_HOUSEHOLD_LANGUAGE = "hi-IN"

# household language -> (CALL-E locale, spoken language name, exact match?, note)
_CALL_LOCALES: dict[str, tuple[str, str, bool, str]] = {
    "hi-IN": ("hi-IN", "Hindi", True, ""),
    "ta-IN": ("ta-IN", "Tamil", True, ""),
    "en-IN": ("en-IN", "Indian English", True, ""),
    "bn-IN": ("bn-BD", "Bengali", False, "CALL-E lists Bengali with a Bangladesh accent"),
    "ur-IN": ("ur-PK", "Urdu", False, "CALL-E lists Urdu with a Pakistan accent"),
    "mr-IN": ("hi-IN", "Hindi", False, "no Marathi voice on CALL-E yet; Hindi is the nearest supported"),
    "te-IN": ("hi-IN", "Hindi", False, "no Telugu voice on CALL-E yet; Hindi is the nearest supported"),
    "kn-IN": ("hi-IN", "Hindi", False, "no Kannada voice on CALL-E yet; Hindi is the nearest supported"),
    "ml-IN": ("en-IN", "Indian English", False, "no Malayalam voice on CALL-E yet; Indian English is the nearest supported"),
    "gu-IN": ("hi-IN", "Hindi", False, "no Gujarati voice on CALL-E yet; Hindi is the nearest supported"),
    "pa-IN": ("hi-IN", "Hindi", False, "no Punjabi voice on CALL-E yet; Hindi is the nearest supported"),
    "od-IN": ("hi-IN", "Hindi", False, "no Odia voice on CALL-E yet; Hindi is the nearest supported"),
}


@dataclass(frozen=True)
class CallLanguage:
    locale: str
    spoken_name: str
    exact: bool
    note: str


def normalize_household_language(raw: str | None) -> str:
    """Accept 'hi', 'hi-IN', 'Hindi' and fall back to Hindi."""
    if not raw:
        return DEFAULT_HOUSEHOLD_LANGUAGE
    value = raw.strip()
    if value in SARVAM_LANGUAGES:
        return value
    lowered = value.lower()
    for code, name in SARVAM_LANGUAGES.items():
        if lowered in {code.lower(), code.split("-")[0], name.lower()}:
            return code
    return DEFAULT_HOUSEHOLD_LANGUAGE


def call_language(household_language: str) -> CallLanguage:
    locale, name, exact, note = _CALL_LOCALES.get(
        household_language,
        ("hi-IN", "Hindi", False, "unknown household language; defaulting the call to Hindi"),
    )
    return CallLanguage(locale=locale, spoken_name=name, exact=exact, note=note)


def language_name(code: str) -> str:
    return SARVAM_LANGUAGES.get(code, code)

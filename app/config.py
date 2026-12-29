"""Runtime configuration for the sayhitobai backend.

Everything comes from the environment so the same code runs in the sandbox and
in production. No secret is ever written into source: SARVAM_API_KEY and
CALLE_API_KEY are read from the environment only.
"""

from __future__ import annotations

import os
from dataclasses import dataclass


def _bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _int(name: str, default: int) -> int:
    raw = os.getenv(name)
    return int(raw) if raw and raw.strip() else default


def _ints(name: str, default: tuple[int, ...]) -> tuple[int, ...]:
    raw = os.getenv(name)
    if not raw or not raw.strip():
        return default
    return tuple(int(p.strip()) for p in raw.split(",") if p.strip())


@dataclass(frozen=True)
class Settings:
    env: str
    db_path: str

    # --- Sarvam: the household side (listen, understand, speak) -------------
    sarvam_api_key: str
    sarvam_base_url: str
    sarvam_stt_model: str
    sarvam_tts_model: str
    sarvam_tts_speaker: str
    sarvam_chat_model: str
    sarvam_translate_model: str

    # --- the call rail: whatever actually places the calls -----------------
    rail_url: str
    rail_token: str
    rail_name: str
    webhook_base_url: str

    # --- Photon: the WhatsApp side -----------------------------------------
    photon_bridge_url: str
    photon_token: str

    # --- coordination policy ------------------------------------------------
    max_concurrent_calls: int
    max_providers_per_round: int
    max_followup_rounds: int
    followup_backoff_minutes: tuple[int, ...]
    followups_enabled: bool
    dispatch_on_intake: bool


def load_settings() -> Settings:
    return Settings(
        env=os.getenv("SAYHITOBAI_ENV", "dev"),
        db_path=os.getenv("SAYHITOBAI_DB", "sayhitobai.db"),
        sarvam_api_key=os.getenv("SARVAM_API_KEY", ""),
        sarvam_base_url=os.getenv("SARVAM_BASE_URL", "https://api.sarvam.ai"),
        sarvam_stt_model=os.getenv("SARVAM_STT_MODEL", "saaras:v4"),
        sarvam_tts_model=os.getenv("SARVAM_TTS_MODEL", "bulbul:v4-flash"),
        sarvam_tts_speaker=os.getenv("SARVAM_TTS_SPEAKER", "shubh_hi_ecomm"),
        sarvam_chat_model=os.getenv("SARVAM_CHAT_MODEL", "sarvam-105b"),
        sarvam_translate_model=os.getenv("SARVAM_TRANSLATE_MODEL", "mayura:v1"),
        rail_url=os.getenv("SAYHITOBAI_RAIL_URL", ""),
        rail_token=os.getenv("SAYHITOBAI_RAIL_TOKEN", ""),
        rail_name=os.getenv("SAYHITOBAI_RAIL", "auto"),
        webhook_base_url=os.getenv("SAYHITOBAI_PUBLIC_URL", ""),
        photon_bridge_url=os.getenv("SAYHITOBAI_PHOTON_BRIDGE", "http://127.0.0.1:8788"),
        photon_token=os.getenv("SAYHITOBAI_PHOTON_TOKEN", ""),
        max_concurrent_calls=_int("SAYHITOBAI_MAX_CONCURRENT_CALLS", 3),
        max_providers_per_round=_int("SAYHITOBAI_MAX_PROVIDERS_PER_ROUND", 5),
        max_followup_rounds=_int("SAYHITOBAI_MAX_FOLLOWUP_ROUNDS", 3),
        followup_backoff_minutes=_ints("SAYHITOBAI_FOLLOWUP_BACKOFF_MIN", (15, 45, 120)),
        followups_enabled=_bool("SAYHITOBAI_FOLLOWUPS_ENABLED", False),
        dispatch_on_intake=_bool("SAYHITOBAI_DISPATCH_ON_INTAKE", True),
    )

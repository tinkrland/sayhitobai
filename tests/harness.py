"""Shared offline harness: a scripted phone line and a rule-based model."""

from __future__ import annotations

import os
import sys
import tempfile
from datetime import datetime
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import repository as repo  # noqa: E402
from app.calling.rail import SimulatedRail  # noqa: E402
from app.db import connect, init_db  # noqa: E402

IST = ZoneInfo("Asia/Kolkata")

BARTAN = "+919810000011"
COOK = "+919810000012"
AYA = "+919810000013"
SUB = "+919810000014"
AGENCY = "+919810000019"
PARENT = "+919811111111"
CHILD = "+919822222222"


def ist(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 12, day, hour, minute, tzinfo=IST)


class RuleSarvam:
    """Reads the other side's words and answers like the model would."""

    async def complete_json(self, system: str, user: str) -> dict:
        kind = "verify"
        for candidate in ("verify", "pulse", "arrival", "scope", "anchor"):
            if f"CALL KIND: {candidate}" in user:
                kind = candidate
        said = user.split("THEY JUST SAID:", 1)[-1].lower()

        if kind == "anchor":
            if "nahi di" in said or "nahi kiya" in said:
                return {"say": "theek hai", "closing": True,
                        "captured": {"done": False, "note": "abhi deti hoon"}}
            return {"say": "haan", "closing": True, "captured": {"done": True}}
        if kind == "scope":
            return {"say": "theek hai", "closing": True,
                    "captured": {"understood": True, "will_do": True}}
        if kind == "verify":
            return {"say": "theek hai", "closing": True, "captured": {
                "will_come": True, "knows_address": True, "knows_time": True}}
        if kind == "arrival":
            if "pahunch" in said or "aa gayi" in said:
                return {"say": "badhiya", "closing": True, "captured": {"arrived": True}}
            return {"say": "theek hai", "closing": True,
                    "captured": {"arrived": False, "eta": "10:30"}}
        if "nahi aa" in said or "chutti" in said:
            return {"say": "theek hai", "closing": True,
                    "captured": {"coming_today": False, "reason": "chutti"}}
        if "10 baje" in said:
            return {"say": "theek hai", "closing": True,
                    "captured": {"coming_today": True, "eta": "10:00"}}
        return {"say": "theek hai", "closing": True,
                "captured": {"coming_today": True, "eta": "08:00"}}

    async def translate(self, text, source, target):
        return text


class FakeSender:
    def __init__(self):
        self.sent: list[tuple[str, str]] = []
        self.cards: list[tuple[str, str, str, str]] = []
        self.voices: list[tuple[str, int]] = []

    async def send(self, to_phone: str, body: str) -> None:
        self.sent.append((to_phone, body))

    async def send_contact(self, to_phone: str, name: str, phone: str, org: str = "") -> None:
        self.cards.append((to_phone, name, phone, org))

    async def send_voice(self, to_phone: str, audio_base64: str, mime: str = "audio/wav") -> None:
        self.voices.append((to_phone, len(audio_base64)))

    def to(self, phone: str) -> list[str]:
        return [body for number, body in self.sent if number == phone]


def rail_from(scripts: dict, default_hangup: bool = True):
    """rail_for(phone, kind) from a table of scripts; silence by default."""

    def rail_for(phone: str, kind: str):
        script = scripts.get((phone, kind)) or scripts.get(phone)
        if script is None:
            return SimulatedRail(hang_up=True) if default_hangup else SimulatedRail([])
        if script == "HANGUP":
            return SimulatedRail(hang_up=True)
        return SimulatedRail(list(script))

    return rail_for


def fresh_db():
    conn = connect(os.path.join(tempfile.mkdtemp(), "sayhitobai.db"))
    init_db(conn)
    return conn


def seed_household(conn, *, agency_fallback: str = "ask") -> str:
    household = repo.upsert_household(conn, {
        "name": "Sharma House",
        "address": "Godavari Apartments B-402, Sector 12, Noida",
        "short_address": "Godavari B-402",
        "area": "Sector 12",
        "city": "Noida",
        "timezone": "Asia/Kolkata",
        "language": "hi-IN",
        "agency_fallback": agency_fallback,
    })
    repo.upsert_contact(conn, {
        "household_id": household.id, "role": "parent", "name": "Kamla Sharma",
        "phone": PARENT, "language": "hi-IN", "timezone": "Asia/Kolkata",
        "wake_start": "07:30", "wake_end": "08:00",
    })
    repo.upsert_contact(conn, {
        "household_id": household.id, "role": "child", "name": "Rohit Sharma",
        "phone": CHILD, "language": "en-IN", "timezone": "America/New_York",
    })
    repo.upsert_household_worker(conn, {
        "household_id": household.id, "name": "Meena", "phone": SUB,
        "kind": "substitute", "priority": 20,
    })
    repo.upsert_provider(conn, {
        "name": "Sharma Placement", "phone": AGENCY, "kind": "agency",
        "services": [], "area": "Sector 12", "city": "Noida", "priority": 10,
    })
    return household.id


def seed_docket_world(conn, household_id: str) -> dict:
    """A real rhythm: bartan every morning, cooking twice a day, an aya on
    Mon/Wed/Fri, a heavy pocha on Wednesday, and no Sunday."""
    dockets = {}
    dockets["bartan"] = repo.upsert_docket(conn, {
        "household_id": household_id, "service": "bartan",
        "worker_name": "Kamla Bai", "worker_phone": BARTAN, "worker_role": "bartan_bai",
        "days": [0, 1, 2, 3, 4, 5], "start_clock": "07:00", "duration_hours": 1.5,
        "scope": "bartan aur jharu-pocha",
        "scope_includes": ["bartan", "jharu", "pocha"],
        "scope_excludes": ["kapde dhona"],
        "heavy_days": {"2": {"duration_hours": 2.5, "extra_scope": "gehra pocha"}},
    })
    dockets["cooking"] = repo.upsert_docket(conn, {
        "household_id": household_id, "service": "cooking",
        "worker_name": "Sunita Devi", "worker_phone": COOK, "worker_role": "cook",
        "days": [0, 1, 2, 3, 4, 5, 6], "start_clock": "11:00", "duration_hours": 2.0,
        "scope": "khana banana",
        "scope_includes": ["pure veg", "roti", "rice"],
        "scope_excludes": ["shopping", "non-veg"],
    })
    dockets["aya"] = repo.upsert_docket(conn, {
        "household_id": household_id, "service": "aya",
        "worker_name": "Lata Didi", "worker_phone": AYA, "worker_role": "aya",
        "days": [0, 2, 4], "start_clock": "09:00", "duration_hours": 3.0,
        "scope": "dadi ka khayal",
        "scope_includes": ["dadi ka khayal", "dawa"],
        "scope_excludes": ["khana banana"],
    })
    repo.upsert_coverage_rule(conn, {
        "household_id": household_id, "when_service": "bartan", "then_service": "cooking",
        "scope_add": ["cooking vessels dhona"],
        "scope_remove": ["post-meal plates"],
        "note": "Aaj vessels dhoke rakhna jo khana banane mein lagein, plates nahi",
    })
    return dockets

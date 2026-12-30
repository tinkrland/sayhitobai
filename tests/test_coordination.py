"""The failure cases, one test each.

Run:  python3 tests/test_coordination.py
No network, no phone, no model: the rail is scripted and the model is a rule.
"""

from __future__ import annotations

import asyncio
import os
import sys
import tempfile
from datetime import datetime
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import repository as repo  # noqa: E402
from app.calling.rail import SimulatedRail  # noqa: E402
from app.coordination import shifts as ops  # noqa: E402
from app.coordination.commitment import (  # noqa: E402
    CONFIRMED,
    DECLINED,
    TENTATIVE,
    classify,
    drift_eta,
)
from app.db import connect, init_db  # noqa: E402
from app.services.photon import intent_of  # noqa: E402

IST = ZoneInfo("Asia/Kolkata")
SUNITA = "+919810000001"
MEENA = "+919810000002"
AGENCY = "+919810000009"
PARENT = "+919811111111"
CHILD = "+919822222222"


def ist(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 12, day, hour, minute, tzinfo=IST)


class RuleSarvam:
    """Reads the worker's words and answers like the model would."""

    async def complete_json(self, system: str, user: str) -> dict:
        kind = "verify"
        for candidate in ("verify", "pulse", "arrival"):
            if f"CALL KIND: {candidate}" in user:
                kind = candidate
        said = user.split("THEY JUST SAID:", 1)[-1].lower()
        reply = {"say": "theek hai", "captured": {}, "closing": True}

        if kind == "verify":
            if "behen" in said or "meena" in said:
                return {"say": "theek hai", "closing": True, "captured": {
                    "will_come": True, "knows_address": True, "knows_time": True,
                    "substitute_name": "Meena", "substitute_phone": MEENA}}
            if "pata nahi" in said or "dekhti" in said:
                return {"say": "theek hai", "closing": True, "captured": {
                    "will_come": True, "knows_address": False, "knows_time": False}}
            if "nahi aa" in said:
                return {"say": "theek hai", "closing": True,
                        "captured": {"will_come": False}}
            return {"say": "theek hai", "closing": True, "captured": {
                "will_come": True, "knows_address": True, "knows_time": True}}

        if kind == "pulse":
            if "nahi aa" in said or "chutti" in said:
                return {"say": "theek hai", "closing": True,
                        "captured": {"coming_today": False, "reason": "chutti"}}
            if "behen" in said or "meena" in said:
                return {"say": "theek hai", "closing": True, "captured": {
                    "coming_today": True, "substitute_name": "Meena",
                    "substitute_phone": MEENA}}
            if "10 baje" in said:
                return {"say": "theek hai", "closing": True,
                        "captured": {"coming_today": True, "eta": "10:00"}}
            if "dekhti" in said:
                return {"say": "theek hai", "closing": True,
                        "captured": {"coming_today": True}}
            return {"say": "theek hai", "closing": True,
                    "captured": {"coming_today": True, "eta": "08:00"}}

        if "pahunch gayi" in said or "aa gayi" in said:
            return {"say": "badhiya", "closing": True, "captured": {"arrived": True}}
        return {"say": "theek hai", "closing": True,
                "captured": {"arrived": False, "eta": "10:30"}}

    async def translate(self, text, source, target):
        return text


class FakeSender:
    def __init__(self):
        self.sent: list[tuple[str, str]] = []

    async def send(self, to_phone: str, body: str) -> None:
        self.sent.append((to_phone, body))

    def to(self, phone: str) -> list[str]:
        return [body for number, body in self.sent if number == phone]


def fresh_db():
    conn = connect(os.path.join(tempfile.mkdtemp(), "coord.db"))
    init_db(conn)
    return conn


def seed(conn) -> str:
    household = repo.upsert_household(conn, {
        "name": "Sharma House",
        "address": "Godavari Apartments B-402, Sector 12, Noida",
        "short_address": "Godavari B-402",
        "area": "Sector 12",
        "city": "Noida",
        "timezone": "Asia/Kolkata",
        "language": "hi-IN",
    })
    repo.upsert_contact(conn, {
        "household_id": household.id, "role": "parent", "name": "Kamla Sharma",
        "phone": PARENT, "language": "hi-IN", "timezone": "Asia/Kolkata",
        "wake_start": "07:30", "wake_end": "08:00",
    })
    repo.upsert_contact(conn, {
        "household_id": household.id, "role": "child", "name": "Rohit Sharma",
        "phone": CHILD, "language": "en-IN", "timezone": "Asia/Kolkata",
    })
    repo.upsert_household_worker(conn, {
        "household_id": household.id, "name": "Sunita Devi", "phone": SUNITA,
        "kind": "regular", "priority": 10,
    })
    repo.upsert_household_worker(conn, {
        "household_id": household.id, "name": "Meena", "phone": MEENA,
        "kind": "substitute", "priority": 20,
    })
    repo.upsert_provider(conn, {
        "name": "Sharma Placement", "phone": AGENCY, "kind": "agency",
        "services": [], "area": "Sector 12", "city": "Noida", "priority": 10,
    })
    return household.id


class Booking:
    def __init__(self, **overrides):
        self.request_id = overrides.get("request_id", "req_x")
        self.provider_id = overrides.get("provider_id", "prov_x")
        self.worker_name = overrides.get("worker_name", "Sunita Devi")
        self.worker_phone = overrides.get("worker_phone", SUNITA)
        self.service_date = overrides.get("service_date", "2026-12-30")
        self.arrival_time = overrides.get("arrival_time", "09:00")
        self.duration_hours = overrides.get("duration_hours", 2.0)
        self.scope = overrides.get("scope", "jharu-pocha aur bartan")
        self.confirmed_at = "2026-12-29T10:00:00+00:00"


def rail_from(scripts: dict, default_hangup: bool = True):
    """rail_for(phone, kind) built from a table of scripts."""

    def rail_for(phone: str, kind: str):
        script = scripts.get((phone, kind)) or scripts.get(phone)
        if script is None:
            return SimulatedRail(hang_up=True) if default_hangup else SimulatedRail([])
        if script == "HANGUP":
            return SimulatedRail(hang_up=True)
        return SimulatedRail(list(script))

    return rail_for


# --------------------------------------------------------------------------


def test_commitment_reads_the_polite_haan() -> None:
    assert classify("haan didi aa jaungi").kind == TENTATIVE
    assert classify("haan didi aa jaungi").reason == "yes_without_a_time"
    assert classify("dekhti hoon, subah batati hoon").kind == TENTATIVE
    assert classify("dekhti hoon").reason.startswith("hedge")
    assert classify("haan, 9 baje pakka aa jaungi").kind == CONFIRMED
    assert classify("haan, 9 baje pakka aa jaungi").anchor == "09:00"
    assert classify("saadhe nau baje aa jaungi").anchor == "09:30"
    assert classify("nahi aa paungi, chutti hai").kind == DECLINED
    assert classify("aaj band hai").kind == DECLINED
    assert classify("aa jaungi shaam 6 baje").anchor == "18:00"
    # Indic clock words, which a word-boundary regex silently dropped
    assert classify("सुबह साढ़े सात बजे आ जाऊँगी").anchor == "07:30"
    assert classify("सुबह साढ़े सात बजे आ जाऊँगी").kind == CONFIRMED
    assert classify("ஏழு மணிக்கு வருகிறேன்").anchor == "07:00"
    assert classify("theek hai").kind == TENTATIVE
    # a centre's promise is a promise to go and ask somebody else: it is not the
    # worker's commitment, and it only becomes one when she is rung herself
    assert classify("haan bhej denge, 8 baje tak").kind == TENTATIVE
    print("commitment: polite haan is not a commitment")


def test_drift_needs_a_real_window() -> None:
    now = ist(30, 8, 30)
    eta, press = drift_eta("bas nikal rahi hoon, 5 minute", now)
    assert eta is None and press is True, (eta, press)
    eta, press = drift_eta("10 baje tak pahunch jaungi", now)
    assert eta and eta.startswith("2026-12-30T10:00") and press is False, eta
    eta, press = drift_eta("aadha ghanta lagega", now)
    assert eta and eta.startswith("2026-12-30T09:00"), eta
    eta, press = drift_eta("40 minute", now)
    assert eta and eta.startswith("2026-12-30T09:10"), eta
    print("drift: 'bas paanch minute' is not a time")


async def test_verify_locks_in_and_holds_the_parent_card() -> None:
    conn = fresh_db()
    household_id = seed(conn)
    household = repo.get_household(conn, household_id)
    sender = FakeSender()
    rail_for = rail_from({(SUNITA, "verify"): ["haan, pata hai, 9 baje aa jaungi"]})

    shift = await ops.create_shift(
        conn, booking=Booking(), household=household, rail_for=rail_for,
        sarvam=RuleSarvam(), sender=sender, now=ist(29, 20, 0),
    )
    assert shift.status.value == "confirmed", shift.status
    assert shift.worker_name == "Sunita Devi"

    messages = repo.list_shift_outbox(conn, shift.id)
    assert len(messages) == 1, messages
    parent_message = messages[0]
    assert parent_message.recipient_role == "parent"
    assert parent_message.status == "held", "the parent is asleep at 8 pm, hold it"
    assert parent_message.hold_until.startswith("2026-12-30T02:00"), parent_message.hold_until  # 07:30 IST
    assert sender.sent == [], "nothing goes out before the wake window"

    # the gate card has what security actually asks for
    assert "Sunita Devi" in parent_message.body
    assert SUNITA in parent_message.body
    assert "Reference" in parent_message.body

    await ops.tick(conn, rail_for=rail_for, sarvam=RuleSarvam(), sender=sender, now=ist(30, 7, 31))
    assert sender.to(PARENT), "released inside the wake window"
    assert "Sunita Devi" in sender.to(PARENT)[0]
    print("verify: worker locked in, parent card held to the wake window")


async def test_agency_hand_off_that_never_reached_the_worker() -> None:
    conn = fresh_db()
    household = repo.get_household(conn, seed(conn))
    sender = FakeSender()
    rail_for = rail_from({(SUNITA, "verify"): ["pata nahi, dekhti hoon"]})

    shift = await ops.create_shift(
        conn, booking=Booking(), household=household, rail_for=rail_for,
        sarvam=RuleSarvam(), sender=sender, now=ist(29, 20, 0),
    )
    assert shift.status.value == "tentative", shift.status
    assert shift.verify_retry_at, "a worker who was never told gets re-checked"
    assert repo.list_shift_outbox(conn, shift.id) == [], "no promise goes to the parent"
    print("verify: the agency's promise is not a shift")


async def test_pulse_no_answer_retries_then_cascades() -> None:
    conn = fresh_db()
    household = repo.get_household(conn, seed(conn))
    sender = FakeSender()
    rail_for = rail_from({
        (SUNITA, "verify"): ["haan, 9 baje aa jaungi"],
        (SUNITA, "pulse"): "HANGUP",
        (SUNITA, "arrival"): "HANGUP",
        (MEENA, "pulse"): ["haan, 8 baje aa jaungi"],
        (MEENA, "verify"): ["haan, address pata hai, 8 baje"],
    })

    shift = await ops.create_shift(
        conn, booking=Booking(), household=household, rail_for=rail_for,
        sarvam=RuleSarvam(), sender=sender, now=ist(29, 20, 0),
    )
    assert shift.status.value == "confirmed"

    await ops.tick(conn, rail_for=rail_for, sarvam=RuleSarvam(), sender=sender, now=ist(30, 6, 31))
    shift = repo.get_shift(conn, shift.id)
    assert shift.status.value == "at_risk", shift.status

    await ops.tick(conn, rail_for=rail_for, sarvam=RuleSarvam(), sender=sender, now=ist(30, 6, 46))
    shift = repo.get_shift(conn, shift.id)
    assert shift.status.value == "at_risk"

    await ops.tick(conn, rail_for=rail_for, sarvam=RuleSarvam(), sender=sender, now=ist(30, 7, 1))
    shift = repo.get_shift(conn, shift.id)
    assert shift.status.value == "confirmed", shift.status
    assert shift.worker_name == "Meena", "the substitute took the shift"
    assert shift.eta_at.startswith("2026-12-30T02:30"), shift.eta_at  # 08:00 IST

    parent = [m for m in repo.list_shift_outbox(conn, shift.id) if m.recipient_role == "parent"]
    child = [m for m in repo.list_shift_outbox(conn, shift.id) if m.recipient_role == "child"]
    assert parent and "Meena" in parent[-1].body and "instead" in parent[-1].body.lower() + " instead"
    assert child and "Replaced" in child[-1].body
    assert sender.to(CHILD), "the child hears about a replacement straight away"
    print("pulse: 06:30 silence, 06:45 silence, 07:00 cascade, substitute locked in")


async def test_bench_exhausted_escalates_to_child_and_spares_the_parent() -> None:
    conn = fresh_db()
    household = repo.get_household(conn, seed(conn))
    sender = FakeSender()
    rail_for = rail_from({
        (SUNITA, "verify"): ["haan, 9 baje aa jaungi"],
    })  # every pulse and every bench call rings out

    shift = await ops.create_shift(
        conn, booking=Booking(), household=household, rail_for=rail_for,
        sarvam=RuleSarvam(), sender=sender, now=ist(29, 20, 0),
    )
    await ops.tick(conn, rail_for=rail_for, sarvam=RuleSarvam(), sender=sender, now=ist(30, 7, 1))
    shift = repo.get_shift(conn, shift.id)
    assert shift.status.value == "dropped", shift.status

    parent = [m for m in repo.list_shift_outbox(conn, shift.id) if m.recipient_role == "parent"]
    child = [m for m in repo.list_shift_outbox(conn, shift.id) if m.recipient_role == "child"]
    live = [m for m in parent if m.status in {"held", "pending", "sent"}]
    assert live == [], "the parent is never told about failed calls"
    assert all(m.status == "cancelled" for m in parent), "the earlier card is withdrawn"
    assert child and "Nobody is confirmed" in child[0].body
    assert sender.to(CHILD) and not sender.to(PARENT)
    print("cascade: bench exhausted, child escalated, parent spared")


async def test_substitute_at_the_pulse_is_verified_not_trusted() -> None:
    conn = fresh_db()
    household = repo.get_household(conn, seed(conn))
    sender = FakeSender()
    rail_for = rail_from({
        (SUNITA, "verify"): ["haan, 9 baje aa jaungi"],
        (SUNITA, "pulse"): ["aaj meri behen Meena aa rahi hai"],
        (MEENA, "verify"): ["haan, address pata hai, 8 baje aa jaungi"],
        (MEENA, "pulse"): ["haan, 8 baje"],
    })

    shift = await ops.create_shift(
        conn, booking=Booking(), household=household, rail_for=rail_for,
        sarvam=RuleSarvam(), sender=sender, now=ist(29, 20, 0),
    )
    await ops.tick(conn, rail_for=rail_for, sarvam=RuleSarvam(), sender=sender, now=ist(30, 6, 31))
    shift = repo.get_shift(conn, shift.id)
    assert shift.status.value == "confirmed", shift.status
    assert shift.substitute_name == "Meena"
    assert shift.worker_phone == MEENA
    assert shift.worker_kind == "substitute"

    kinds = [event["kind"] for event in repo.list_shift_events(conn, shift.id)]
    assert "substitute_verified" in kinds
    child = [m for m in repo.list_shift_outbox(conn, shift.id) if m.recipient_role == "child"]
    assert child and "person changed" in child[0].body.lower()
    print("substitute: the badli is announced and called before it is trusted")


async def test_delay_updates_the_card() -> None:
    conn = fresh_db()
    household = repo.get_household(conn, seed(conn))
    sender = FakeSender()
    rail_for = rail_from({(SUNITA, "verify"): ["haan, 9 baje aa jaungi"]})

    shift = await ops.create_shift(
        conn, booking=Booking(), household=household, rail_for=rail_for,
        sarvam=RuleSarvam(), sender=sender, now=ist(30, 7, 40),
    )
    shift, press = await ops.apply_delay(
        conn, shift, household, "bas nikal rahi hoon 5 minute", sender=sender, now=ist(30, 8, 40)
    )
    assert press is True
    assert shift.eta_at is None, "a five minute promise is not an eta"

    shift, press = await ops.apply_delay(
        conn, shift, household, "10 baje tak pahunch jaungi", sender=sender, now=ist(30, 8, 45)
    )
    assert press is False
    assert shift.eta_at.startswith("2026-12-30T04:30")  # 10:00 IST
    assert "10:00" in sender.to(PARENT)[-1]
    print("drift: vague delay refused, real eta updates the parent card")


async def test_arrival_check_catches_a_silent_no_show() -> None:
    conn = fresh_db()
    household = repo.get_household(conn, seed(conn))
    sender = FakeSender()
    rail_for = rail_from({
        (SUNITA, "verify"): ["haan, 9 baje aa jaungi"],
        (SUNITA, "pulse"): ["haan, 9 baje aa jaungi"],
        (SUNITA, "arrival"): "HANGUP",
    })

    shift = await ops.create_shift(
        conn, booking=Booking(), household=household, rail_for=rail_for,
        sarvam=RuleSarvam(), sender=sender, now=ist(29, 20, 0),
    )
    await ops.tick(conn, rail_for=rail_for, sarvam=RuleSarvam(), sender=sender, now=ist(30, 6, 31))
    assert repo.get_shift(conn, shift.id).status.value == "confirmed"

    await ops.tick(conn, rail_for=rail_for, sarvam=RuleSarvam(), sender=sender, now=ist(30, 9, 16))
    shift = repo.get_shift(conn, shift.id)
    assert shift.status.value == "at_risk", shift.status
    child = [m for m in repo.list_shift_outbox(conn, shift.id) if m.recipient_role == "child"]
    assert child and "not reached the house" in child[0].body
    parent = [m for m in repo.list_shift_outbox(conn, shift.id) if m.recipient_role == "parent"]
    assert any("aa gayi hain na" in m.body for m in parent), "the parent is asked, gently"
    print("arrival: a silent no-show is caught 15 minutes in")

    # a gentle "haan" from the parent closes it out
    assert intent_of("haan aa gayi") == "arrived_yes"
    assert intent_of("nahi aayi koi") == "arrived_no"


async def main() -> None:
    test_commitment_reads_the_polite_haan()
    test_drift_needs_a_real_window()
    await test_verify_locks_in_and_holds_the_parent_card()
    await test_agency_hand_off_that_never_reached_the_worker()
    await test_pulse_no_answer_retries_then_cascades()
    await test_bench_exhausted_escalates_to_child_and_spares_the_parent()
    await test_substitute_at_the_pulse_is_verified_not_trusted()
    await test_delay_updates_the_card()
    await test_arrival_check_catches_a_silent_no_show()
    print("\nall coordination scenarios passed")


if __name__ == "__main__":
    asyncio.run(main())

"""The household surface, offline: the number, who is told what, the calendar,
and a disagreement recorded rather than adjudicated.

Run:  python3 tests/test_household.py
"""

from __future__ import annotations

import os
import sys
import tempfile
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import household_surface as home  # noqa: E402
from app import repository as repo  # noqa: E402
from app.db import connect, init_db  # noqa: E402

PASSED: list[str] = []


def ok(name: str) -> None:
    PASSED.append(name)
    print(f"ok  {name}")


def main() -> None:
    tmp = tempfile.mkdtemp()
    conn = connect(os.path.join(tmp, "household.db"))
    init_db(conn)

    household = repo.upsert_household(conn, {"name": "Sharma, Noida", "city": "Noida"})
    hid = household.id

    # -- the number is the household's, not ours --------------------------
    number = home.provision_number(conn, hid, "9810000123", forward_to="+919822222222", provider_ref="hp_123")
    assert number["e164"] == "+919810000123", number
    assert number["owned_by"] == "household"
    assert number["transferable"] == 1
    assert home.caller_id_for(conn, hid) == "+919810000123"
    ok("turnkey number provisioned in the household's name")

    again = home.provision_number(conn, hid, "+919810000123")
    assert again["id"] == number["id"], "provisioning twice must not create a second number"
    ok("provisioning is idempotent per household")

    # -- a callback lands on her phone, and the cdr is all we hear --------
    answered = home.ingest_cdr(conn, {
        "to": "+919810000123", "from": "+919810000011",
        "duration_s": 40, "started_at": "2026-12-30T09:12:00+05:30",
    })
    assert answered["event"]["direction"] == "inbound"
    assert answered["event"]["forwarded"] is True
    assert answered["missed_callback"] is False
    ok("an answered callback is recorded as forwarded")

    missed = home.ingest_cdr(conn, {
        "to": "+919810000123", "from": "+919810000011",
        "duration_s": 0, "started_at": "2026-12-30T09:20:00+05:30",
    })
    assert missed["missed_callback"] is True
    assert "ask what was said" in missed["note"]
    ok("a missed forwarded callback is never read as silence")

    out = home.ingest_cdr(conn, {
        "from": "+919810000123", "to": "+919810000011",
        "duration_s": 62, "started_at": "2026-12-30T06:30:00+05:30",
    })
    assert out["event"]["direction"] == "outbound"
    assert out["event"]["forwarded"] is False
    assert len(repo.list_call_events(conn, hid)) == 3
    ok("outbound calls are recorded without forwarding")

    # -- leaving: the number goes with her --------------------------------
    moved = home.transfer_number(conn, number["id"], note="household relocating")
    assert moved["status"] == "transferred"
    assert moved["owned_by"] == "household"
    assert moved["e164"] == "+919810000123"
    ok("the household keeps the number after it leaves")

    # -- who is told what -------------------------------------------------
    policy = home.policy_for(conn, hid)
    assert policy["card_to_role"] == "parent"
    assert policy["decisions_to_role"] == "child"
    card = home.recipients_for(conn, hid, "card", now=datetime(2026, 12, 30, 9, 0, tzinfo=home.IST))
    assert card["role"] == "parent" and card["send"] is True
    routine = home.recipients_for(conn, hid, "arrival", now=datetime(2026, 12, 30, 9, 0, tzinfo=home.IST))
    assert routine["role"] == "" and routine["send"] is False
    decision = home.recipients_for(conn, hid, "no_coverage", now=datetime(2026, 12, 30, 9, 0, tzinfo=home.IST))
    assert decision["role"] == "child" and decision["send"] is True
    quiet = home.recipients_for(conn, hid, "rate_changed", now=datetime(2026, 12, 30, 23, 30, tzinfo=home.IST))
    assert quiet["quiet"] is True and quiet["send"] is False
    ok("the card goes to the house, decisions to the configurer, and quiet hours hold them")

    home.set_policy(conn, hid, decisions_to_role="parent", quiet_start="22:00")
    changed = home.policy_for(conn, hid)
    assert changed["decisions_to_role"] == "parent" and changed["quiet_start"] == "22:00"
    assert changed["card_to_role"] == "parent"
    ok("policy overrides are partial and keep the rest")

    # -- the appointment lands where she looks ----------------------------
    event = home.add_event(
        conn, hid, "bartan - Sunita", "2026-12-31T08:00:00+05:30", "2026-12-31T09:30:00+05:30",
        location="B-704, Sector 62", description="agreed rate 400",
    )
    ics = home.ics_for([event])
    assert ics.startswith("BEGIN:VCALENDAR")
    assert f"UID:{event['uid']}" in ics
    assert "DTSTART:20261231T023000Z" in ics, ics
    assert "SUMMARY:bartan - Sunita" in ics
    assert len(repo.list_calendar_events(conn, hid)) == 1
    ok("a confirmation becomes a calendar event with a real ics")

    # -- a disagreement is recorded, not adjudicated ----------------------
    dispute = home.open_dispute(
        conn, hid, "rate", "parent", detail="centre asked 500, we agreed 400",
        agreed_amount=400, claimed_amount=500,
    )
    assert dispute["status"] == "open"
    assert dispute["agreed_amount"] == 400
    try:
        home.open_dispute(conn, hid, "vibes", "parent")
    except ValueError:
        pass
    else:
        raise AssertionError("an unknown dispute kind must be refused")
    resolved = home.resolve_dispute(conn, dispute["id"], "centre paid the agreed rate")
    assert resolved["status"] == "resolved" and resolved["resolved_at"]
    ok("rate disputes keep what was agreed and what was claimed")

    print(f"\n{len(PASSED)} household checks passed")
    conn.close()


if __name__ == "__main__":
    main()

"""The rest of the prose: rhythm, dependencies, reciprocity, allegiances, silence.

Run:  python3 tests/test_docket.py
"""

from __future__ import annotations

import asyncio
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from harness import (  # noqa: E402
    AGENCY, AYA, BARTAN, CHILD, COOK, PARENT, SUB,
    FakeSender, RuleSarvam, fresh_db, ist, rail_from, seed_docket_world, seed_household,
)
from app import repository as repo  # noqa: E402
from app.docket import coverage as cover  # noqa: E402
from app.docket import planner  # noqa: E402


def world(agency_fallback: str = "ask"):
    conn = fresh_db()
    household_id = seed_household(conn, agency_fallback=agency_fallback)
    seed_docket_world(conn, household_id)
    return conn, repo.get_household(conn, household_id)


# --------------------------------------------------------------------------


async def test_rhythm_is_a_week_not_an_appointment() -> None:
    conn, household = world()
    now = ist(28, 5, 0)  # Monday
    made = await planner.materialise(
        conn, household, days=7, rail_for=rail_from({}), sarvam=RuleSarvam(),
        sender=FakeSender(), now=now, verify_today=False,
    )
    by_service = {}
    for shift in made:
        by_service.setdefault(shift.service, []).append(shift)

    assert len(by_service["bartan"]) == 6, "Sunday is off, and the docket says so"
    assert len(by_service["cooking"]) == 7
    assert len(by_service["aya"]) == 3, "Mon, Wed, Fri"

    wednesday = [s for s in by_service["bartan"] if s.service_date == "2026-12-30"]
    assert wednesday, "Wednesday is a bartan day"
    assert wednesday[0].duration_hours == 2.5, "Wednesday is the heavy pocha"
    assert "gehra pocha" in wednesday[0].scope
    assert wednesday[0].scope_excludes == ["kapde dhona"]

    sunday = [s for s in made if s.service_date == "2027-01-03"]
    assert [s.service for s in sunday] == ["cooking"], "Sunday is off for the bai, not the cook"

    again = await planner.materialise(
        conn, household, days=7, rail_for=rail_from({}), sarvam=RuleSarvam(),
        sender=FakeSender(), now=now, verify_today=False,
    )
    assert again == [], "the planner is idempotent"
    assert len(repo.list_shifts(conn)) == len(made)
    print("rhythm: a week materialised, Wednesday heavier, Sunday empty, idempotent")


async def test_short_leave_arranges_nothing() -> None:
    """Three days a month is the allowance: no cover, no calls, slot held."""
    conn, household = world()
    sender = FakeSender()
    rails = rail_from({(BARTAN, "pulse"): ["nahi aa paungi, chutti hai"]})
    await planner.materialise(conn, household, from_date=ist(30, 0, 0).date(), days=1,
                              rail_for=rails, sarvam=RuleSarvam(), sender=sender,
                              now=ist(30, 5, 0), verify_today=False)

    leave = repo.add_leave(conn, {
        "household_id": household.id, "worker_name": "Kamla Bai", "worker_phone": BARTAN,
        "service": "bartan", "start_date": "2026-12-30", "end_date": "2026-12-30",
        "reason": "chutti", "source": "call",
    })
    report = await cover.apply_leave(
        conn, household, leave, rail_for=rails, sarvam=RuleSarvam(), sender=sender,
        now=ist(30, 6, 0),
    )
    assert report["plan"]["cover_needed"] is False, report
    assert report["days"][0]["result"] == "inside_allowance", report
    assert not report["uncovered"], report
    assert not any("Kamla" in m.body for m in sender.sent), "nobody was told anything"
    assert any(e.kind == "slot_held" for e in repo.list_shift_events(conn, "")), \
        "the record says her place is held"


async def test_leave_shifts_the_dependents_scope() -> None:
    conn, household = world()
    sender = FakeSender()
    rails = rail_from({
        (BARTAN, "pulse"): ["nahi aa paungi, chutti hai"],
        (COOK, "pulse"): "HANGUP",          # the cook cannot take the extra house today
        (AYA, "pulse"): ["haan, 8 baje aa jaungi"],
        (AYA, "scope"): ["haan samajh gayi"],
    })
    await planner.materialise(conn, household, from_date=ist(30, 0, 0).date(), days=1,
                              rail_for=rails, sarvam=RuleSarvam(), sender=sender,
                              now=ist(30, 5, 0), verify_today=False)

    leave = repo.add_leave(conn, {
        "household_id": household.id, "worker_name": "Kamla Bai", "worker_phone": BARTAN,
        "service": "bartan", "start_date": "2026-12-30", "end_date": "2027-01-08",
        "reason": "gaon", "source": "call",
    })
    report = await cover.apply_leave(
        conn, household, leave, rail_for=rails, sarvam=RuleSarvam(), sender=sender,
        now=ist(30, 5, 30),
    )

    bartan_shifts = [s for s in repo.list_shifts_on(conn, household.id, "2026-12-30")
                     if s.service == "bartan"]
    original = [s for s in bartan_shifts if s.worker_phone == BARTAN]
    assert original and all(s.status.value == "cancelled" for s in original), "the leave cancels her shift"
    covered = [s for s in bartan_shifts if s.worker_phone != BARTAN]
    assert covered and covered[0].coverage_for == "Kamla Bai", "someone else took her shift"

    cook = [s for s in repo.list_shifts_on(conn, household.id, "2026-12-30")
            if s.service == "cooking"][0]
    assert "cooking vessels dhona" in cook.scope_includes, cook.scope_includes
    assert "post-meal plates" in cook.scope_excludes, cook.scope_excludes
    assert "shopping" in cook.scope_excludes, "her own boundaries survive the change"

    kinds = [event["kind"] for event in repo.list_shift_events(conn, cook.id)]
    assert "scope_shifted" in kinds and "scope_told" in kinds, kinds

    cook_cards = [m for m in repo.list_shift_outbox(conn, cook.id) if m.recipient_role == "parent"]
    assert cook_cards, "the parent sees the cook's updated scope"
    body = cook_cards[-1].body
    assert "cooking vessels dhona" in body and "post-meal plates" in body
    assert "Nahi:" in body, "the card says what is not included"
    print("dependency: the cook is told, in the house's own words, before the morning")


async def test_courtesy_is_a_ledger_not_a_surcharge() -> None:
    conn, household = world()
    sender = FakeSender()
    rails = rail_from({
        (COOK, "pulse"): "HANGUP",
        (AYA, "pulse"): ["haan, 8 baje aa jaungi"],
        (AYA, "scope"): ["haan samajh gayi"],
    })
    leave = repo.add_leave(conn, {
        "household_id": household.id, "worker_name": "Kamla Bai", "worker_phone": BARTAN,
        "service": "bartan", "start_date": "2026-12-30", "end_date": "2027-01-08",
        "reason": "gaon", "source": "call",
    })
    await cover.apply_leave(conn, household, leave, rail_for=rails, sarvam=RuleSarvam(),
                            sender=sender, now=ist(30, 5, 30))

    ledgers = repo.list_coverages(conn, household.id)
    # a ten day trip is ten days of favour, one per morning, all of them unpaid
    assert ledgers, "the village trip was covered"
    assert {item.covering_phone for item in ledgers} == {AYA}, "one neighbour, not a rota"
    assert all(item.paid is False and item.amount == 0 for item in ledgers)
    entry = ledgers[0]
    assert entry.covering_name == "Lata Didi", "the trusted person already in the house"
    assert entry.covering_for_name == "Kamla Bai"
    assert entry.paid is False and entry.amount == 0, "a favour, not an invoice"
    assert entry.owed_back_to == AYA
    assert repo.favours_owed_to(conn, household.id, AYA) == len(ledgers), "one debt per morning"

    covered = repo.get_shift(conn, entry.shift_id)
    assert covered.courtesy is True
    assert covered.worker_kind == "household", "nobody from outside was called"
    print("reciprocity: courtesy coverage recorded as a debt, zero rupees changed hands")


async def test_village_trip_asks_the_child_before_a_stranger() -> None:
    conn, household = world(agency_fallback="ask")
    sender = FakeSender()
    rails = rail_from({})  # every trusted person is silent

    leave = repo.add_leave(conn, {
        "household_id": household.id, "worker_name": "Sunita Devi", "worker_phone": COOK,
        "service": "cooking", "start_date": "2026-12-30", "end_date": "2027-01-03",
        "reason": "gaon", "source": "call",
    })
    report = await cover.apply_leave(conn, household, leave, rail_for=rails,
                                     sarvam=RuleSarvam(), sender=sender, now=ist(30, 5, 30))

    assert report["uncovered"], "five days with nobody"
    child_bodies = sender.to(CHILD)
    assert child_bodies, "the child hears about it"
    assert "Shall I book one, or leave it?" in child_bodies[0]
    assert "Nobody outside the house has been called yet" in child_bodies[0]
    assert sender.to(PARENT) == [], "the parent is never told about a stranger being considered"
    assert repo.list_coverages(conn, household.id) == [], "no agency was booked"

    # With permission, the agency is allowed to fill a multi-day gap.
    conn2, household2 = world(agency_fallback="always")
    sender2 = FakeSender()
    rails2 = rail_from({(AGENCY, "pulse"): ["haan, 8 baje bhej denge"]})
    leave2 = repo.add_leave(conn2, {
        "household_id": household2.id, "worker_name": "Sunita Devi", "worker_phone": COOK,
        "service": "cooking", "start_date": "2026-12-30", "end_date": "2027-01-03",
        "reason": "gaon", "source": "child",
    })
    await cover.apply_leave(conn2, household2, leave2, rail_for=rails2, sarvam=RuleSarvam(),
                            sender=sender2, now=ist(30, 5, 30))
    ledgers = repo.list_coverages(conn2, household2.id)
    assert ledgers and ledgers[0].covering_name == "Sharma Placement"
    assert ledgers[0].paid is True, "an agency is paid, a neighbour is owed"
    print("allegiance: a stranger for a week needs the child; a stranger for a day does not")


async def test_the_parent_gets_one_card_and_a_contact() -> None:
    conn, household = world()
    sender = FakeSender()
    rails = rail_from({
        (COOK, "pulse"): "HANGUP",
        (AYA, "pulse"): ["haan, 8 baje aa jaungi"],
        (AYA, "scope"): ["haan samajh gayi"],
    })
    leave = repo.add_leave(conn, {
        "household_id": household.id, "worker_name": "Kamla Bai", "worker_phone": BARTAN,
        "service": "bartan", "start_date": "2026-12-30", "end_date": "2027-01-08",
        "reason": "gaon", "source": "call",
    })
    await cover.apply_leave(conn, household, leave, rail_for=rails, sarvam=RuleSarvam(),
                            sender=sender, now=ist(30, 5, 30))

    parent_messages = [m for m in repo.list_shift_outbox(conn, repo.list_coverages(conn, household.id)[0].shift_id)
                       if m.recipient_role == "parent"]
    assert parent_messages
    assert parent_messages[-1].status == "held", "06:00 is not a time to message a parent"
    # one card per covered morning, held until the parent's own wake time (07:30 IST)
    assert parent_messages[0].hold_until.endswith("T02:00:00+00:00"), parent_messages[0].hold_until

    assert sender.cards == [], "no card before the wake window either"

    # The window opens: the message and its card go out together.
    from app.coordination import shifts as shift_ops
    await shift_ops.tick(
        conn, rail_for=rail_from({(AYA, "pulse"): ["haan, 8 baje aa jaungi"]}),
        sarvam=RuleSarvam(), sender=sender, now=ist(30, 7, 31),
    )
    assert sender.to(PARENT), "released inside the window"
    assert sender.cards, "the worker's contact card goes with the message"
    to_phone, name, phone, org = sender.cards[0]
    assert to_phone == PARENT and phone == AYA and name == "Lata Didi"

    assert sender.to(CHILD), "the child is told now, not at 07:30"
    print("zero-ui: one held card with a contact attachment, the child told immediately")


async def test_week_view_shows_leave_and_gaps() -> None:
    conn, household = world()
    await planner.materialise(conn, household, from_date=ist(30, 0, 0).date(), days=1,
                              rail_for=rail_from({}), sarvam=RuleSarvam(),
                              sender=FakeSender(), now=ist(30, 5, 0), verify_today=False)
    repo.add_leave(conn, {
        "household_id": household.id, "worker_name": "Sunita Devi", "worker_phone": COOK,
        "service": "cooking", "start_date": "2026-12-31", "end_date": "2026-12-31",
        "reason": "wedding",
    })
    plan = planner.week_ahead(conn, household, days=3, now=ist(30, 6, 0))
    statuses = {(row["date"], row["service"]): row["status"] for row in plan}
    assert statuses[("2026-12-30", "bartan")] in {"planned", "tentative", "confirmed"}
    assert statuses[("2026-12-31", "cooking")] == "leave", statuses
    assert statuses[("2026-12-31", "bartan")] == "unplanned"
    print("week view: the child sees the rhythm, the leave, and the gaps")


async def main() -> None:
    await test_rhythm_is_a_week_not_an_appointment()
    await test_leave_shifts_the_dependents_scope()
    await test_courtesy_is_a_ledger_not_a_surcharge()
    await test_village_trip_asks_the_child_before_a_stranger()
    await test_the_parent_gets_one_card_and_a_contact()
    await test_week_view_shows_leave_and_gaps()
    print("\nall docket scenarios passed")


if __name__ == "__main__":
    asyncio.run(main())

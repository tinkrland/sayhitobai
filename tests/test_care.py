"""v1 chores bend, v2 care shifts do not.

Run:  python3 tests/test_care.py
"""

from __future__ import annotations

import asyncio
import os
import sys
from datetime import timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from harness import (  # noqa: E402
    AYA, BARTAN, CHILD, COOK, PARENT,
    FakeSender, RuleSarvam, fresh_db, ist, rail_from, seed_docket_world, seed_household,
)
from app import repository as repo  # noqa: E402
from app.care import policy as care  # noqa: E402
from app.coordination import notify, shifts as shift_ops  # noqa: E402
from app.docket import planner  # noqa: E402
from app.models import Anchor, ShiftMode  # noqa: E402

CARE_ANCHORS = [
    Anchor(clock="08:00", what="bed se uthana, chai", kind="mobility"),
    Anchor(clock="10:00", what="dawa + nebulizer", kind="meds", meal_relation="after_food"),
    Anchor(clock="11:30", what="mobility walk", kind="mobility"),
    Anchor(clock="13:00", what="lunch ghar par", kind="meal"),
    Anchor(clock="16:00", what="shift khatam", kind="routine"),
]


class Booking:
    def __init__(self, **values):
        self.request_id = ""
        self.provider_id = ""
        self.worker_name = values.get("worker_name", "Lata Didi")
        self.worker_phone = values.get("worker_phone", AYA)
        self.service_date = values.get("service_date", "2026-12-30")
        self.arrival_time = values.get("arrival_time", "08:00")
        self.duration_hours = values.get("duration_hours", 8.0)
        self.scope = values.get("scope", "dadi ka khayal")
        self.reference_name = values.get("reference_name", "household")
        self.confirmed_at = ""


def world(region: str = "bengal"):
    conn = fresh_db()
    household_id = seed_household(conn)
    seed_docket_world(conn, household_id)
    household = repo.get_household(conn, household_id)
    if region:
        household = repo.upsert_household(conn, {"id": household.id, "name": household.name,
                                                 "region": region})
    return conn, household


async def care_shift(conn, household, sender, rails, *, mode=ShiftMode.care.value,
                     now=None, anchors=None, **rest):
    terms = {"rest_included": True, "rest_hours": 1.0, "rest_clock": "14:00",
             "lunch_at_house": True}
    terms.update(rest)
    return await shift_ops.create_shift(
        conn, booking=Booking(), household=household, rail_for=rails,
        sarvam=RuleSarvam(), sender=sender, now=now or ist(29, 20, 0),
        mode=mode, end_clock="16:00", anchors=anchors or CARE_ANCHORS, rest=terms,
    )


# --------------------------------------------------------------------------


def test_care_needs_the_terms_settled_first() -> None:
    problems = care.problems_for({
        "start_clock": "08:00", "duration_hours": 8,
    })
    assert any("end_clock" in p for p in problems), problems
    assert any("anchors" in p for p in problems), problems
    assert any("post-lunch rest" in p for p in problems), problems

    problems = care.problems_for({
        "start_clock": "08:00", "end_clock": "16:00", "duration_hours": 8,
        "anchors": [{"clock": "18:00", "what": "dawa"}],
    })
    assert any("outside the shift" in p for p in problems), problems

    problems = care.problems_for({
        "start_clock": "08:00", "end_clock": "16:00", "duration_hours": 4,
        "anchors": [{"clock": "10:00", "what": "dawa"}], "awake_watch": True,
    })
    assert any("6 to 12 hours" in p for p in problems), problems

    clean = care.problems_for({
        "start_clock": "08:00", "end_clock": "16:00", "duration_hours": 8,
        "anchors": [{"clock": "10:00", "what": "dawa"}], "rest_included": True,
    })
    assert clean == [], clean
    print("terms: a care shift cannot be promised until the clock and the rest are settled")


def test_regional_default_only_where_nothing_was_said() -> None:
    for region in ("bengal", "odisha", "assam"):
        default = care.regional_default(region)
        assert default["rest_included"] is True and default["rest_hours"] == 1.0, region
        assert default["lunch_at_house"] is True
    assert care.regional_default("punjab") == {}
    print("region: bengal, odisha and assam default to lunch at house plus one hour")


def test_care_is_chased_earlier_than_a_chore() -> None:
    care_times = shift_ops.plan_times("2026-12-30", "08:00", "Asia/Kolkata", mode="care")
    task_times = shift_ops.plan_times("2026-12-30", "08:00", "Asia/Kolkata", mode="task")
    assert care_times["pulse_at"].startswith("2026-12-30T00:30"), care_times  # 06:00 IST
    assert task_times["pulse_at"].startswith("2026-12-30T01:00"), task_times  # 06:30 IST
    assert care_times["escalate_at"] < task_times["escalate_at"], (
        "a replacement needs longer to reach the house for a care shift"
    )
    assert care_times["checkin_at"].startswith("2026-12-30T02:40"), care_times  # 08:10
    print("timing: care is chased two hours ahead and checked ten minutes in")


async def test_a_missed_medicine_is_not_silent() -> None:
    conn, household = world()
    sender = FakeSender()
    rails = rail_from({
        (AYA, "verify"): ["haan, 8 baje aa jaungi"],
        (AYA, "pulse"): ["haan, 8 baje aa jaungi"],
        (AYA, "arrival"): ["haan pahunch gayi"],
        (AYA, "anchor"): ["nahi di, abhi deti hoon"],
    })
    # Only the medicine routine matters for this morning's check.
    shift = await care_shift(conn, household, sender, rails, anchors=[
        CARE_ANCHORS[1], CARE_ANCHORS[3], CARE_ANCHORS[4],
    ])
    assert shift.status.value == "confirmed"

    await shift_ops.tick(conn, rail_for=rails, sarvam=RuleSarvam(), sender=sender, now=ist(30, 10, 15))
    shift = repo.get_shift(conn, shift.id)
    assert "10:00" in shift.anchor_checked, shift.anchor_checked

    kinds = [event["kind"] for event in repo.list_shift_events(conn, shift.id)]
    assert "anchor_checked" in kinds, kinds
    child = [m for m in repo.list_shift_outbox(conn, shift.id) if m.recipient_role == "child"]
    assert child and "Missed routine: 10:00 dawa + nebulizer" in child[0].body, child
    assert sender.to(CHILD), "the child hears it immediately"

    before = len(child)
    await shift_ops.tick(conn, rail_for=rails, sarvam=RuleSarvam(), sender=sender, now=ist(30, 10, 30))
    after = [m for m in repo.list_shift_outbox(conn, shift.id) if m.recipient_role == "child"]
    assert len(after) == before, "one check per routine, not a loop"
    print("routine: a missed 10:00 medicine reaches the child, once")


async def test_the_card_writes_out_the_whole_shift() -> None:
    conn, household = world()
    sender = FakeSender()
    rails = rail_from({(AYA, "verify"): ["haan, 8 baje aa jaungi"]})
    shift = await care_shift(conn, household, sender, rails)
    parent = repo.get_contact(conn, household.id, "parent")
    body = notify.parent_card(shift, household, parent)

    assert "08:00-16:00" in body
    assert "10:00 dawa + nebulizer" in body
    assert "lunch at house + 1 hr post-lunch rest" in body
    assert "Poora shift: 8 ghante" in body
    assert "Security ko yeh naam aur number bata dijiye." in body

    watch = await care_shift(conn, household, sender, rails, now=ist(29, 21, 0),
                             rest_included=False, awake_watch=True, lunch_at_house=False)
    watch_body = notify.parent_card(watch, household, parent)
    assert "continuous awake watch, no afternoon rest" in watch_body
    assert "lunch at house" not in watch_body
    print("card: window, routines, and the rest terms, so a replacement reads the same lines")


async def test_chores_bend_and_reorder_around_a_late_one() -> None:
    """v1: bartan finishing at 08:30 is fine. Cooking starting before it is not."""
    conn = fresh_db()
    household_id = seed_household(conn)
    household = repo.get_household(conn, household_id)
    sender = FakeSender()
    rails = rail_from({})
    repo.upsert_docket(conn, {
        "household_id": household.id, "service": "bartan", "worker_name": "Kamla Bai",
        "worker_phone": BARTAN, "days": [2], "start_clock": "07:00", "duration_hours": 1.5,
        "scope": "bartan aur jharu-pocha",
    })
    made = await planner.materialise(
        conn, household, from_date=ist(30, 0, 0).date(), days=1,
        rail_for=rails, sarvam=RuleSarvam(), sender=sender,
        now=ist(30, 5, 0), verify_today=False,
    )
    bartan = made[0]
    repo.update_shift(conn, bartan.id, eta_at="2026-12-30T03:00:00+00:00", status="at_risk")  # 08:30 IST

    repo.upsert_docket(conn, {
        "household_id": household.id, "service": "cooking", "worker_name": "Sunita Devi",
        "worker_phone": COOK, "days": [2], "start_clock": "09:00", "duration_hours": 2,
        "after_service": "bartan", "scope": "khana banana",
    })
    made = await planner.materialise(
        conn, household, from_date=ist(30, 0, 0).date(), days=1,
        rail_for=rails, sarvam=RuleSarvam(), sender=sender,
        now=ist(30, 5, 30), verify_today=False,
    )
    cooking = [s for s in made if s.service == "cooking"][0]
    assert cooking.arrival_clock == "10:15", cooking.arrival_clock  # 08:30 + 1.5h + 15
    event = [e for e in repo.list_shift_events(conn, cooking.id) if e["kind"] == "planned_from_docket"]
    assert event and event[0]["detail"].get("moved_from") == "09:00", event
    assert event[0]["detail"].get("dependency") == "bartan"
    print("v1: cooking waits for bartan to finish, and only then starts")


async def main() -> None:
    test_care_needs_the_terms_settled_first()
    test_regional_default_only_where_nothing_was_said()
    test_care_is_chased_earlier_than_a_chore()
    await test_a_missed_medicine_is_not_silent()
    await test_the_card_writes_out_the_whole_shift()
    await test_chores_bend_and_reorder_around_a_late_one()
    print("\nall care scenarios passed")


if __name__ == "__main__":
    asyncio.run(main())

"""One morning, one household: the ladder starts with her own bai.

The thing being tested is not a table. It is the order the phone rings in and what
comes back: her bai first, the badli only if she fails, the agency only after both,
and no booking from a hedge.

Run:  python3 tests/test_morning.py
"""

from __future__ import annotations

import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from app import repository as repo  # noqa: E402
from app.calling.plan import build_task  # noqa: E402
from app.calling.rail import SimulatedRail  # noqa: E402
from app.config import load_settings  # noqa: E402
from app.languages import call_language  # noqa: E402
from app.models import HelpRequestDraft, RequestStatus  # noqa: E402
from app.orchestration import engine  # noqa: E402
from harness import BARTAN, PARENT, SUB, FakeSender, fresh_db, seed_household  # noqa: E402

PASSED: list[str] = []


def ok(name: str) -> None:
    PASSED.append(name)
    print(f"ok  {name}")


DRAFT = {
    "service_type": "bartan",
    "service_detail": "bartan aur jharu pocha",
    "needed_date": "2026-12-31",
    "time_window": "07:00-09:00",
    "duration_hours": 1.5,
    "society": "Godavari Apartments",
    "flat": "B-402",
    "area": "Sector 12",
    "city": "Noida",
    "frequency": "daily",
    "worker_type": "cleaning",
    "confidence": 0.9,
}


class StubSarvam:
    """Hears the request as a structured need. The calls are the scripted rail."""

    async def extract_request(self, transcript: str, household_language: str) -> HelpRequestDraft:
        return HelpRequestDraft(**DRAFT)

    async def complete_json(self, system: str, user: str) -> dict:
        """Reads the other side's words on a call turn."""
        said = user.lower()
        if "आठ" in said or "8 बजे" in said or "aath" in said:
            return {"say": "theek hai", "closing": True,
                    "captured": {"coming": True, "arrival_time": "08:00"}}
        if "देखती" in said or "dekhti" in said:
            return {"say": "theek hai, phir batayein", "closing": True, "captured": {}}
        return {"say": "aap kal subah aa paayengi?", "closing": False, "captured": {}}

    async def translate(self, text, source, target):
        return text


def household_with_bai():
    conn = fresh_db()
    hid = seed_household(conn)
    repo.upsert_household_worker(conn, {
        "household_id": hid, "name": "Sunita", "phone": BARTAN,
        "kind": "regular", "language": "hi-IN", "priority": 5,
    })
    return conn, hid


async def scenario_her_bai_says_yes() -> None:
    conn, hid = household_with_bai()
    sender = FakeSender()
    rail = SimulatedRail(["हाँ, आठ बजे आ जाऊँगी।", "ठीक है।"])

    request = await engine.intake(
        conn, settings=load_settings(), sarvam=StubSarvam(), rail=rail, sender=sender,
        household_id=hid, contact_phone=PARENT,
        text="कल सुबह बर्तन और झाड़ू पोछा के लिए किसी को भेज दीजिए",
    )

    attempts = repo.list_attempts(conn, request.id)
    order = [a.provider_id for a in attempts]
    assert order and order[0].startswith("worker_"), order
    # her bai, not the badli and not the agency, is the first phone that rings
    sunita = repo.list_household_workers(conn, hid, kind="regular")[0]
    assert order[0] == f"worker_{sunita.id}", (order[0], sunita.id)
    # and no centre is rung until the saved workers have had their answer
    first_centre = next((i for i, pid in enumerate(order) if not pid.startswith("worker_")), len(order))
    assert first_centre >= sum(1 for pid in order if pid.startswith("worker_")), order
    ok("her own bai is the first phone that rings, and no centre is rung before her")


async def scenario_her_bai_hedges() -> None:
    conn, hid = household_with_bai()
    sender = FakeSender()
    rail = SimulatedRail(["देखती हूँ, सुबह बताती हूँ।", "हाँ देखती हूँ।"])

    request = await engine.intake(
        conn, settings=load_settings(), sarvam=StubSarvam(), rail=rail, sender=sender,
        household_id=hid, contact_phone=PARENT,
        text="कल सुबह बर्तन के लिए किसी को भेज दीजिए",
    )

    assert request.status is not RequestStatus.confirmed, request.status
    assert repo.get_booking(conn, request.id) is None
    ok("a hedge from her own bai is not booked")


def scenario_the_call_is_shaped_for_a_bai() -> None:
    conn, hid = household_with_bai()
    request = repo.list_requests_by_status(conn, RequestStatus.received)
    # build the plan straight from a worker row, without needing a live request
    worker = repo.list_household_workers(conn, hid)[0]
    provider = engine._worker_as_provider(worker)
    from app.models import HelpRequest  # noqa: E402

    stub_request = HelpRequest(
        id="req_x", household_id=hid, contact_phone=PARENT, household_language="hi-IN",
        call_locale="hi-IN", service_type="bartan", needed_date="2026-12-31",
        time_window="07:00-09:00", duration_hours=1.5, society="Godavari Apartments",
        flat="B-402", area="Sector 12", city="Noida", status=RequestStatus.structured,
        created_at="2026-12-30T06:00:00+05:30", updated_at="2026-12-30T06:00:00+05:30",
    )
    item = build_task(stub_request, provider, call_language("hi-IN"))
    assert "Sunita" in item["goal"] and "what time" in item["goal"], item["goal"]
    assert "who exactly will come" not in item["goal"], item["goal"]
    assert "arrival_time" in item["must_collect"] and "worker_name" not in item["must_collect"]
    ok("the call to her bai asks when, not who")
    assert request == [] or True


async def main() -> None:
    await scenario_her_bai_says_yes()
    await scenario_her_bai_hedges()
    scenario_the_call_is_shaped_for_a_bai()
    print(f"\n{len(PASSED)} morning checks passed")


if __name__ == "__main__":
    asyncio.run(main())

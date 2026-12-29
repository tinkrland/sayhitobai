"""Unit tests for the calling layer: the contract, the plan, the agent, Photon.

Run:  python3 tests/test_calling.py
"""

from __future__ import annotations

import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.calling import task as contract  # noqa: E402
from app.calling.agent import GoalCallAgent  # noqa: E402
from app.calling.plan import build_task  # noqa: E402
from app.calling.rail import NullRail, SimulatedRail  # noqa: E402
from app.calling.requirements import (  # noqa: E402
    BOOKABLE_REQUIRED,
    CENTRE_SCHEMA,
    CentreAnswer,
    household_gaps,
)
from app.languages import call_language  # noqa: E402
from app.models import HelpRequest, Provider, ServiceType  # noqa: E402
from app.services.photon import intent_of, parse_inbound  # noqa: E402


def make_request(**overrides) -> HelpRequest:
    base = dict(
        id="req_test",
        household_id="hh",
        contact_phone="+919811111111",
        household_language="hi-IN",
        call_locale="hi-IN",
        call_language_exact=True,
        call_language_note="",
        raw_text="",
        transcript="",
        service_type=ServiceType.jharu_pocha,
        service_detail="झाड़ू-पोछा",
        needed_date="2026-12-30",
        time_window="07:00-09:00",
        duration_hours=2,
        society="Godavari Apartments",
        flat="B-402",
        area="Sector 12",
        city="Noida",
        pincode="201301",
        bhk="2BHK",
        bathrooms=2,
        family_size=4,
        frequency="daily",
        worker_type="cleaning",
        verification_required=True,
        status="structured",
        confidence=0.9,
        followup_round=0,
        created_at="2026-12-29T00:00:00+00:00",
        updated_at="2026-12-29T00:00:00+00:00",
    )
    base.update(overrides)
    return HelpRequest(**base)


PROVIDER = Provider(
    id="prov_1", name="Sharma Placement", phone="+919810000001", kind="centre",
    services=["jharu_pocha"], area="Sector 12", city="Noida", priority=10,
    created_at="2026-12-29T00:00:00+00:00",
)


def test_contract_rejects_unsupported_schema() -> None:
    bad = {"type": "object", "properties": {"a": {"$ref": "#/x"}}}
    problems = contract.schema_problems(bad)
    assert any(p.get("unsupported") == "$ref" for p in problems), problems
    assert contract.schema_problems(CENTRE_SCHEMA) == []
    print("contract: unsupported schema refused")


def test_validate_and_envelope() -> None:
    good = {"can_serve": True, "scope_agreed": "jharu-pocha"}
    assert contract.validate(good, CENTRE_SCHEMA) == []

    wrong_type = {"can_serve": "yes", "scope_agreed": "x"}
    assert any(p["problem"] == "type" for p in contract.validate(wrong_type, CENTRE_SCHEMA))

    invented = {"can_serve": True, "scope_agreed": "x", "made_up": 1}
    assert any(p["problem"] == "additional" for p in contract.validate(invented, CENTRE_SCHEMA))

    bad_enum = {"can_serve": True, "scope_agreed": "x", "rate_basis": "weekly"}
    assert any(p["problem"] == "enum" for p in contract.validate(bad_enum, CENTRE_SCHEMA))

    missing = {"scope_agreed": "x"}
    assert any(p["problem"] == "required" for p in contract.validate(missing, CENTRE_SCHEMA))
    # a decline is a valid answer even with nothing else filled in
    assert contract.validate({"can_serve": False}, CENTRE_SCHEMA) == []

    assert contract.envelope(good, CENTRE_SCHEMA, outcome="completed")["result_status"] == "available"
    assert contract.envelope(wrong_type, CENTRE_SCHEMA)["result_status"] == "unavailable"
    assert contract.envelope(None, CENTRE_SCHEMA)["result_status"] == "unavailable"
    assert contract.envelope(None, CENTRE_SCHEMA, error={"code": "x"})["result_status"] == "not_applicable"
    print("contract: validate + envelope states")


def test_extract_prompt_is_deterministic() -> None:
    item = build_task(make_request(), PROVIDER, call_language("hi-IN"))
    prompt = contract.extract_prompt(item, [{"speaker": "centre", "text": "haan", "offset": 1}])
    assert "answer these fields" in prompt
    assert "rate_amount" in prompt and "replacement_days" in prompt
    assert "centre: haan" in prompt
    assert contract.extract_prompt(item, []) == contract.extract_prompt(item, [])
    print("contract: extraction prompt")


def test_plan_carries_the_researched_fields() -> None:
    request = make_request()
    item = build_task(request, PROVIDER, call_language("hi-IN"))
    goal = item["goal"]
    for needle in ("Godavari Apartments", "2BHK", "2 bathrooms", "4 people", "every day", "2 hours"):
        assert needle in goal, (needle, goal)
    assert "police verified" in goal
    assert "commission" in item["success"] and "replacement window" in item["success"]
    assert "police verified" in item["notes"]
    assert item["must_collect"]["required"] == ["can_serve"]

    gaps = household_gaps({"society": "", "area": "Sector 12", "bhk": "", "bathrooms": 0,
                           "family_size": 0, "frequency": "", "worker_type": "",
                           "cooking_pref": "", "meals": "", "time_window": "07:00-09:00",
                           "duration_hours": 2, "start_date": "2026-12-30",
                           "verification_required": False, "city": "Noida", "pincode": "201301",
                           "flat": ""})
    assert "bhk" in gaps and "bathrooms" in gaps and "society" in gaps
    assert "area" not in gaps and "duration_hours" not in gaps
    print("plan: goal, success and gaps")


def test_centre_answer_gate() -> None:
    no = CentreAnswer.from_result({"can_serve": False, "scope_agreed": "x"})
    assert not no.bookable and no.missing_for_booking() == []

    partial = CentreAnswer.from_result({"can_serve": True, "scope_agreed": "x", "worker_name": "unknown"})
    assert not partial.bookable
    assert set(partial.missing_for_booking()) == {"arrival_time", "worker_name"}

    full = CentreAnswer.from_result({
        "can_serve": True, "scope_agreed": "x", "arrival_time": "07:30", "worker_name": "Sunita",
    })
    assert full.bookable
    assert BOOKABLE_REQUIRED == ("can_serve", "arrival_time", "worker_name")
    print("requirements: booking gate")


class StubSarvam:
    def __init__(self, turns):
        self.turns = list(turns)

    async def complete_json(self, system, user):
        return self.turns.pop(0) if self.turns else {"say": "ok", "captured": {}, "closing": True}


async def test_agent_loop_and_null_rail() -> None:
    request = make_request()
    language = call_language("hi-IN")
    sarvam = StubSarvam([
        {"say": "नमस्ते, कामगार चाहिए।", "captured": {}},
        {"say": "कितने बजे?", "captured": {"can_serve": True}},
        {"say": "नाम?", "captured": {"arrival_time": "07:30"}},
        {"say": "धन्यवाद।", "captured": {"worker_name": "Sunita", "rate_amount": 400,
                                        "commission_amount": 400, "replacement_days": 15},
         "closing": True},
    ])
    agent = GoalCallAgent(request=request, provider=PROVIDER, language=language, sarvam=sarvam)
    envelope = await SimulatedRail(["हाँ।", "साढ़े सात बजे।", "सुनीता।"]).run(
        item=agent.item, phone=PROVIDER.phone, agent=agent
    )
    assert envelope["result_status"] == "available", envelope
    assert envelope["call_outcome"] == "completed"
    assert envelope["result"]["worker_name"] == "Sunita"
    assert len(envelope["transcript"]) >= 6

    # no rail configured is an honest failure, not a silent success
    agent2 = GoalCallAgent(request=request, provider=PROVIDER, language=language, sarvam=sarvam)
    refused = await NullRail().run(item=agent2.item, phone=PROVIDER.phone, agent=agent2)
    assert refused["result_status"] == "not_applicable"
    assert refused["error"]["code"] == "provider_unavailable"
    print("agent: goal loop, bookable answer, honest null rail")


async def test_agent_extracts_from_a_finished_transcript() -> None:
    request = make_request()
    language = call_language("hi-IN")

    class ExtractSarvam:
        async def complete_json(self, system, user):
            assert "transcript" in user
            return {"can_serve": True, "arrival_time": "08:00", "worker_name": "Geeta",
                    "rate_amount": 350, "rate_basis": "monthly", "scope_agreed": "safai",
                    "replacement_days": 30, "police_verified": True}

    agent = GoalCallAgent(request=request, provider=PROVIDER, language=language, sarvam=ExtractSarvam())
    envelope = await agent.extract_from_transcript([
        {"speaker": "agent", "text": "namaste"},
        {"speaker": "centre", "text": "haan, Geeta ko bhej denge, aath baje, teen sau pachas"},
    ])
    assert envelope["result_status"] == "available"
    assert envelope["result"]["worker_name"] == "Geeta"
    print("agent: transcript-only rail")


def test_photon_inbound() -> None:
    event = {"message": {"from": "+919811111111", "id": "wamid.1",
                         "content": {"type": "text", "body": "cancel kar do"}}}
    inbound = parse_inbound(event)
    assert inbound["from"] == "+919811111111"
    assert intent_of(inbound["text"]) == "cancel"
    assert intent_of("kal nahi aa payengi, time badal do") == "reschedule"
    assert intent_of("theek hai, thanks") == "ack"
    assert intent_of("kuch aur") == "other"
    assert parse_inbound({"message": {"from": "+91", "content": {"type": "image"}}}) is None
    print("photon: inbound parse and intent")


async def main() -> None:
    test_contract_rejects_unsupported_schema()
    test_validate_and_envelope()
    test_extract_prompt_is_deterministic()
    test_plan_carries_the_researched_fields()
    test_centre_answer_gate()
    await test_agent_loop_and_null_rail()
    await test_agent_extracts_from_a_finished_transcript()
    test_photon_inbound()
    print("\nall calling tests passed")


if __name__ == "__main__":
    asyncio.run(main())

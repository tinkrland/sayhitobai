"""Live check of the calling layer against the real Sarvam models.

    python3 scripts/smoke_calling.py

Two things are verified, because they are the two the product rests on:

1. intake pulls the fields a centre actually needs out of a casual Hindi message;
2. the goal-oriented agent, given a real centre's answer, speaks Hindi and
   captures the schema fields.

No calls are placed and no messages are sent.
"""

from __future__ import annotations

import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.calling.agent import GoalCallAgent  # noqa: E402
from app.config import load_settings  # noqa: E402
from app.languages import call_language  # noqa: E402
from app.models import HelpRequest, Provider, ServiceType  # noqa: E402
from app.services.sarvam import SarvamClient  # noqa: E402

MESSAGE = (
    "कल सुबह से गोदावरी अपार्टमेंट बी-402 में झाड़ू पोछा और बर्तन के लिए कोई भेज दीजिए। "
    "दो बीएचके है, दो बाथरूम, चार लोग रहते हैं। रोज़ सुबह सात बजे दो घंटे। "
    "पुलिस वेरिफाइड आदमी चाहिए, सोसाइटी गेट पास के लिए।"
)

CENTRE_REPLY = "हाँ, दो बीएचके के लिए सुबह सात बजे भेज देंगे, सुनीता देवी आएँगी, चार सौ रुपये महीने का।"


def stub_request(draft) -> HelpRequest:
    return HelpRequest(
        id="req_smoke", household_id="hh_smoke", contact_phone="+919811111111",
        household_language="hi-IN", call_locale="hi-IN", call_language_exact=True,
        call_language_note="", raw_text=MESSAGE, transcript=MESSAGE,
        service_type=draft.service_type, service_detail=draft.service_detail,
        needed_date=draft.needed_date, time_window=draft.time_window,
        duration_hours=draft.duration_hours, society=draft.society, flat=draft.flat,
        area=draft.area, city=draft.city, pincode=draft.pincode, bhk=draft.bhk,
        bathrooms=draft.bathrooms, family_size=draft.family_size, frequency=draft.frequency,
        worker_type=draft.worker_type, cooking_pref=draft.cooking_pref, meals=draft.meals,
        verification_required=draft.verification_required, budget_note=draft.budget_note,
        notes=draft.notes, confidence=draft.confidence, status="structured",
        followup_round=0, created_at="2026-12-29T00:00:00+00:00",
        updated_at="2026-12-29T00:00:00+00:00",
    )


async def main() -> None:
    settings = load_settings()
    if not settings.sarvam_api_key:
        print("SARVAM_API_KEY is not set")
        raise SystemExit(1)

    async with SarvamClient(settings) as sarvam:
        draft = await sarvam.extract_request(MESSAGE, "hi-IN")
        print("intake ok")
        print(draft.model_dump_json(indent=1))

        request = stub_request(draft)
        provider = Provider(
            id="prov_smoke", name="Sharma Placement", phone="+919810000001", kind="centre",
            services=["jharu_pocha"], area="Sector 12", city="Noida", priority=10,
            created_at="2026-12-29T00:00:00+00:00",
        )
        agent = GoalCallAgent(
            request=request, provider=provider, language=call_language("hi-IN"), sarvam=sarvam
        )
        print("\ngoal:", agent.item["goal"])
        print("notes:", agent.item["notes"].replace("\n", " | "))

        opening = await agent.opening()
        print("\nagent opening:", opening.say)
        turn = await agent.respond(CENTRE_REPLY)
        print("centre:", CENTRE_REPLY)
        print("agent:", turn.say)
        print("captured:", turn.captured)

        envelope = await agent.finalize()
        print("\nresult_status:", envelope["result_status"])
        print("result:", envelope["result"])
        print("bookable:", agent.bookable)


if __name__ == "__main__":
    asyncio.run(main())

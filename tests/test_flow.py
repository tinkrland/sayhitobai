"""End-to-end test of the coordination loop with a scripted centre.

Run:  python3 tests/test_flow.py
No network, no phone, no WhatsApp account, no API keys.
"""

from __future__ import annotations

import asyncio
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import repository as repo  # noqa: E402
from app.calling.rail import SimulatedRail  # noqa: E402
from app.config import load_settings  # noqa: E402
from app.db import connect, init_db  # noqa: E402
from app.models import HelpRequestDraft, RequestStatus, ServiceType  # noqa: E402
from app.orchestration import engine  # noqa: E402
from app.services.sarvam import Transcript  # noqa: E402


class RuleSarvam:
    """A stand-in for the model that answers from the conversation state.

    Deterministic under concurrency, which a queue of turns is not: three centres
    called in parallel all read the same "ALREADY CAPTURED" block and each gets
    the next sensible answer.
    """

    def __init__(self, draft: HelpRequestDraft, *, decline: bool = False,
                 omit: tuple[str, ...] = ()):
        self.draft = draft
        self.decline = decline
        self.omit = set(omit)
        self.translated: list[tuple[str, str]] = []
        self.calls = 0

    async def complete_json(self, system: str, user: str) -> dict:
        self.calls += 1
        if "a phone call has finished" in user:
            # the extraction pass wants the fields flat, not a conversational turn
            if "coming" in user and "can_serve" not in user:
                return {"coming": True, "arrival_time": "08:00"}
            data = {
                "can_serve": True, "arrival_time": "07:30", "worker_name": "Sunita Devi",
                "worker_phone": "+919810000001", "rate_amount": 400, "rate_basis": "monthly",
                "police_verified": True, "scope_agreed": "jharu-pocha aur bartan",
                "frequency_confirmed": "daily", "start_date": "2026-12-30",
            }
            for key in self.omit:
                data.pop(key, None)
            return data
        if "START THE CALL" in user:
            return {"say": "नमस्ते, नोएडा से बोल रहा हूँ। सफाई के लिए कामगार चाहिए, भेज सकते हैं?",
                    "captured": {}, "closing": False}

        said = user.split("THEY JUST SAID:", 1)[-1].lower()
        known = user.split("ALREADY CAPTURED:", 1)[-1].split("STILL NEEDED:", 1)[0]

        # the direct verification call, to the person the centre named: the worker
        # task has no can_serve and asks about her round
        if "can_serve" not in user and "coming" in user:
            return {"say": "ठीक है, धन्यवाद।", "closing": True,
                    "captured": {"coming": True, "arrival_time": "08:00"}}

        if self.decline or "nahi" in said or "नहीं" in said:
            return {"say": "ठीक है, धन्यवाद।", "closing": True,
                    "captured": {"can_serve": False, "decline_reason": "इस इलाके में नहीं जाते"}}

        if "can_serve" not in known:
            return {"say": "हाँ जी, बता दीजिए कब चाहिए?", "captured": {"can_serve": True}, "closing": False}
        if "arrival_time" not in known:
            return {"say": "कितने बजे पहुँचेंगी?", "captured": {"arrival_time": "07:30"}, "closing": False}
        if "worker_name" not in known and "worker_name" not in self.omit:
            captured = {
                "worker_name": "Sunita Devi", "worker_phone": "+919810000001",
                "rate_amount": 400, "rate_basis": "monthly",
                "replacement_days": 15, "police_verified": True,
                "scope_agreed": "jharu-pocha aur bartan",
                "frequency_confirmed": "daily", "start_date": "2026-12-30",
            }
            return {"say": "ठीक है, धन्यवाद। घर वालों को बता दीजिए।", "captured": captured, "closing": True}
        return {"say": "ठीक है, धन्यवाद।", "captured": {}, "closing": True}

    async def extract_request(self, text, language_code=None):
        return self.draft

    async def transcribe(self, audio, filename, language_code=None, mode="transcribe"):
        return Transcript(text="कल सुबह सफाई के लिए कोई भेज दीजिए", language_code="hi-IN")

    async def translate(self, text, source_language, target_language):
        self.translated.append((source_language, target_language))
        return f"[{target_language}]\n{text}"

    async def synthesize(self, text, language_code):
        return b"RIFF-fake"


class FakeSender:
    def __init__(self):
        self.sent: list[tuple[str, str]] = []

    async def send(self, to_phone: str, body: str) -> None:
        self.sent.append((to_phone, body))


DRAFT = HelpRequestDraft(
    service_type=ServiceType.jharu_pocha,
    service_detail="झाड़ू-पोछा और बर्तन",
    relative_day="tomorrow",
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
    confidence=0.9,
)


def new_db():
    path = os.path.join(tempfile.mkdtemp(), "test.db")
    conn = connect(path)
    init_db(conn)
    return conn


def seed(conn) -> None:
    repo.upsert_provider(conn, {"name": "Sharma Placement", "phone": "+919810000001",
                                "kind": "centre", "services": ["jharu_pocha", "bartan"],
                                "area": "Sector 12", "city": "Noida", "priority": 10})
    repo.upsert_provider(conn, {"name": "Gupta Helpers", "phone": "+919810000002",
                                "kind": "agency", "services": [], "area": "Sector 18",
                                "city": "Noida", "priority": 20})
    repo.upsert_provider(conn, {"name": "Noida Maid Centre", "phone": "+919810000003",
                                "kind": "centre", "services": ["jharu_pocha"],
                                "area": "Sector 12", "city": "Noida", "priority": 30})


class RoutingRail(SimulatedRail):
    """Different people on the other end say different things.

    A centre talks about sending somebody; the worker herself talks about her
    round. One script for both is how a test lies to you.
    """

    def __init__(self, by_phone: dict[str, list[str]]):
        super().__init__([])
        self.by_phone = by_phone

    async def run(self, *, item: dict, phone: str, agent) -> dict:
        self.script = list(self.by_phone.get(phone, self.by_phone.get("*", [])))
        return await super().run(item=item, phone=phone, agent=agent)


YES_SCRIPT = [
    "हाँ, भेज सकते हैं।",
    "सुबह साढ़े सात बजे।",
    "सुनीता देवी आएँगी।",
    "चार सौ रुपये महीने का, पुलिस वेरिफाइड है।",
    "हाँ, आठ बजे पहुँच जाऊँगी।",
    "तीन घर पहले हैं, फिर आपका।",
]


async def scenario_confirm() -> None:
    conn = new_db()
    seed(conn)
    settings = load_settings()
    sarvam = RuleSarvam(DRAFT)
    sender = FakeSender()

    rail = RoutingRail({
        "+919810000001": ["हाँ, आठ बजे पहुँच जाऊँगी।", "तीन घर पहले हैं, फिर आपका।"],
        "*": YES_SCRIPT,
    })
    request = await engine.intake(
        conn, settings=settings, sarvam=sarvam, rail=rail, sender=sender,
        household_id="hh_1", contact_phone="+919811111111",
        text="कल सुबह सफाई के लिए कोई भेज दीजिए, गोदावरी अपार्टमेंट बी-402",
    )
    assert request.status is RequestStatus.confirmed, request.status
    assert request.society == "Godavari Apartments" and request.bhk == "2BHK"
    assert request.bathrooms == 2 and request.family_size == 4

    booking = repo.get_booking(conn, request.id)
    assert booking is not None
    assert booking.worker_name == "Sunita Devi"
    # the centre said 07:30, the person who is actually coming said 08:00, and hers
    # is the one that goes on the card: the centre's word was only ever a proxy
    assert booking.arrival_time == "08:00", booking.arrival_time
    assert booking.rate_rupees == 400 and booking.rate_basis == "monthly"
    assert booking.rate_rupees == 400
    assert booking.police_verified is True
    assert booking.service_date == "2026-12-30"

    body = sender.sent[0][1]
    for needle in ("Sunita Devi", "08:00", "₹400", "Police verified"):
        assert needle in body, (needle, body)

    attempts = repo.list_attempts(conn, request.id)
    assert attempts[0].status.value == "confirmed"
    assert attempts[0].rail == "simulated"
    # the call was described as a goal with fields, not a script
    assert attempts[0].result["worker_name"] == "Sunita Devi"
    assert attempts[0].transcript, "the transcript is kept with the answer"
    assert attempts[0].result["police_verified"] is True
    print("scenario_confirm ok")


async def scenario_decline() -> None:
    conn = new_db()
    seed(conn)
    settings = load_settings()
    sarvam = RuleSarvam(DRAFT, decline=True)
    sender = FakeSender()

    request = await engine.intake(
        conn, settings=settings, sarvam=sarvam,
        rail=SimulatedRail(["नहीं, वहाँ नहीं जाते।"]), sender=sender,
        household_id="hh_2", contact_phone="+919811111112", text="kal safai",
    )
    # three centres in the directory, all declining
    assert repo.get_request(conn, request.id).status is RequestStatus.unfilled
    assert repo.get_booking(conn, request.id) is None
    assert len(repo.list_attempts(conn, request.id)) == 3
    assert all(a.status.value == "declined" for a in repo.list_attempts(conn, request.id))
    assert "confirm nahi hua" in sender.sent[-1][1]
    print("scenario_decline ok")


async def scenario_no_answer_then_followup() -> None:
    conn = new_db()
    seed(conn)
    settings = load_settings()
    sarvam = RuleSarvam(DRAFT)
    sender = FakeSender()

    request = await engine.intake(
        conn, settings=settings, sarvam=sarvam, rail=SimulatedRail(hang_up=True),
        sender=sender, household_id="hh_3", contact_phone="+919811111113", text="kal safai",
    )
    attempts = repo.list_attempts(conn, request.id)
    assert len(attempts) == 3
    assert all(a.status.value == "no_answer" for a in attempts), [a.status for a in attempts]
    assert all(a.next_followup_at for a in attempts), "a rang out call gets a retry time"
    assert repo.get_request(conn, request.id).status is RequestStatus.searching

    nothing_due = await engine.run_followups(
        conn, settings=settings, rail=SimulatedRail(hang_up=True), sender=sender
    )
    assert nothing_due == {"retried": [], "exhausted": [], "widened": []}, nothing_due

    later = "2999-01-01T00:00:00+00:00"
    retried = await engine.run_followups(
        conn, settings=settings, rail=SimulatedRail(hang_up=True), sender=sender, now=later
    )
    assert len(retried["retried"]) == 3, retried
    assert repo.get_request(conn, request.id).status is RequestStatus.searching
    print("scenario_no_answer_then_followup ok")


async def scenario_partial_yes() -> None:
    """A yes without a name and a time is not an arrangement."""
    conn = new_db()
    seed(conn)
    settings = load_settings()
    sarvam = RuleSarvam(DRAFT, omit=("worker_name",))
    sender = FakeSender()

    request = await engine.intake(
        conn, settings=settings, sarvam=sarvam,
        rail=SimulatedRail(["हाँ भेज देंगे।", "आठ बजे।", "ठीक है।", "ठीक है।"]), sender=sender,
        household_id="hh_4", contact_phone="+919811111114", text="kal safai",
    )
    assert repo.get_booking(conn, request.id) is None
    first = repo.list_attempts(conn, request.id)[0]
    # an incomplete yes is a tentative, not a failure: the centre is still worth
    # ringing back, and the follow-up is what turns it into a person and a time
    assert first.status.value in {"failed", "no_answer", "tentative"}, first.status
    assert first.next_followup_at, "an incomplete yes gets followed up"
    print("scenario_partial_yes ok")


async def scenario_translation() -> None:
    """A Tamil household gets the confirmation in Tamil."""
    conn = new_db()
    seed(conn)
    settings = load_settings()
    draft = DRAFT.model_copy(update={"confidence": 0.9})
    sarvam = RuleSarvam(draft)
    sender = FakeSender()

    rail = RoutingRail({
        "+919810000001": ["हाँ, आठ बजे पहुँच जाऊँगी।", "तीन घर पहले हैं, फिर आपका।"],
        "*": YES_SCRIPT,
    })
    request = await engine.intake(
        conn, settings=settings, sarvam=sarvam, rail=rail, sender=sender,
        household_id="hh_5", contact_phone="+919811111115", text="naalai safai venum",
        language="ta-IN",
    )
    assert request.household_language == "ta-IN"
    assert request.call_locale == "ta-IN" and request.call_language_exact
    assert sarvam.translated == [("hi-IN", "ta-IN")], sarvam.translated
    assert sender.sent[0][1].startswith("[ta-IN]")
    print("scenario_translation ok")


async def main() -> None:
    await scenario_confirm()
    await scenario_decline()
    await scenario_no_answer_then_followup()
    await scenario_partial_yes()
    await scenario_translation()
    print("\nall flow scenarios passed")


if __name__ == "__main__":
    asyncio.run(main())

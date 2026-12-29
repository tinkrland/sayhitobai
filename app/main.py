"""HTTP surface for sayhitobai.

  household  - POST /v1/requests (text) and /v1/requests/voice (audio)
  centres    - the call rail runs elsewhere; this service hands it a goal
  replies    - POST /v1/webhooks/photon (what the household texts back)
  operations - providers, call plan preview, follow-up tick, outbox
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import sqlite3
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel

from . import repository as repo
from .calling.agent import GoalCallAgent
from .calling.plan import build_task
from .calling.rail import CallRail, HttpRail, NullRail, SimulatedRail
from .config import Settings, load_settings
from .coordination import shifts as shift_ops
from .care import policy as care_policy
from .docket import coverage as coverage_ops
from .docket import planner as docket_planner
from .docket import scheduler as docket_scheduler
from .db import connect, init_db
from . import household_surface as home
from .languages import SARVAM_LANGUAGES, call_language, language_name, normalize_household_language
from .models import RequestStatus
from .orchestration import engine
from .services.photon import PhotonSender, intent_of, parse_inbound
from .services.sarvam import SarvamClient, SarvamError


class ProviderIn(BaseModel):
    id: str | None = None
    name: str
    phone: str
    kind: str = "centre"
    services: list[str] = []
    languages: list[str] = []
    area: str = ""
    city: str = ""
    active: bool = True
    priority: int = 100


class NumberIn(BaseModel):
    e164: str
    forward_to: str = ""
    provider_ref: str = ""


class ForwardIn(BaseModel):
    forward_to: str
    mode: str = "always"


class TransferIn(BaseModel):
    note: str = ""


class PolicyIn(BaseModel):
    card_to_role: str | None = None
    decisions_to_role: str | None = None
    quiet_start: str | None = None
    quiet_end: str | None = None


class CalendarIn(BaseModel):
    starts_at: str
    ends_at: str
    summary: str = ""
    location: str = ""
    description: str = ""


class DisputeIn(BaseModel):
    kind: str
    raised_by: str
    detail: str = ""
    agreed_amount: float | None = None
    claimed_amount: float | None = None
    request_id: str = ""
    shift_id: str = ""


class ResolveIn(BaseModel):
    resolution: str


class ContactIn(BaseModel):
    role: str
    name: str
    phone: str
    language: str = "hi-IN"
    timezone: str = "Asia/Kolkata"
    wake_start: str = "07:30"
    wake_end: str = "08:00"
    voice_note: bool = True


class WorkerIn(BaseModel):
    name: str
    phone: str
    kind: str = "regular"
    language: str = ""
    notes: str = ""
    priority: int = 100


class HouseholdIn(BaseModel):
    id: str | None = None
    name: str
    address: str = ""
    short_address: str = ""
    area: str = ""
    city: str = ""
    timezone: str = "Asia/Kolkata"
    language: str = "hi-IN"
    region: str = ""
    agency_fallback: str = "ask"
    contacts: list[ContactIn] = []
    workers: list[WorkerIn] = []


class DocketIn(BaseModel):
    id: str | None = None
    mode: str = "task"
    service: str = "bartan"
    worker_name: str = ""
    worker_phone: str = ""
    worker_role: str = ""
    days: list[int] = []
    start_clock: str = "07:00"
    end_clock: str = ""
    duration_hours: float = 1.5
    after_service: str = ""
    anchors: list[dict] = []
    rest_included: bool = False
    rest_clock: str = ""
    rest_hours: float = 0.0
    lunch_at_house: bool = False
    awake_watch: bool = False
    region: str = ""
    scope: str = ""
    scope_includes: list[str] = []
    scope_excludes: list[str] = []
    heavy_days: dict = {}
    language: str = ""
    active: bool = True


class CoverageRuleIn(BaseModel):
    when_service: str
    then_service: str
    scope_add: list[str] = []
    scope_remove: list[str] = []
    note: str = ""


class LeaveIn(BaseModel):
    worker_name: str = ""
    worker_phone: str = ""
    service: str = ""
    start_date: str
    end_date: str | None = None
    reason: str = ""
    source: str = "child"
    apply_now: bool = True


class ShiftIn(BaseModel):
    household_id: str
    request_id: str | None = None
    service_date: str | None = None
    arrival_clock: str | None = None
    duration_hours: float | None = None
    scope: str | None = None
    worker_name: str | None = None
    worker_phone: str | None = None
    reference_name: str | None = None
    notes: str | None = None


class DelayIn(BaseModel):
    text: str


class RequestIn(BaseModel):
    household_id: str
    contact_phone: str
    text: str | None = None
    language: str | None = None
    dispatch: bool = True


def build_rail(settings: Settings) -> CallRail:
    """Simulated when nothing is configured, so a fresh checkout still works."""
    if settings.rail_url:
        return HttpRail(settings.rail_url, settings.rail_token)
    if settings.rail_name == "none":
        return NullRail()
    return SimulatedRail()


def create_app(
    settings: Settings | None = None,
    rail: CallRail | None = None,
    sarvam=None,
    sender=None,
) -> FastAPI:
    """The app, with every outside world injectable so tests can run offline."""
    settings = settings or load_settings()
    app = FastAPI(title="sayhitobai", version="0.3.0")
    conn = connect(settings.db_path)
    init_db(conn)

    sarvam = sarvam or SarvamClient(settings)
    call_rail = rail or build_rail(settings)
    sender = sender or PhotonSender(settings.photon_bridge_url, settings.photon_token)

    app.state.settings = settings
    app.state.conn = conn
    app.state.sarvam = sarvam
    app.state.rail = call_rail
    app.state.sender = sender

    async def followup_loop() -> None:
        interval = int(os.getenv("SAYHITOBAI_FOLLOWUP_INTERVAL_SEC", "300"))
        while True:
            await asyncio.sleep(interval)
            with contextlib.suppress(Exception):
                await engine.run_followups(
                    conn, settings=settings, rail=call_rail, sarvam=sarvam, sender=sender
                )

    @app.on_event("startup")
    async def _startup() -> None:
        if settings.followups_enabled:
            app.state.followup_task = asyncio.create_task(followup_loop())

    @app.on_event("shutdown")
    async def _shutdown() -> None:
        task = getattr(app.state, "followup_task", None)
        if task:
            task.cancel()
        with contextlib.suppress(Exception):
            await sarvam.http.aclose()
        conn.close()

    # -- health and capability --------------------------------------------
    @app.get("/health")
    async def health() -> dict:
        return {
            "ok": True,
            "env": settings.env,
            "rail": call_rail.name,
            "photon_bridge": settings.photon_bridge_url,
            "sarvam_key_present": bool(settings.sarvam_api_key),
        }

    @app.get("/v1/languages")
    async def languages() -> dict:
        out = {}
        for code, name in SARVAM_LANGUAGES.items():
            call = call_language(code)
            out[code] = {
                "name": name,
                "call_locale": call.locale,
                "call_spoken_language": call.spoken_name,
                "exact_match": call.exact,
                "note": call.note,
            }
        return out

    # -- household intake --------------------------------------------------
    @app.post("/v1/requests", status_code=201)
    async def create_request(payload: RequestIn) -> dict:
        try:
            request = await engine.intake(
                conn, settings=settings, sarvam=sarvam, rail=call_rail, sender=sender,
                household_id=payload.household_id, contact_phone=payload.contact_phone,
                text=payload.text, language=payload.language, dispatch=payload.dispatch,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except SarvamError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        return request_payload(conn, request.id)

    @app.post("/v1/requests/voice", status_code=201)
    async def create_request_from_voice(
        household_id: str = Form(...),
        contact_phone: str = Form(...),
        language: str | None = Form(None),
        dispatch: bool = Form(True),
        file: UploadFile = File(...),
    ) -> dict:
        audio = await file.read()
        if not audio:
            raise HTTPException(status_code=400, detail="empty audio file")
        try:
            request = await engine.intake(
                conn, settings=settings, sarvam=sarvam, rail=call_rail, sender=sender,
                household_id=household_id, contact_phone=contact_phone, audio=audio,
                filename=file.filename or "voice-note.wav", language=language, dispatch=dispatch,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except SarvamError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        return request_payload(conn, request.id)

    # -- inspection and control -------------------------------------------
    @app.get("/v1/requests/{request_id}")
    async def get_request(request_id: str) -> dict:
        return request_payload(conn, request_id)

    @app.get("/v1/requests/{request_id}/call-plan")
    async def call_plan(request_id: str) -> dict:
        """What we would say and what we need back, for the next centre. No call is made."""
        request = repo.get_request(conn, request_id)
        if request is None:
            raise HTTPException(status_code=404, detail="unknown request")
        candidates = engine._rank_providers(conn, request, set())
        if not candidates:
            raise HTTPException(status_code=409, detail="no centre in the directory matches this request")
        provider = candidates[0]
        language = call_language(request.household_language)
        agent = GoalCallAgent(request=request, provider=provider, language=language, sarvam=None)
        return {
            "centre": provider.model_dump(),
            "goal": agent.item["goal"],
            "success": agent.item["success"],
            "notes": agent.item["notes"],
            "must_collect": agent.item["must_collect"],
            "opening_line": agent.greeting(),
            "language": {"locale": language.locale, "spoken": language.spoken_name},
            "from_number": home.caller_id_for(conn, request.household_id),
        }

    @app.post("/v1/requests/{request_id}/dispatch")
    async def dispatch(request_id: str, limit: int | None = None) -> dict:
        attempts = await engine.dispatch_round(
            conn, request_id, settings=settings, rail=call_rail, sarvam=sarvam,
            sender=sender, limit=limit,
        )
        return {"request": request_payload(conn, request_id),
                "attempts": [a.model_dump() for a in attempts]}

    @app.post("/v1/requests/{request_id}/cancel")
    async def cancel(request_id: str) -> dict:
        request = repo.get_request(conn, request_id)
        if request is None:
            raise HTTPException(status_code=404, detail="unknown request")
        for attempt in repo.list_attempts(conn, request_id):
            if attempt.status.value in {"queued", "calling"}:
                repo.update_attempt(conn, attempt.id, status="cancelled", next_followup_at=None)
        repo.set_request_status(conn, request_id, RequestStatus.cancelled)
        return request_payload(conn, request_id)

    @app.post("/v1/requests/{request_id}/voice-note")
    async def voice_note(request_id: str) -> Response:
        """Read the arrangement back to the household in their own language."""
        request = repo.get_request(conn, request_id)
        if request is None:
            raise HTTPException(status_code=404, detail="unknown request")
        messages = repo.list_outbox(conn, request_id)
        if not messages:
            raise HTTPException(status_code=409, detail="nothing has been sent yet")
        try:
            audio = await sarvam.synthesize(messages[-1].body, request.household_language)
        except SarvamError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        return Response(content=audio, media_type="audio/wav")

    # -- what the household texts back ------------------------------------
    @app.post("/v1/webhooks/photon")
    async def photon_webhook(request: Request) -> dict:
        event = await request.json()
        inbound = parse_inbound(event)
        if inbound is None:
            return {"ok": True, "ignored": "not a text message"}

        intent = intent_of(inbound["text"])
        shift = _find_live_shift(conn, inbound["from"])
        if shift is not None:
            household = repo.get_household(conn, shift.household_id)
            if intent == "arrived_yes":
                repo.update_shift(conn, shift.id, status="done")
                repo.add_shift_event(conn, shift.id, "parent_confirmed_arrival", {"said": inbound["text"]})
                return {"ok": True, "shift_id": shift.id, "intent": intent}
            if intent == "arrived_no":
                repo.add_shift_event(conn, shift.id, "parent_says_nobody_came", {"said": inbound["text"]})
                await shift_ops.cascade(
                    conn, shift, household,
                    rail_for=lambda phone, kind: call_rail, sarvam=sarvam, sender=sender,
                    reason="parent said nobody came",
                )
                return {"ok": True, "shift_id": shift.id, "intent": intent}
            if intent == "cancel":
                repo.update_shift(conn, shift.id, status="cancelled")
                repo.add_shift_event(conn, shift.id, "parent_cancelled", {"said": inbound["text"]})
                return {"ok": True, "shift_id": shift.id, "intent": intent}
            if intent == "reschedule":
                repo.add_shift_event(conn, shift.id, "parent_asked_to_reschedule", {"said": inbound["text"]})
                return {"ok": True, "shift_id": shift.id, "intent": intent}

        match = _find_open_request(conn, inbound["from"])
        if match is None:
            return {"ok": True, "ignored": "no open request for this number"}

        if intent == "cancel":
            repo.set_request_status(conn, match.id, RequestStatus.cancelled)
            await _reply(conn, match, sender, "Theek hai, cancel kar diya. Kuch aur chahiye to bata dijiye.")
        elif intent == "reschedule":
            await _reply(conn, match, sender, "Samajh gaye. Kaunsa din aur time theek rahega? Bata dijiye, hum dobara try karenge.")
        return {"ok": True, "request_id": match.id, "intent": intent}

    # -- households, the two people, and the bench ------------------------
    @app.post("/v1/households", status_code=201)
    async def upsert_household(payload: HouseholdIn) -> dict:
        household = repo.upsert_household(conn, payload.model_dump(exclude={"contacts", "workers"}))
        for contact in payload.contacts:
            repo.upsert_contact(conn, {"household_id": household.id, **contact.model_dump()})
        for worker in payload.workers:
            repo.upsert_household_worker(conn, {"household_id": household.id, **worker.model_dump()})
        return household_payload(conn, household.id)

    @app.get("/v1/households/{household_id}")
    async def get_household(household_id: str) -> dict:
        return household_payload(conn, household_id)

    # -- the docket: rhythm, dependencies, leave, the ledger ---------------
    @app.post("/v1/households/{household_id}/dockets", status_code=201)
    async def upsert_docket(household_id: str, payload: DocketIn) -> dict:
        household = repo.get_household(conn, household_id)
        if household is None:
            raise HTTPException(status_code=404, detail="unknown household")
        values = payload.model_dump()
        applied: dict = {}
        if values.get("mode") == "care":
            # Where nothing was said about lunch and rest, the region answers.
            if not values.get("rest_included") and not values.get("awake_watch"):
                defaults = care_policy.regional_default(values.get("region") or household.region)
                if defaults:
                    values.update(defaults)
                    applied = defaults
            problems = care_policy.problems_for(values)
            if problems:
                raise HTTPException(status_code=422, detail={"problems": problems})
        docket = repo.upsert_docket(conn, {"household_id": household_id, **values})
        return {**docket.model_dump(), "regional_default_applied": applied}

    @app.get("/v1/households/{household_id}/dockets")
    async def list_dockets(household_id: str) -> dict:
        return {"dockets": [d.model_dump() for d in repo.list_dockets(conn, household_id, active_only=False)]}

    @app.post("/v1/households/{household_id}/coverage-rules", status_code=201)
    async def upsert_rule(household_id: str, payload: CoverageRuleIn) -> dict:
        rule = repo.upsert_coverage_rule(conn, {"household_id": household_id, **payload.model_dump()})
        return rule.model_dump()

    @app.get("/v1/households/{household_id}/coverage-rules")
    async def list_rules(household_id: str) -> dict:
        return {"rules": [r.model_dump() for r in repo.list_coverage_rules(conn, household_id)]}

    @app.post("/v1/households/{household_id}/leaves", status_code=201)
    async def record_leave(household_id: str, payload: LeaveIn) -> dict:
        household = repo.get_household(conn, household_id)
        if household is None:
            raise HTTPException(status_code=404, detail="unknown household")
        leave = repo.add_leave(conn, {
            "household_id": household_id,
            **payload.model_dump(exclude={"apply_now"}),
        })
        if not payload.apply_now:
            return {"leave": leave.model_dump(), "report": None}
        report = await coverage_ops.apply_leave(
            conn, household, leave, rail_for=lambda phone, kind: call_rail,
            sarvam=sarvam, sender=sender, settings=settings,
        )
        return {"leave": leave.model_dump(), "report": report}

    @app.get("/v1/households/{household_id}/care")
    async def care_view(household_id: str) -> dict:
        """v2 on its own page: the long shifts, their anchors and their terms."""
        household = repo.get_household(conn, household_id)
        if household is None:
            raise HTTPException(status_code=404, detail="unknown household")
        shifts = [s for s in repo.list_household_shifts(conn, household_id)
                  if (s.mode or "task") == "care"]
        return {
            "household_region": household.region,
            "dockets": [d.model_dump() for d in repo.list_dockets(conn, household_id)
                        if (d.mode or "task") == "care"],
            "shifts": [
                {**s.model_dump(), "terms": care_policy.terms(s)} for s in shifts
            ],
        }

    @app.get("/v1/households/{household_id}/week")
    async def week(household_id: str) -> dict:
        household = repo.get_household(conn, household_id)
        if household is None:
            raise HTTPException(status_code=404, detail="unknown household")
        return {"plan": docket_planner.week_ahead(conn, household)}

    @app.get("/v1/households/{household_id}/today")
    async def today(household_id: str) -> dict:
        household = repo.get_household(conn, household_id)
        if household is None:
            raise HTTPException(status_code=404, detail="unknown household")
        stamp = datetime.now(shift_ops.notify.tz(household.timezone)).date().isoformat()
        shifts = repo.list_shifts_on(conn, household_id, stamp)
        return {"date": stamp, "shifts": [shift_payload(conn, s.id) for s in shifts]}

    @app.get("/v1/households/{household_id}/ledger")
    async def ledger(household_id: str) -> dict:
        coverages = repo.list_coverages(conn, household_id)
        owed = {}
        for coverage in coverages:
            if coverage.owed_back_to and not coverage.paid:
                owed[coverage.owed_back_to] = owed.get(coverage.owed_back_to, 0) + 1
        return {
            "coverages": [c.model_dump() for c in coverages],
            "favours_owed": owed,
        }

    # -- the morning: shifts ----------------------------------------------
    def rail_for(phone: str, kind: str) -> CallRail:
        return call_rail

    @app.post("/v1/shifts", status_code=201)
    async def create_shift(payload: ShiftIn) -> dict:
        household = repo.get_household(conn, payload.household_id)
        if household is None:
            raise HTTPException(status_code=404, detail="unknown household")
        booking = _booking_for(conn, payload)
        if booking is None:
            raise HTTPException(status_code=400, detail="a booking or explicit shift details are required")
        shift = await shift_ops.create_shift(
            conn, booking=booking, household=household, rail_for=rail_for,
            sarvam=sarvam, sender=sender, settings=settings, request_id=payload.request_id,
        )
        return shift_payload(conn, shift.id)

    @app.get("/v1/shifts/{shift_id}")
    async def get_shift(shift_id: str) -> dict:
        return shift_payload(conn, shift_id)

    @app.post("/v1/shifts/{shift_id}/pulse")
    async def pulse_now(shift_id: str) -> dict:
        shift = repo.get_shift(conn, shift_id)
        if shift is None:
            raise HTTPException(status_code=404, detail="unknown shift")
        household = repo.get_household(conn, shift.household_id)
        await shift_ops.pulse(conn, shift, household, rail_for=rail_for, sarvam=sarvam, sender=sender)
        return shift_payload(conn, shift_id)

    @app.post("/v1/shifts/{shift_id}/delay")
    async def record_delay(shift_id: str, payload: DelayIn) -> dict:
        shift = repo.get_shift(conn, shift_id)
        if shift is None:
            raise HTTPException(status_code=404, detail="unknown shift")
        household = repo.get_household(conn, shift.household_id)
        shift, needs_press = await shift_ops.apply_delay(
            conn, shift, household, payload.text, sender=sender
        )
        return {"shift": shift_payload(conn, shift_id), "needs_press": needs_press}

    # -- provider directory ------------------------------------------------
    @app.get("/v1/providers")
    async def list_providers() -> list[dict]:
        return [p.model_dump() for p in repo.list_providers(conn, active_only=False)]

    @app.post("/v1/providers", status_code=201)
    async def upsert_provider(payload: ProviderIn) -> dict:
        return repo.upsert_provider(conn, payload.model_dump()).model_dump()

    # -- operations --------------------------------------------------------
    @app.post("/v1/admin/followups/tick")
    async def followup_tick() -> dict:
        return await engine.run_followups(
            conn, settings=settings, rail=call_rail, sarvam=sarvam, sender=sender
        )

    @app.post("/v1/admin/tick")
    async def morning_tick() -> dict:
        """Everything due right now: the docket, any leave, then the morning."""
        return await docket_scheduler.tick(
            conn, rail_for=lambda phone, kind: call_rail, sarvam=sarvam,
            sender=sender, settings=settings,
        )

    @app.get("/v1/outbox")
    async def outbox(request_id: str) -> list[dict]:
        return [m.model_dump() for m in repo.list_outbox(conn, request_id)]


    # -- the number the household keeps ------------------------------------
    @app.post("/v1/households/{household_id}/number", status_code=201)
    async def provision_household_number(household_id: str, payload: NumberIn) -> dict:
        try:
            number = home.provision_number(
                conn, household_id, payload.e164,
                forward_to=payload.forward_to, provider_ref=payload.provider_ref,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"number": number, "turnkey": True, "note": "the household owns this number and may take it with them"}

    @app.get("/v1/households/{household_id}/number")
    async def get_household_number(household_id: str) -> dict:
        number = repo.get_household_number(conn, household_id)
        if number is None:
            raise HTTPException(status_code=404, detail="no number provisioned for this household")
        return {"number": number, "recent_calls": repo.list_call_events(conn, household_id, limit=10)}

    @app.post("/v1/numbers/{number_id}/forward")
    async def set_number_forwarding(number_id: str, payload: ForwardIn) -> dict:
        try:
            number = home.set_forwarding(conn, number_id, payload.forward_to, payload.mode)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if number is None:
            raise HTTPException(status_code=404, detail="unknown number")
        return {"number": number}

    @app.post("/v1/numbers/{number_id}/transfer")
    async def transfer_number(number_id: str, payload: TransferIn) -> dict:
        number = home.transfer_number(conn, number_id, note=payload.note)
        if number is None:
            raise HTTPException(status_code=404, detail="unknown number")
        return {"number": number, "note": "the number stays with the household"}

    @app.post("/v1/webhooks/heyphony/cdr")
    async def heyphony_cdr(payload: dict) -> dict:
        try:
            return home.ingest_cdr(conn, payload)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    # -- who is told what --------------------------------------------------
    @app.get("/v1/households/{household_id}/notify-policy")
    async def get_notify_policy(household_id: str) -> dict:
        return {"policy": home.policy_for(conn, household_id), "decisions": list(home.DECISION_EVENTS)}

    @app.patch("/v1/households/{household_id}/notify-policy")
    async def patch_notify_policy(household_id: str, payload: PolicyIn) -> dict:
        return {"policy": home.set_policy(conn, household_id, **payload.model_dump(exclude_none=True))}

    # -- the appointment lands where she looks ------------------------------
    @app.post("/v1/requests/{request_id}/calendar", status_code=201)
    async def add_request_calendar(request_id: str, payload: CalendarIn) -> dict:
        request = repo.get_request(conn, request_id)
        if request is None:
            raise HTTPException(status_code=404, detail="unknown request")
        summary = payload.summary or f"{request.service_type} - {request.worker_type or 'worker'}"
        event = home.add_event(
            conn, request.household_id, summary, payload.starts_at, payload.ends_at,
            location=payload.location or f"{request.flat} {request.society} {request.area}".strip(),
            description=payload.description or f"arranged by sayhitobai for {request.needed_date} {request.time_window}",
            request_id=request.id,
        )
        return {"event": event, "ics": home.ics_for([event])}

    @app.get("/v1/households/{household_id}/calendar.ics")
    async def household_calendar(household_id: str) -> Response:
        events = repo.list_calendar_events(conn, household_id)
        return Response(content=home.ics_for(events), media_type="text/calendar")

    # -- a disagreement, recorded ------------------------------------------
    @app.post("/v1/households/{household_id}/disputes", status_code=201)
    async def open_dispute(household_id: str, payload: DisputeIn) -> dict:
        try:
            dispute = home.open_dispute(
                conn, household_id, payload.kind, payload.raised_by,
                detail=payload.detail, agreed_amount=payload.agreed_amount,
                claimed_amount=payload.claimed_amount, request_id=payload.request_id,
                shift_id=payload.shift_id,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"dispute": dispute}

    @app.get("/v1/households/{household_id}/disputes")
    async def list_disputes(household_id: str, status: str | None = None) -> dict:
        return {"disputes": repo.list_disputes(conn, household_id, status=status)}

    @app.post("/v1/disputes/{dispute_id}/resolve")
    async def resolve_dispute(dispute_id: str, payload: ResolveIn) -> dict:
        dispute = home.resolve_dispute(conn, dispute_id, payload.resolution)
        if dispute is None:
            raise HTTPException(status_code=404, detail="unknown dispute")
        return {"dispute": dispute}

    return app


async def _reply(conn: sqlite3.Connection, request, sender, body: str) -> None:
    await engine._queue_and_send(conn, request, body, sender, kind="reply")


def _find_open_request(conn: sqlite3.Connection, from_phone: str):
    normalised = "".join(ch for ch in str(from_phone) if ch.isdigit())[-10:]
    for status in (RequestStatus.searching, RequestStatus.confirmed, RequestStatus.structured):
        for request in repo.list_requests_by_status(conn, status):
            phone = "".join(ch for ch in request.contact_phone if ch.isdigit())[-10:]
            if phone and phone == normalised:
                return request
    return None


def _find_live_shift(conn: sqlite3.Connection, from_phone: str):
    normalised = "".join(ch for ch in str(from_phone) if ch.isdigit())[-10:]
    if not normalised:
        return None
    for shift in repo.list_shifts(conn, statuses=("confirmed", "at_risk", "arrived", "tentative", "replacing")):
        household = repo.get_household(conn, shift.household_id)
        if household is None:
            continue
        for contact in repo.list_contacts(conn, household.id):
            phone = "".join(ch for ch in contact.phone if ch.isdigit())[-10:]
            if phone == normalised:
                return shift
    return None


def _booking_for(conn: sqlite3.Connection, payload: ShiftIn):
    from .models import Booking

    if payload.request_id:
        booking = repo.get_booking(conn, payload.request_id)
        if booking is not None:
            return booking
    if payload.service_date and payload.arrival_clock and payload.worker_name:
        return Booking(
            request_id=payload.request_id or "",
            provider_id="",
            worker_name=payload.worker_name,
            worker_phone=payload.worker_phone or "",
            service_date=payload.service_date,
            arrival_time=payload.arrival_clock,
            duration_hours=payload.duration_hours or 2,
            scope=payload.scope or "",
            reference_name=payload.reference_name or "",
            confirmed_at="",
        )
    return None


def household_payload(conn: sqlite3.Connection, household_id: str) -> dict:
    household = repo.get_household(conn, household_id)
    if household is None:
        raise HTTPException(status_code=404, detail="unknown household")
    return {
        "household": household.model_dump(),
        "contacts": [c.model_dump() for c in repo.list_contacts(conn, household_id)],
        "workers": [w.model_dump() for w in repo.list_household_workers(conn, household_id)],
        "dockets": [d.model_dump() for d in repo.list_dockets(conn, household_id, active_only=False)],
        "coverage_rules": [r.model_dump() for r in repo.list_coverage_rules(conn, household_id)],
        "leaves": [lv.model_dump() for lv in repo.list_leaves(conn, household_id)],
        "shifts": [s.model_dump() for s in repo.list_household_shifts(conn, household_id)],
    }


def shift_payload(conn: sqlite3.Connection, shift_id: str) -> dict:
    shift = repo.get_shift(conn, shift_id)
    if shift is None:
        raise HTTPException(status_code=404, detail="unknown shift")
    return {
        "shift": shift.model_dump(),
        "terms": care_policy.terms(shift) if (shift.mode or "task") == "care" else None,
        "events": repo.list_shift_events(conn, shift_id),
        "messages": [m.model_dump() for m in repo.list_shift_outbox(conn, shift_id)],
    }


def request_payload(conn: sqlite3.Connection, request_id: str) -> dict[str, Any]:
    request = repo.get_request(conn, request_id)
    if request is None:
        raise HTTPException(status_code=404, detail="unknown request")
    booking = repo.get_booking(conn, request_id)
    return {
        "request": request.model_dump(),
        "call_language": {
            "locale": request.call_locale,
            "exact_match": request.call_language_exact,
            "note": request.call_language_note,
            "household_language_name": language_name(request.household_language),
        },
        "attempts": [a.model_dump() for a in repo.list_attempts(conn, request_id)],
        "booking": booking.model_dump() if booking else None,
        "messages": [m.model_dump() for m in repo.list_outbox(conn, request_id)],
    }


app = create_app()


__all__ = ["app", "create_app", "request_payload", "normalize_household_language", "build_task"]

"""The coordination loop: intake -> call the centres -> confirm -> tell the household.

The loop no longer knows or cares how a call is made. It hands a task and a
number to a rail, gets back a schema-validated envelope, and acts on it. That is
what makes "our own calls" and "somebody else's calls" the same problem here.
"""

from __future__ import annotations

import asyncio
import hashlib
import sqlite3
from datetime import datetime, timedelta, timezone

from .. import repository as repo
from ..calling.agent import GoalCallAgent
from ..coordination import social
from ..coordination.commitment import assess as assess_commitment
from ..calling.rail import CallRail
from ..calling.requirements import CentreAnswer
from ..config import Settings
from ..db import utcnow
from ..languages import call_language, normalize_household_language
from ..models import (
    OPEN_ATTEMPT_STATUSES,
    AttemptStatus,
    Booking,
    CallAttempt,
    HelpRequest,
    Provider,
    RequestStatus,
)
from ..services.photon import render_confirmation, render_unfilled
from ..services.sarvam import SarvamClient

NO_ANSWER_OUTCOMES = {"no_answer", "busy", "voicemail"}


# --------------------------------------------------------------------------
# intake
# --------------------------------------------------------------------------


async def intake(
    conn: sqlite3.Connection,
    *,
    settings: Settings,
    sarvam: SarvamClient,
    rail: CallRail,
    sender,
    household_id: str,
    contact_phone: str,
    text: str | None = None,
    audio: bytes | None = None,
    filename: str = "voice-note.wav",
    language: str | None = None,
    dispatch: bool = True,
) -> HelpRequest:
    """Turn a message or a voice note into a dispatchable job."""
    transcript = (text or "").strip()
    detected_language = language

    if audio is not None:
        result = await sarvam.transcribe(audio, filename, language_code=language)
        transcript = result.text or transcript
        detected_language = detected_language or result.language_code

    if not transcript:
        raise ValueError("nothing to work with: send text or audio")

    household_language = normalize_household_language(detected_language)
    draft = await sarvam.extract_request(transcript, household_language)
    call_lang = call_language(household_language)

    request = repo.insert_request(
        conn,
        {
            "household_id": household_id,
            "contact_phone": contact_phone,
            "household_language": household_language,
            "call_locale": call_lang.locale,
            "call_language_exact": call_lang.exact,
            "call_language_note": call_lang.note,
            "raw_text": text or "",
            "transcript": transcript,
            "service_type": draft.service_type.value,
            "service_detail": draft.service_detail,
            "needed_date": draft.needed_date,
            "time_window": draft.time_window,
            "duration_hours": draft.duration_hours,
            "society": draft.society,
            "flat": draft.flat,
            "area": draft.area,
            "city": draft.city,
            "pincode": draft.pincode,
            "bhk": draft.bhk,
            "bathrooms": draft.bathrooms,
            "family_size": draft.family_size,
            "frequency": draft.frequency,
            "worker_type": draft.worker_type,
            "cooking_pref": draft.cooking_pref,
            "meals": draft.meals,
            "verification_required": draft.verification_required,
            "budget_note": draft.budget_note,
            "notes": draft.notes,
            "confidence": draft.confidence,
            "status": RequestStatus.structured.value,
        },
    )

    if dispatch:
        await dispatch_round(
            conn, request.id, settings=settings, rail=rail, sarvam=sarvam, sender=sender
        )
        request = repo.get_request(conn, request.id)
    return request


# --------------------------------------------------------------------------
# dispatch
# --------------------------------------------------------------------------


def _worker_as_provider(worker) -> Provider:
    """A saved worker, shaped like a provider so the ladder can call her.

    Her id is prefixed so nothing mistakes her for a centre with a bench, and she
    never gets a confirmed/declined count: the household already knows her.
    """
    return Provider(
        id=f"worker_{worker.id}",
        name=worker.name,
        phone=worker.phone,
        kind="worker",
        languages=[worker.language] if worker.language else [],
        priority=worker.priority,
    )


def _rank_providers(
    conn: sqlite3.Connection, request: HelpRequest, exclude: set[str]
) -> list[Provider]:
    # her own bai first, always: she knows the house, the work and the rate, and a
    # centre that says yes still has to go and find someone.
    saved: list[Provider] = []
    if request.household_id:
        for worker in repo.list_household_workers(conn, request.household_id):
            candidate = _worker_as_provider(worker)
            if candidate.id not in exclude:
                saved.append(candidate)

    candidates: list[Provider] = []
    for provider in repo.list_providers(conn, active_only=True):
        if provider.id in exclude:
            continue
        if provider.services and request.service_type.value not in provider.services:
            continue
        if request.city and provider.city and request.city.lower() != provider.city.lower():
            continue
        candidates.append(provider)

    def score(provider: Provider) -> tuple[int, int, int]:
        same_area = 0 if (request.area and provider.area.lower() == request.area.lower()) else 1
        return (provider.priority, same_area, -provider.confirmed_count)

    return saved + sorted(candidates, key=score)


async def dispatch_round(
    conn: sqlite3.Connection,
    request_id: str,
    *,
    settings: Settings,
    rail: CallRail,
    sarvam: SarvamClient | None = None,
    sender=None,
    round_no: int | None = None,
    provider_ids: list[str] | None = None,
    limit: int | None = None,
) -> list[CallAttempt]:
    request = repo.get_request(conn, request_id)
    if request is None:
        raise ValueError(f"unknown request {request_id}")
    if request.status not in {RequestStatus.structured, RequestStatus.searching}:
        return []

    round_no = request.followup_round if round_no is None else round_no
    tried = {a.provider_id for a in repo.list_attempts(conn, request_id)}

    if provider_ids:
        candidates = [p for p in (repo.get_provider(conn, pid) for pid in provider_ids) if p]
    else:
        candidates = _rank_providers(conn, request, tried)[: limit or settings.max_providers_per_round]

    # Mark it searching before anything else, so a request with no matching
    # centre still settles to unfilled and the household hears something.
    repo.set_request_status(conn, request_id, RequestStatus.searching)
    repo.set_followup_round(conn, request_id, round_no)

    if not candidates:
        await _settle_if_done(
            conn, repo.get_request(conn, request_id), settings=settings, sarvam=sarvam, sender=sender
        )
        return []

    semaphore = asyncio.Semaphore(max(1, settings.max_concurrent_calls))

    async def one(provider: Provider) -> CallAttempt:
        async with semaphore:
            prior = sum(1 for a in repo.list_attempts(conn, request_id) if a.provider_id == provider.id)
            return await call_centre(
                conn,
                request,
                provider,
                rail=rail,
                sarvam=sarvam,
                settings=settings,
                sender=sender,
                round_no=round_no,
                attempt_no=prior + 1,
            )

    workers = [p for p in candidates if p.id.startswith("worker_")]
    centres = [p for p in candidates if not p.id.startswith("worker_")]

    made: list[CallAttempt] = []
    # The social order, not the marketplace one: ring the person she already knows,
    # hear her answer, and only then ring the badli who covers for her. Three phones
    # at once would book whoever picks up first, which is not how a house works.
    for worker in workers:
        made.append(await one(worker))
        if repo.get_request(conn, request_id).status is RequestStatus.confirmed:
            return made
    if centres:
        made.extend(await asyncio.gather(*(one(provider) for provider in centres)))

    # Mandatory sub-routine: a centre naming a worker is not a confirmation. The
    # person it named gets one call, herself, before the house hears anything.
    fresh = repo.get_request(conn, request_id)
    booking = repo.get_booking(conn, request_id)
    if fresh is not None and booking is not None and \
            fresh.status is RequestStatus.pending_verification and booking.worker_phone:
        named = Provider(
            id=f"worker_booked_{request_id}",
            name=booking.worker_name,
            phone=booking.worker_phone,
            kind="worker",
            priority=0,
        )
        verified = await call_centre(
            conn, fresh, named, rail=rail, sarvam=sarvam, settings=settings,
            sender=sender, round_no=round_no, attempt_no=1,
        )
        made.append(verified)
        if verified.status is not AttemptStatus.confirmed:
            # the proposal is withdrawn: nobody confirmed it, so it is not an
            # arrangement the house should ever be told about
            repo.delete_booking(conn, request_id)
            repo.set_request_status(conn, request_id, RequestStatus.searching)
    return made


async def call_centre(
    conn: sqlite3.Connection,
    request: HelpRequest,
    provider: Provider,
    *,
    rail: CallRail,
    sarvam: SarvamClient | None,
    settings: Settings,
    sender,
    round_no: int = 0,
    attempt_no: int = 1,
) -> CallAttempt:
    """One call, through whichever rail is configured."""
    idempotency_key = f"sb:{request.id}:{provider.id}:r{round_no}a{attempt_no}"
    attempt = repo.insert_attempt(
        conn,
        {
            "request_id": request.id,
            "provider_id": provider.id,
            "round_no": round_no,
            "attempt_no": attempt_no,
            "idempotency_key": idempotency_key,
            "rail": getattr(rail, "name", "unknown"),
            "status": AttemptStatus.calling.value,
        },
    )

    language = call_language(request.household_language)
    agent = GoalCallAgent(
        request=request, provider=provider, language=language, sarvam=sarvam
    )

    try:
        envelope = await rail.run(item=agent.item, phone=provider.phone, agent=agent)
    except Exception as exc:  # a rail failure is a failed call, not a lost request
        repo.update_attempt(
            conn,
            attempt.id,
            status=AttemptStatus.failed.value,
            error={"code": "call_failed", "message": str(exc)[:300]},
            next_followup_at=_next_followup(attempt, settings),
        )
        return repo.get_attempt(conn, attempt.id)

    return await apply_envelope(
        conn,
        request,
        attempt,
        provider,
        envelope,
        settings=settings,
        sarvam=sarvam,
        sender=sender,
        rail=rail,
    )


# --------------------------------------------------------------------------
# results
# --------------------------------------------------------------------------


async def apply_envelope(
    conn: sqlite3.Connection,
    request: HelpRequest,
    attempt: CallAttempt,
    provider: Provider,
    envelope: dict,
    *,
    settings: Settings,
    sarvam: SarvamClient | None = None,
    sender=None,
    rail: CallRail | None = None,
) -> CallAttempt:
    # Re-read: the copy handed in was taken before this round flipped the
    # request to searching, and acting on a stale status cancels a live call.
    request = repo.get_request(conn, request.id) or request

    result = envelope.get("result") or {}
    transcript = envelope.get("transcript") or []
    error = envelope.get("error")
    outcome = (envelope.get("call_outcome") or "").lower()
    status = envelope.get("result_status")

    repo.update_attempt(conn, attempt.id, result=result, transcript=transcript, error=error)

    live = {RequestStatus.searching, RequestStatus.pending_verification}
    if request.status not in live:
        repo.update_attempt(conn, attempt.id, status=AttemptStatus.cancelled.value)
        return repo.get_attempt(conn, attempt.id)

    answer = CentreAnswer.from_result(result)

    # A worker's own call is bookable on her round, not on a centre's field list:
    # she has no can_serve to give, and asking her who will come would be absurd.
    worker_yes = (
        provider.kind == "worker"
        and bool(result.get("coming"))
        and bool(result.get("arrival_time"))
    )
    if (status == "available" and answer.bookable) or worker_yes:
        # A yes with no clock time is the polite haan. It stays tentative: not
        # booked, and the other centres are left warm instead of cancelled.
        commitment = assess_commitment(
            transcript, default_meridiem=_meridiem(request.time_window)
        )
        if not commitment.is_commitment:
            repo.note_provider_outcome(conn, provider.id, False)
            repo.update_attempt(
                conn,
                attempt.id,
                status=AttemptStatus.tentative.value,
                next_followup_at=_next_followup(attempt, settings),
            )
            await _settle_if_done(
                conn, repo.get_request(conn, request.id), settings=settings,
                sarvam=sarvam, sender=sender,
            )
            return repo.get_attempt(conn, attempt.id)

        await _confirm(
            conn, request, repo.get_attempt(conn, attempt.id), provider, answer,
            settings=settings, sarvam=sarvam, sender=sender, rail=rail,
        )
        return repo.get_attempt(conn, attempt.id)

    # A centre that names a time to ring back, or a roster decided at dawn, has not
    # failed: it has told us when to chase. Neither is written down as a no, and
    # neither is waited on passively.
    read = social.classify(_last_worker_utterance(transcript), from_centre=provider.kind != "worker")
    chase_at = social.chase_delay(read.state, utcnow())
    if chase_at is not None:
        repo.note_provider_outcome(conn, provider.id, False)
        repo.update_attempt(
            conn, attempt.id,
            status=AttemptStatus.tentative.value,
            next_followup_at=chase_at.isoformat(),
            result={**result, "social_state": read.state, "next": "chase"},
        )
        await _settle_if_done(
            conn, repo.get_request(conn, request.id), settings=settings,
            sarvam=sarvam, sender=sender,
        )
        return repo.get_attempt(conn, attempt.id)

    if status == "available" and answer.can_serve:
        # They said yes but we are missing who is coming or when. Not a booking.
        new_status = AttemptStatus.failed
    elif status == "available":
        new_status = AttemptStatus.declined
    elif outcome in NO_ANSWER_OUTCOMES:
        new_status = AttemptStatus.no_answer
    elif error and error.get("code") == "provider_unavailable":
        new_status = AttemptStatus.failed
    else:
        new_status = AttemptStatus.failed

    repo.note_provider_outcome(conn, provider.id, False)
    retry = new_status is not AttemptStatus.declined
    repo.update_attempt(
        conn,
        attempt.id,
        status=new_status.value,
        next_followup_at=_next_followup(attempt, settings) if retry else None,
    )
    await _settle_if_done(
        conn, repo.get_request(conn, request.id), settings=settings, sarvam=sarvam, sender=sender
    )
    return repo.get_attempt(conn, attempt.id)


async def _confirm(
    conn: sqlite3.Connection,
    request: HelpRequest,
    attempt: CallAttempt,
    provider: Provider,
    answer: CentreAnswer,
    *,
    settings: Settings,
    sarvam: SarvamClient | None,
    sender,
    rail: CallRail | None = None,
) -> Booking:
    values = answer.values
    booking = Booking(
        request_id=request.id,
        provider_id=provider.id,
        worker_name=str(values.get("worker_name") or provider.name).strip(),
        worker_phone=str(values.get("worker_phone") or provider.phone).strip(),
        service_date=str(values.get("start_date") or request.needed_date or ""),
        arrival_time=str(values.get("arrival_time") or "").strip(),
        duration_hours=float(values.get("duration_hours") or request.duration_hours),
        scope=str(values.get("scope_agreed") or request.service_detail).strip(),
        frequency=str(values.get("frequency_confirmed") or request.frequency or ""),
        rate_rupees=_as_float(values.get("rate_amount")),
        rate_basis=str(values.get("rate_basis") or ""),
        police_verified=values.get("police_verified")
        if isinstance(values.get("police_verified"), bool)
        else None,
        reference_name=provider.name,
        confirmed_at=utcnow(),
    )
    named_person = bool(str(values.get("worker_name") or "").strip()) and bool(
        str(values.get("worker_phone") or "").strip()
    )
    if not provider.id.startswith("worker_") and not named_person:
        # "kal kisi ko bhej denge" with no name and no number is not a proposal at
        # all: there is nobody to ring, so nothing is written down as arranged.
        repo.set_request_status(conn, request.id, RequestStatus.searching)
        repo.update_attempt(conn, attempt.id, result={
            **(attempt.result or {}), "social_state": "proxy_unverified",
            "next": "extract_direct_number",
        })
        return booking

    previous = repo.get_booking(conn, request.id)
    if provider.id.startswith("worker_booked_") and previous is not None:
        # The direct verification call confirms the arrangement the centre described.
        # Whatever she did not restate stays as it was: her yes is about arriving,
        # not about renegotiating the rate on a six second call.
        booking.reference_name = previous.reference_name or booking.reference_name
        booking.rate_rupees = booking.rate_rupees if booking.rate_rupees is not None else previous.rate_rupees
        booking.rate_basis = booking.rate_basis or previous.rate_basis
        booking.scope = previous.scope or booking.scope
        booking.frequency = previous.frequency or booking.frequency
        booking.service_date = booking.service_date or previous.service_date
        if booking.police_verified is None:
            booking.police_verified = previous.police_verified
    repo.upsert_booking(conn, booking)
    repo.update_attempt(conn, attempt.id, status=AttemptStatus.confirmed.value)

    if not provider.id.startswith("worker_"):
        repo.note_provider_outcome(conn, provider.id, True)

    if not provider.id.startswith("worker_"):
        # A centre saying "kal kisi ko bhej denge" is a promise to go and ask
        # somebody else. The named person has not spoken, so nothing is confirmed
        # and the parent hears nothing: first the mandatory direct verification.
        repo.set_request_status(conn, request.id, RequestStatus.pending_verification)
        repo.update_attempt(conn, attempt.id, result={
            **(attempt.result or {}),
            "social_state": "proxy_unverified",
            "next": "direct_worker_verify",
        })
        # the round does the direct verification once, after the centres have
        # finished: three centres naming the same person must not mean three calls
        return booking


    repo.set_request_status(conn, request.id, RequestStatus.confirmed)

    for other in repo.list_attempts(conn, request.id):
        if other.id == attempt.id or other.status.value not in OPEN_ATTEMPT_STATUSES:
            continue
        repo.update_attempt(conn, other.id, status=AttemptStatus.cancelled.value, next_followup_at=None)

    rendered = render_confirmation(booking, request)
    body = rendered.body
    if request.household_language != "hi-IN":
        body = await _translate_cached(conn, sarvam, body, "hi-IN", request.household_language)

    await _queue_and_send(
        conn, request, body, sender, kind="confirmation"
    )
    return booking


async def _queue_and_send(conn: sqlite3.Connection, request: HelpRequest, body: str, sender, *, kind: str) -> None:
    message = repo.add_outbox(
        conn,
        {
            "request_id": request.id,
            "to_phone": request.contact_phone,
            "channel": "whatsapp",
            "language": request.household_language,
            "body": body,
        },
    )
    if sender is None:
        return
    try:
        await sender.send(request.contact_phone, body)
        repo.mark_outbox_sent(conn, message.id)
    except Exception as exc:  # a failed message must not undo a real booking
        repo.mark_outbox_sent(conn, message.id, error=str(exc)[:300])


async def _settle_if_done(
    conn: sqlite3.Connection,
    request: HelpRequest | None,
    *,
    settings: Settings,
    sarvam: SarvamClient | None = None,
    sender=None,
) -> None:
    if request is None or request.status != RequestStatus.searching:
        return
    attempts = repo.list_attempts(conn, request.id)
    if any(a.status.value in OPEN_ATTEMPT_STATUSES for a in attempts):
        return
    if any(a.next_followup_at for a in attempts):
        return

    untried = _rank_providers(conn, request, {a.provider_id for a in attempts})
    if untried and request.followup_round < settings.max_followup_rounds:
        return

    repo.set_request_status(conn, request.id, RequestStatus.unfilled)
    rendered = render_unfilled(request)
    body = rendered.body
    if request.household_language != "hi-IN":
        body = await _translate_cached(conn, sarvam, body, "hi-IN", request.household_language)
    await _queue_and_send(conn, request, body, sender, kind="unfilled")


def _next_followup(attempt: CallAttempt, settings: Settings) -> str | None:
    if attempt.round_no >= settings.max_followup_rounds:
        return None
    backoff = settings.followup_backoff_minutes
    minutes = backoff[min(attempt.round_no, len(backoff) - 1)] if backoff else 15
    return (datetime.now(timezone.utc) + timedelta(minutes=minutes)).isoformat(timespec="seconds")


async def _translate_cached(
    conn: sqlite3.Connection,
    sarvam: SarvamClient | None,
    text: str,
    source: str,
    target: str,
) -> str:
    if sarvam is None:
        return text
    key = hashlib.sha256(f"{source}>{target}:{text}".encode("utf-8")).hexdigest()
    cached = repo.get_cached_translation(conn, key)
    if cached:
        return cached
    translated = await sarvam.translate(text, source, target)
    repo.cache_translation(conn, key, target, translated)
    return translated


# --------------------------------------------------------------------------
# follow-ups
# --------------------------------------------------------------------------


async def run_followups(
    conn: sqlite3.Connection,
    *,
    settings: Settings,
    rail: CallRail,
    sarvam: SarvamClient | None = None,
    sender=None,
    now: str | None = None,
) -> dict:
    """Re-call the ones that rang out, then widen the pool if we are still stuck."""
    now_iso = now or utcnow()
    retried: list[str] = []
    exhausted: list[str] = []

    for attempt in repo.due_followups(conn, now_iso):
        request = repo.get_request(conn, attempt.request_id)
        if request is None or request.status != RequestStatus.searching:
            repo.update_attempt(conn, attempt.id, next_followup_at=None)
            continue
        if attempt.round_no >= settings.max_followup_rounds:
            repo.update_attempt(conn, attempt.id, next_followup_at=None)
            exhausted.append(attempt.id)
            continue
        provider = repo.get_provider(conn, attempt.provider_id)
        if provider is None or not provider.active:
            repo.update_attempt(conn, attempt.id, next_followup_at=None)
            continue
        prior = sum(
            1 for a in repo.list_attempts(conn, request.id) if a.provider_id == provider.id
        )
        new_attempt = await call_centre(
            conn,
            request,
            provider,
            rail=rail,
            sarvam=sarvam,
            settings=settings,
            sender=sender,
            round_no=attempt.round_no + 1,
            attempt_no=prior + 1,
        )
        repo.update_attempt(conn, attempt.id, next_followup_at=None)
        retried.append(new_attempt.id)

    widened: list[str] = []
    for request in repo.list_requests_by_status(conn, RequestStatus.searching):
        attempts = repo.list_attempts(conn, request.id)
        if any(a.status.value in OPEN_ATTEMPT_STATUSES for a in attempts):
            continue
        if any(a.next_followup_at for a in attempts):
            continue
        untried = _rank_providers(conn, request, {a.provider_id for a in attempts})
        if untried and request.followup_round < settings.max_followup_rounds:
            created = await dispatch_round(
                conn,
                request.id,
                settings=settings,
                rail=rail,
                sarvam=sarvam,
                sender=sender,
                round_no=request.followup_round + 1,
                limit=settings.max_providers_per_round,
            )
            widened.extend(a.id for a in created)
        else:
            await _settle_if_done(conn, request, settings=settings, sarvam=sarvam, sender=sender)

    return {"retried": retried, "exhausted": exhausted, "widened": widened}


def _last_worker_utterance(transcript: list[dict]) -> str:
    for turn in reversed(transcript or []):
        if turn.get("speaker") in {"centre", "worker", "other"}:
            return str(turn.get("text") or "")
    return ""


def _meridiem(window: str) -> str:
    """A morning window makes "9 baje" mean 09:00, an evening one means 21:00."""
    try:
        start = int((window or "09:00").split("-")[0].split(":")[0])
    except ValueError:
        return "am"
    return "pm" if start >= 12 else "am"


def _as_float(value) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None

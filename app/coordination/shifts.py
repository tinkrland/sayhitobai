"""The morning: verify, pulse, chase, replace, escalate.

A booking is not a shift showing up at the door. This module owns the gap:

    create -> verify the actual worker on the phone (20 seconds)
           -> 06:30 pulse on the worker's schedule, 06:45 retry, 07:00 cascade
           -> substitute verification whenever the person changes
           -> arrival check 15 minutes after start
           -> escalate to the adult child when the bench runs out

Everything is driven by `tick`, so a cron or a scheduler only has to call one
function with the current time. Timestamps are cleared as they are acted on,
which is what makes a repeated tick safe.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from .. import repository as repo
from . import leave
from .commitment import assess, classify, drift_eta
from ..languages import call_language
from ..care import policy as care
from . import social
from ..models import ContactRole, Household, Shift, ShiftMode, ShiftStatus
from . import notify
from . import tasks as short_tasks

IST = ZoneInfo("Asia/Kolkata")
UTC = timezone.utc

PULSE_CLOCK = "06:30"
RETRY_AFTER_MIN = 15
ESCALATE_AFTER_MIN = 30
CHECKIN_AFTER_MIN = 15
VERIFY_RETRY_MIN = 15
MAX_VERIFY_RETRIES = 2
BENCH_AGENCIES = 3


# --------------------------------------------------------------------------
# time
# --------------------------------------------------------------------------


def _iso(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat(timespec="seconds")


def _parse(value: str | None) -> datetime | None:
    if not value:
        return None
    moment = datetime.fromisoformat(value)
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def _local(service_date: str, clock: str, zone: str) -> datetime:
    hour, minute = (int(part) for part in clock.split(":"))
    day = datetime.fromisoformat(service_date)
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=notify.tz(zone))


def plan_times(service_date: str, arrival_clock: str, zone: str, mode: str = "bai") -> dict:
    """When to pulse, retry, escalate and check arrival, all in UTC.

    A care shift is chased earlier and checked sooner: somebody is in bed
    waiting, and a replacement still has to be able to reach the house.
    """
    arrival = _local(service_date, arrival_clock, zone)
    if mode == ShiftMode.aya.value:
        pulse = arrival - timedelta(minutes=care.CARE_PULSE_LEAD_MIN)
        return {
            "pulse_at": _iso(pulse),
            "pulse_retry_at": _iso(pulse + timedelta(minutes=care.CARE_RETRY_AFTER_MIN)),
            "escalate_at": _iso(pulse + timedelta(minutes=care.CARE_ESCALATE_AFTER_MIN)),
            "checkin_at": _iso(arrival + timedelta(minutes=care.CARE_CHECKIN_AFTER_MIN)),
        }
    pulse = _local(service_date, PULSE_CLOCK, zone)
    # An early shift cannot be pulsed after it starts: pull the pulse forward.
    if pulse >= arrival - timedelta(minutes=45):
        pulse = arrival - timedelta(minutes=45)
    return {
        "pulse_at": _iso(pulse),
        "pulse_retry_at": _iso(pulse + timedelta(minutes=RETRY_AFTER_MIN)),
        "escalate_at": _iso(pulse + timedelta(minutes=ESCALATE_AFTER_MIN)),
        "checkin_at": _iso(arrival + timedelta(minutes=CHECKIN_AFTER_MIN)),
    }


# --------------------------------------------------------------------------
# the bench
# --------------------------------------------------------------------------


def bench(conn, shift: Shift, household: Household) -> list[dict]:
    """Ranked fallbacks: the regular worker, known substitutes, then agencies."""
    seen = {shift.worker_phone}
    entries: list[dict] = []
    for worker in repo.list_household_workers(conn, household.id):
        if worker.phone in seen:
            continue
        seen.add(worker.phone)
        entries.append({
            "name": worker.name,
            "phone": worker.phone,
            "kind": worker.kind,
            "reference": "household",
            "priority": worker.priority,
        })
    entries.sort(key=lambda item: (item["kind"] != "regular", item["priority"]))

    agencies = []
    for provider in repo.list_providers(conn, active_only=True):
        if provider.phone in seen:
            continue
        if household.city and provider.city and provider.city.lower() != household.city.lower():
            continue
        agencies.append({
            "name": provider.name,
            "phone": provider.phone,
            "kind": "agency",
            "reference": provider.name,
            "priority": provider.priority,
        })
    agencies.sort(key=lambda item: (-item.get("priority", 100), item["name"]))
    return entries + agencies[:BENCH_AGENCIES]


# --------------------------------------------------------------------------
# short calls
# --------------------------------------------------------------------------


async def _short_call(conn, shift, household, kind, phone, rail_for, sarvam,
                     favour: str = "") -> dict:
    language = call_language(household.language)
    builder = {
        "verify": short_tasks.worker_verify_task,
        "pulse": lambda s, h, lang: short_tasks.pulse_task(s, h, lang, favour=favour),
        "arrival": short_tasks.arrival_task,
        "scope": lambda s, h, lang: short_tasks.scope_task(s, h, lang, s.scope),
        "anchor": lambda s, h, lang: short_tasks.anchor_task(s, h, lang, s.scope),
    }[kind]
    item = builder(shift, household, language)
    agent = short_tasks.ShortCallAgent(
        item=item, kind=kind, shift=shift, household=household, language=language, sarvam=sarvam
    )
    rail = rail_for(phone, kind)
    envelope = await rail.run(item=item, phone=phone, agent=agent)
    repo.add_shift_event(conn, shift.id, f"{kind}_call", {
        "to": phone,
        "result_status": envelope.get("result_status"),
        "result": envelope.get("result"),
        "transcript": envelope.get("transcript"),
    })
    return envelope


# --------------------------------------------------------------------------
# lifecycle
# --------------------------------------------------------------------------


async def create_shift(
    conn,
    *,
    booking,
    household: Household,
    rail_for,
    sarvam=None,
    sender=None,
    settings=None,
    request_id: str | None = None,
    now: datetime | None = None,
    verify: bool = True,
    mode: str = "bai",
    end_clock: str = "",
    anchors: list | None = None,
    rest: dict | None = None,
) -> Shift:
    """A booking becomes a shift with a pulse schedule, then the worker is verified."""
    now = now or datetime.now(UTC)
    zone = household.timezone or "Asia/Kolkata"
    arrival_clock = (booking.arrival_time or "09:00")[:5]
    rest = rest or {}
    times = plan_times(booking.service_date, arrival_clock, zone, mode)
    shift = repo.insert_shift(conn, {
        "request_id": request_id or getattr(booking, "request_id", None),
        "household_id": household.id,
        "mode": mode,
        "end_clock": end_clock,
        "anchors": anchors or [],
        "rest_included": rest.get("rest_included", False),
        "rest_clock": rest.get("rest_clock", ""),
        "rest_hours": rest.get("rest_hours", 0),
        "lunch_at_house": rest.get("lunch_at_house", False),
        "awake_watch": rest.get("awake_watch", False),
        "service_date": booking.service_date,
        "arrival_at": _iso(_local(booking.service_date, arrival_clock, zone)),
        "arrival_clock": arrival_clock,
        "duration_hours": booking.duration_hours,
        "scope": booking.scope,
        "worker_name": booking.worker_name,
        "worker_phone": booking.worker_phone,
        "worker_kind": "regular",
        "reference_name": getattr(booking, "reference_name", "") or "",
        "status": ShiftStatus.planned.value,
        **times,
    })
    if not verify:
        # Written ahead of the morning. The 06:30 pulse is the verification.
        return shift
    return await verify_worker(
        conn, shift, household, rail_for=rail_for, sarvam=sarvam, sender=sender, now=now
    )


def _empty_services(conn, household, now) -> list[str]:
    """Which services have nobody in them today, from the leaves on file.

    A service counts as empty when a leave covers today and no confirmed shift exists
    for it. Only leaves already written down are read: this is a lookup, not a guess.
    """
    today = now.astimezone(ZoneInfo(household.timezone or "Asia/Kolkata")).date().isoformat()
    empty = []
    for leave_row in repo.list_leaves(conn, household.id):
        if leave_row.start_date and leave_row.end_date:
            if leave_row.start_date <= today <= leave_row.end_date:
                if leave_row.service and leave_row.service not in empty:
                    empty.append(leave_row.service)
    return empty


def _note_scope(conn, shift, result: dict):
    """A boundary she drew on the phone is written into the card.

    If she says no shopping, or "bartan nahi", the parent reads that line tomorrow
    morning instead of negotiating it at the kitchen counter.
    """
    excludes = result.get("scope_excludes") or []
    if isinstance(excludes, str):
        excludes = [excludes]
    excludes = [str(item).strip() for item in excludes if str(item).strip()]
    if not excludes:
        return shift
    merged = list(dict.fromkeys(list(shift.scope_excludes or []) + excludes))
    repo.add_shift_event(conn, shift.id, "scope_pushback", {"excludes": excludes})
    return repo.update_shift(conn, shift.id, scope_excludes=merged)


async def verify_worker(
    conn, shift: Shift, household: Household, *, rail_for, sarvam=None, sender=None,
    now: datetime | None = None,
) -> Shift:
    """The agency hand-off illusion ends here, or the shift stays tentative."""
    now = now or datetime.now(UTC)
    phone = shift.worker_phone or ""
    if not phone:
        return repo.update_shift(
            conn, shift.id, status=ShiftStatus.tentative.value,
            verify_retry_at=_iso(now + timedelta(minutes=VERIFY_RETRY_MIN)),
        )

    envelope = await _short_call(conn, shift, household, "verify", phone, rail_for, sarvam)
    result = envelope.get("result") or {}

    if result.get("substitute_name") or result.get("substitute_phone"):
        return await _adopt_substitute(
            conn, shift, household, result, rail_for=rail_for, sarvam=sarvam,
            sender=sender, now=now, reason="sent someone else",
        )

    shift = _note_scope(conn, shift, result)
    verified = bool(result.get("will_come")) and bool(result.get("knows_address")) and bool(
        result.get("knows_time", True)
    )
    if verified:
        shift = repo.update_shift(
            conn, shift.id, status=ShiftStatus.confirmed.value, verify_retry_at=None,
            verified_directly=True,
        )
        await _tell_parent(conn, shift, household, "card", sender, now)
        repo.add_shift_event(conn, shift.id, "worker_verified", {"result": result})
        return shift

    # A polite yes that never reached the person walking through the door.
    read = social.classify(
        _last_utterance(envelope), from_centre=bool(shift.reference_name), context="booking"
    )
    shift = repo.update_shift(
        conn, shift.id, status=ShiftStatus.tentative.value,
        verify_retry_at=_iso(now + timedelta(minutes=VERIFY_RETRY_MIN)),
    )
    repo.add_shift_event(conn, shift.id, "worker_not_verified", {
        "result": result, "social_state": read.state, "evidence": read.evidence,
        "next": read.next_action,
    })
    if read.state == social.PROXY:
        repo.add_shift_event(conn, shift.id, "proxy_unverified", {"evidence": read.evidence})
    return shift


async def pulse(
    conn, shift: Shift, household: Household, *, rail_for, sarvam=None, sender=None,
    now: datetime | None = None, attempt: int = 1,
) -> Shift:
    """The 06:30 window, on the worker's schedule and not the household's."""
    now = now or datetime.now(UTC)
    phone = shift.worker_phone or ""
    if not phone:
        return await cascade(conn, shift, household, rail_for=rail_for, sarvam=sarvam,
                             sender=sender, now=now, reason="no worker number")

    favour = leave.spillover_ask(
        shift.service, _empty_services(conn, household, now), household.language,
        shift.worker_name,
    )
    envelope = await _short_call(
        conn, shift, household, "pulse", phone, rail_for, sarvam, favour=favour or ""
    )
    result = envelope.get("result") or {}
    said = _last_utterance(envelope)

    if result.get("substitute_name") or result.get("substitute_phone"):
        return await _adopt_substitute(
            conn, shift, household, result, rail_for=rail_for, sarvam=sarvam,
            sender=sender, now=now, reason="substitute at the morning pulse",
        )

    shift = _note_scope(conn, shift, result)
    coming = result.get("coming_today")
    if coming is False:
        return await cascade(
            conn, shift, household, rail_for=rail_for, sarvam=sarvam, sender=sender,
            now=now, reason=result.get("reason") or "said no at the pulse",
        )

    if coming is True:
        eta = _eta_iso(result.get("eta"), shift, household)
        committed = assess(envelope.get("transcript") or [], default_meridiem="am")
        if eta or committed.anchor:
            shift = repo.update_shift(
                conn, shift.id, status=ShiftStatus.confirmed.value,
                eta_at=eta or _eta_iso(committed.anchor, shift, household),
                pulse_at=None, pulse_retry_at=None, escalate_at=None,
                verified_directly=True,
            )
            await _tell_parent(conn, shift, household, "card", sender, now)
            repo.add_shift_event(conn, shift.id, "pulse_confirmed", {"eta": shift.eta_at})
            return shift
        # A yes with no clock time is the polite haan. Keep the bench warm.
        repo.add_shift_event(conn, shift.id, "pulse_hedged", {"said": said})
        return repo.update_shift(
            conn, shift.id, status=ShiftStatus.tentative.value, pulse_at=None
        )

    # Nobody picked up.
    if attempt == 1:
        repo.add_shift_event(conn, shift.id, "pulse_no_answer", {"attempt": 1})
        return repo.update_shift(
            conn, shift.id, status=ShiftStatus.at_risk.value, pulse_at=None
        )
    # 07:00 and still nothing: silence is the answer, and it is the same answer as
    # an explicit "nahi aaungi". Morning dispatch starts now, not at 09:00.
    repo.add_shift_event(conn, shift.id, "silent_drop", {"attempts": 2})
    return repo.update_shift(
        conn, shift.id, status=ShiftStatus.at_risk.value, pulse_at=None, pulse_retry_at=None
    )


async def cascade(
    conn, shift: Shift, household: Household, *, rail_for, sarvam=None, sender=None,
    now: datetime | None = None, reason: str = "",
) -> Shift:
    """Work the bench. First firm yes wins, and the parent hears only that."""
    now = now or datetime.now(UTC)
    repo.update_shift(conn, shift.id, status=ShiftStatus.replacing.value)
    tried: list[str] = []
    original = shift.worker_name

    for entry in bench(conn, shift, household):
        tried.append(entry["name"])
        candidate = shift.model_copy(update={
            "worker_name": entry["name"],
            "worker_phone": entry["phone"],
            "reference_name": entry["reference"],
        })
        envelope = await _short_call(
            conn, candidate, household, "pulse", entry["phone"], rail_for, sarvam
        )
        result = envelope.get("result") or {}
        if result.get("coming_today") is True:
            eta = _eta_iso(result.get("eta"), shift, household)
            anchor = assess(envelope.get("transcript") or [], default_meridiem="am").anchor
            if not (eta or anchor):
                continue
            shift = repo.update_shift(
                conn, shift.id,
                status=ShiftStatus.confirmed.value,
                worker_name=entry["name"],
                worker_phone=entry["phone"],
                worker_kind=entry["kind"],
                reference_name=entry["reference"],
                eta_at=eta or _eta_iso(anchor, shift, household),
                pulse_at=None, pulse_retry_at=None, escalate_at=None,
            )
            repo.add_shift_event(conn, shift.id, "replaced", {
                "from": original, "to": entry["name"], "reason": reason,
            })
            kind = "person_changed" if entry["name"] != original else "card"
            await _tell_parent(conn, shift, household, kind, sender, now)
            await _tell_child(conn, shift, household, "replacement", sender, now,
                              {"reason": reason})
            return shift

    shift = repo.update_shift(
        conn, shift.id, status=ShiftStatus.dropped.value,
        pulse_at=None, pulse_retry_at=None, escalate_at=None,
    )
    # Nothing is coming, so nothing that was waiting for the parent may go out.
    repo.supersede_shift_messages(conn, shift.id, role="parent", reason="no one confirmed")
    repo.add_shift_event(conn, shift.id, "bench_exhausted", {"tried": tried, "reason": reason})
    await _tell_child(conn, shift, household, "dropped", sender, now,
                      {"reason": reason, "tried": ", ".join(tried)})
    return shift


async def anchor_check(
    conn, shift: Shift, household: Household, *, rail_for, sarvam=None, sender=None,
    now: datetime | None = None,
) -> bool:
    """A medicine at 10:00 is not a suggestion: check the routine, not just arrival."""
    now = now or datetime.now(UTC)
    local = now.astimezone(notify.tz(household.timezone))
    if local.date().isoformat() != shift.service_date:
        return False
    anchor = care.anchor_due(shift, local)
    if anchor is None:
        return False

    checked = list(shift.anchor_checked or []) + [anchor.clock]
    repo.update_shift(conn, shift.id, anchor_checked=checked)
    what = f"{anchor.clock} {anchor.what}"
    phone = shift.worker_phone
    if not phone:
        return False

    probe = shift.model_copy(update={"scope": what})
    envelope = await _short_call(conn, probe, household, "anchor", phone, rail_for, sarvam)
    done = (envelope.get("result") or {}).get("done")
    repo.add_shift_event(conn, shift.id, "anchor_checked", {
        "clock": anchor.clock, "what": anchor.what, "kind": anchor.kind, "done": done,
    })
    if done is False:
        await _tell_child(conn, shift, household, "anchor_missed", sender, now, {"anchor": what})
    return True


async def arrival_check(
    conn, shift: Shift, household: Household, *, rail_for, sarvam=None, sender=None,
    now: datetime | None = None,
) -> Shift:
    """Fifteen minutes after the start time, so a silent no-show is not silent."""
    now = now or datetime.now(UTC)
    phone = shift.worker_phone or ""
    if not phone:
        return await _arrival_failed(conn, shift, household, sender, now)

    envelope = await _short_call(conn, shift, household, "arrival", phone, rail_for, sarvam)
    result = envelope.get("result") or {}

    if result.get("arrived") is True:
        shift = repo.update_shift(conn, shift.id, status=ShiftStatus.arrived.value, checkin_at=None)
        await _tell_parent(conn, shift, household, "checkin", sender, now)
        repo.add_shift_event(conn, shift.id, "arrived", {})
        return shift

    # "bas paanch minute" is not five minutes. Take the read, apply the honest
    # buffer, and ask where she actually is before telling the parent anything.
    read = social.classify(_last_utterance(envelope), context="arrival")
    if read.state == social.TIME_COMPRESSION:
        buffered = now + timedelta(minutes=social.buffer_eta(read.buffer_minutes))
        shift = repo.update_shift(conn, shift.id, eta_at=_iso(buffered), checkin_at=None)
        repo.add_shift_event(conn, shift.id, "time_compression_buffered", {
            "said": read.evidence, "buffer_minutes": social.buffer_eta(read.buffer_minutes),
            "ask": read.ask,
        })
        await _tell_parent(conn, shift, household, "delayed", sender, now)
        return shift

    eta = _eta_iso(result.get("eta"), shift, household)
    if eta:
        shift = repo.update_shift(conn, shift.id, eta_at=eta, checkin_at=None)
        await _tell_parent(conn, shift, household, "delayed", sender, now)
        repo.add_shift_event(conn, shift.id, "late", {"eta": eta})
        return shift

    return await _arrival_failed(conn, shift, household, sender, now)


async def _arrival_failed(conn, shift, household, sender, now) -> Shift:
    shift = repo.update_shift(conn, shift.id, status=ShiftStatus.at_risk.value, checkin_at=None)
    repo.add_shift_event(conn, shift.id, "arrival_failed", {})
    await _tell_parent(conn, shift, household, "checkin", sender, now)
    await _tell_child(conn, shift, household, "arrival_failed", sender, now, {})
    return shift


async def _adopt_substitute(
    conn, shift, household, result, *, rail_for, sarvam, sender, now, reason: str,
) -> Shift:
    """The unannounced badli, made announced and verified."""
    name = str(result.get("substitute_name") or "").strip()
    phone = str(result.get("substitute_phone") or "").strip()
    if not phone:
        repo.add_shift_event(conn, shift.id, "substitute_without_number", {"name": name})
        return repo.update_shift(conn, shift.id, status=ShiftStatus.tentative.value)

    candidate = shift.model_copy(update={
        "worker_name": name or shift.worker_name,
        "worker_phone": phone,
        "reference_name": shift.reference_name or "substitute",
    })
    envelope = await _short_call(conn, candidate, household, "verify", phone, rail_for, sarvam)
    verified = envelope.get("result") or {}

    if verified.get("will_come") and verified.get("knows_address"):
        shift = repo.update_shift(
            conn, shift.id,
            status=ShiftStatus.confirmed.value,
            substitute_name=name or shift.worker_name,
            substitute_phone=phone,
            worker_name=name or shift.worker_name,
            worker_phone=phone,
            worker_kind="substitute",
            verify_retry_at=None,
            pulse_at=None, pulse_retry_at=None, escalate_at=None,
            generation=shift.generation + 1,
            verified_directly=True,
        )
        repo.add_shift_event(conn, shift.id, "substitute_verified", {"name": name, "phone": phone})
        await _tell_parent(conn, shift, household, "person_changed", sender, now)
        await _tell_child(conn, shift, household, "person_changed", sender, now, {"reason": reason})
        return shift

    repo.add_shift_event(conn, shift.id, "substitute_unverified", {"result": verified})
    return await cascade(
        conn, shift, household, rail_for=rail_for, sarvam=sarvam, sender=sender,
        now=now, reason="substitute could not confirm the address",
    )


async def apply_delay(
    conn, shift: Shift, household: Household, text: str, *, sender=None,
    now: datetime | None = None,
) -> tuple[Shift, bool]:
    """Absorb "bas nikal rahi hoon" into a clock time, or ask for one.

    Returns (shift, needs_press). The parent card is updated so nobody waits by
    the door for a promise that was never a time.
    """
    now = now or datetime.now(UTC)
    eta, needs_press = drift_eta(text, now.astimezone(notify.tz(household.timezone)))
    if eta:
        # Stored in UTC like every other shift timestamp, whatever zone it was said in.
        shift = repo.update_shift(conn, shift.id, eta_at=_iso(datetime.fromisoformat(eta)))
        await _tell_parent(conn, shift, household, "delayed", sender, now)
        repo.add_shift_event(conn, shift.id, "delay_recorded", {"eta": eta, "said": text})
        return shift, False
    repo.add_shift_event(conn, shift.id, "delay_vague", {"said": text})
    return shift, needs_press


# --------------------------------------------------------------------------
# messaging
# --------------------------------------------------------------------------


async def _tell_parent(conn, shift, household, kind, sender, now) -> None:
    """Total silence while chasing: the parent hears one settled thing, once.

    No card for a person nobody spoke to, and no second card for the same
    generation of the arrangement. When the person changes, the generation moves
    and the new one has to be verified before she is written to again.
    """
    if kind == "card":
        # The chasing states are the ones she must never see: a tentative shift, an
        # at-risk one, or one being replaced. A card only leaves once the shift is
        # settled, and only once per generation of the arrangement.
        chasing = shift.status in {
            ShiftStatus.tentative, ShiftStatus.at_risk, ShiftStatus.replacing,
        }
        if chasing:
            repo.add_shift_event(conn, shift.id, "parent_card_held", {"reason": "still chasing"})
            return
        if shift.parent_notified_gen is not None and shift.parent_notified_gen >= shift.generation:
            repo.add_shift_event(conn, shift.id, "parent_card_held", {"reason": "already told this generation"})
            return
    await _deliver(conn, shift, household, ContactRole.parent, kind, sender, now)


async def _tell_child(conn, shift, household, kind, sender, now, detail=None) -> None:
    await _deliver(conn, shift, household, ContactRole.child, kind, sender, now, detail)


async def _deliver(conn, shift, household, role, kind, sender, now, detail=None) -> None:
    contact = repo.get_contact(conn, household.id, role.value)
    if contact is None:
        return
    if role is ContactRole.parent:
        # The parent gets one message. Anything still waiting to go out is
        # withdrawn before the newer, truer one is written.
        repo.supersede_shift_messages(conn, shift.id, role="parent", reason=f"replaced by {kind}")
    body = notify.render(kind, shift, household, contact, detail)
    hold = notify.hold_until(contact, shift, now)
    message = repo.add_outbox(conn, {
        "request_id": shift.request_id or "",
        "to_phone": contact.phone,
        "channel": "whatsapp",
        "language": contact.language,
        "body": body,
        "status": "held" if hold else "pending",
        "hold_until": hold,
        "household_id": household.id,
        "shift_id": shift.id,
        "recipient_role": role.value,
        "kind": kind,
    })
    delivered = False
    if hold is None and sender is not None:
        try:
            await sender.send(contact.phone, body)
            repo.mark_outbox_sent(conn, message.id)
            delivered = True
        except Exception as exc:
            repo.mark_outbox_sent(conn, message.id, error=str(exc)[:300])

    # The card travels with the message. Sending it while the text is held would
    # wake the parent with half an arrangement.
    if delivered and role is ContactRole.parent and shift.worker_phone \
            and hasattr(sender, "send_contact"):
        name = shift.substitute_name or shift.worker_name
        try:
            await sender.send_contact(contact.phone, name, shift.worker_phone, shift.reference_name)
        except Exception as exc:
            repo.add_shift_event(conn, shift.id, "contact_card_failed", {"error": str(exc)[:200]})

    field = "parent_notified_at" if role is ContactRole.parent else "child_notified_at"
    extra = {"parent_notified_gen": shift.generation} if role is ContactRole.parent else {}
    repo.update_shift(conn, shift.id, **{field: _iso(now)}, **extra)


# --------------------------------------------------------------------------
# the tick
# --------------------------------------------------------------------------


async def tick(
    conn, *, rail_for, sarvam=None, sender=None, settings=None, now: datetime | None = None
) -> dict:
    """One pass of everything due. Safe to call as often as you like."""
    now = now or datetime.now(UTC)
    stamp = _iso(now)
    report: dict = {"released": [], "verified": [], "pulsed": [], "retried": [],
                    "cascaded": [], "arrival_checked": []}

    for message in repo.due_outbox(conn, stamp):
        if sender is not None:
            try:
                await sender.send(message.to_phone, message.body)
                repo.mark_outbox_sent(conn, message.id)
            except Exception as exc:
                repo.mark_outbox_sent(conn, message.id, error=str(exc)[:300])
        report["released"].append(message.id)

    live = repo.list_shifts(conn, statuses=(
        ShiftStatus.planned.value, ShiftStatus.tentative.value,
        ShiftStatus.confirmed.value, ShiftStatus.at_risk.value,
        ShiftStatus.replacing.value,
    ))

    for shift in live:
        household = repo.get_household(conn, shift.household_id)
        if household is None:
            continue
        await _advance(conn, shift, household, rail_for=rail_for, sarvam=sarvam,
                       sender=sender, now=now, report=report)

    return report


async def _advance(conn, shift, household, *, rail_for, sarvam, sender, now, report) -> None:
    """Run every step that is overdue, in order, so a late tick catches up.

    A scheduler that wakes up at 07:01 has to be able to do the 06:30 pulse, the
    06:45 retry and the 07:00 cascade in one pass. Each step clears its own
    timestamp, so this loop is bounded and idempotent.
    """
    for _ in range(4):
        shift = repo.get_shift(conn, shift.id)
        if shift is None:
            return

        if _due(shift.verify_retry_at, now) and shift.status in {
            ShiftStatus.planned.value, ShiftStatus.tentative.value
        }:
            retries = sum(1 for event in repo.list_shift_events(conn, shift.id)
                          if event["kind"] == "worker_not_verified")
            repo.update_shift(conn, shift.id, verify_retry_at=None)
            if retries < MAX_VERIFY_RETRIES:
                shift = await verify_worker(conn, shift, household, rail_for=rail_for,
                                            sarvam=sarvam, sender=sender, now=now)
                report["verified"].append(shift.id)
            else:
                shift = await cascade(conn, shift, household, rail_for=rail_for, sarvam=sarvam,
                                      sender=sender, now=now, reason="worker never confirmed")
                report["cascaded"].append(shift.id)
            continue

        if _due(shift.pulse_at, now):
            shift = await pulse(conn, shift, household, rail_for=rail_for, sarvam=sarvam,
                                sender=sender, now=now, attempt=1)
            report["pulsed"].append(shift.id)
            continue

        if _due(shift.pulse_retry_at, now):
            shift = await pulse(conn, shift, household, rail_for=rail_for, sarvam=sarvam,
                                sender=sender, now=now, attempt=2)
            report["retried"].append(shift.id)
            continue

        if _due(shift.escalate_at, now):
            shift = await cascade(conn, shift, household, rail_for=rail_for, sarvam=sarvam,
                                  sender=sender, now=now, reason="unanswered at 07:00")
            report["cascaded"].append(shift.id)
            continue

        if shift.mode == ShiftMode.aya.value and shift.status in {
            ShiftStatus.confirmed.value, ShiftStatus.arrived.value, ShiftStatus.tentative.value
        }:
            if await anchor_check(conn, shift, household, rail_for=rail_for, sarvam=sarvam,
                                  sender=sender, now=now):
                report.setdefault("anchors_checked", []).append(shift.id)
                continue

        if _due(shift.checkin_at, now) and shift.status in {
            ShiftStatus.confirmed.value, ShiftStatus.tentative.value
        }:
            shift = await arrival_check(conn, shift, household, rail_for=rail_for,
                                        sarvam=sarvam, sender=sender, now=now)
            report["arrival_checked"].append(shift.id)
            continue

        return


def _due(value: str | None, now: datetime) -> bool:
    moment = _parse(value)
    return moment is not None and moment <= now


def _last_utterance(envelope: dict) -> str:
    for turn in reversed(envelope.get("transcript") or []):
        if turn.get("speaker") in {"worker", "centre", "other"}:
            return str(turn.get("text") or "")
    return ""


def _eta_iso(clock: str | None, shift: Shift, household: Household) -> str | None:
    if not clock:
        return None
    text = str(clock).strip()
    if "T" in text:
        return text
    if len(text) < 4 or ":" not in text:
        return None
    hour, minute = (int(part) for part in text.split(":")[:2])
    zone = notify.tz(household.timezone)
    day = datetime.fromisoformat(shift.arrival_at).astimezone(zone)
    return _iso(day.replace(hour=hour, minute=minute, second=0, microsecond=0))

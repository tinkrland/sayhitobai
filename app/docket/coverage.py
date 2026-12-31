"""When someone takes leave: who covers, whose scope shifts, and who owes whom.

This is the part western home service apps have no concept of. A bartan bai's
leave is not one gap, it is two:

* the vessels still need doing, and the person already inside the house is a
  better answer than a stranger from an agency;
* the cook's morning changes, because she now washes the vessels she cooks in.
  Not the post-meal plates. Just what she needs to cook.

And it is not an invoice. A day of courtesy coverage is a favour the house repays
the way it already repays it, so it goes in a ledger instead of a price change.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from .. import repository as repo
from ..coordination import leave as leave_rules
from ..coordination import shifts as shift_ops
from ..coordination.commitment import assess
from ..models import Household, LeaveRequest, Shift, ShiftStatus
from . import planner

UTC = timezone.utc


def dates_of(leave: LeaveRequest) -> list[date]:
    start = date.fromisoformat(leave.start_date)
    end = date.fromisoformat(leave.end_date or leave.start_date)
    return [start + timedelta(days=offset) for offset in range((end - start).days + 1)]


def candidates(conn, household: Household, leave: LeaveRequest, day: date) -> list[dict]:
    """Trusted first, stranger last.

    The order is the whole point: someone already in this house today, then
    someone else in the house, then a known substitute, and only then an agency.
    """
    coming = [
        shift for shift in repo.list_shifts_on(conn, household.id, day.isoformat())
        if shift.service != leave.service
        and shift.status not in {ShiftStatus.cancelled.value, ShiftStatus.dropped.value}
        and shift.worker_phone
    ]
    entries: list[dict] = []
    seen = {leave.worker_phone}

    def add(name, phone, kind, reference, priority):
        if not phone or phone in seen:
            return
        seen.add(phone)
        entries.append({
            "name": name, "phone": phone, "kind": kind, "reference": reference,
            "priority": priority,
            "favours": repo.favours_owed_to(conn, household.id, phone),
        })

    # Already in the building today: no travel, no stranger at the gate.
    for shift in coming:
        add(shift.worker_name, shift.worker_phone, "household", "household", 0)

    # Everyone else in the rhythm, even if they are not in the building today.
    # The cook is a better answer for the bartan than a stranger from an agency.
    for docket in repo.list_dockets(conn, household.id):
        if docket.service == leave.service:
            continue
        add(docket.worker_name, docket.worker_phone, "household", "household", 5)

    for worker in repo.list_household_workers(conn, household.id):
        if worker.kind == "regular":
            add(worker.name, worker.phone, "household", "household", 10 + worker.priority)
        else:
            add(worker.name, worker.phone, "substitute", "household", 100 + worker.priority)

    entries.sort(key=lambda item: (item["priority"], -item["favours"]))
    return entries


def agency_candidates(conn, household: Household, leave: LeaveRequest, day: date) -> list[dict]:
    entries = []
    for provider in repo.list_providers(conn, active_only=True):
        if household.city and provider.city and provider.city.lower() != household.city.lower():
            continue
        entries.append({
            "name": provider.name, "phone": provider.phone, "kind": "agency",
            "reference": provider.name, "priority": provider.priority, "favours": 0,
        })
    return entries[:3]


def agency_policy(household: Household, leave: LeaveRequest) -> str:
    """A stranger for one morning is normal. A stranger for a week is a fight."""
    policy = getattr(household, "agency_fallback", "ask") or "ask"
    if policy == "never":
        return "blocked"
    if policy == "always":
        return "allowed"
    return "allowed" if len(dates_of(leave)) <= 1 else "ask"


async def _cover_one(
    conn, household: Household, leave: LeaveRequest, day: date, absent: dict,
    *, rail_for, sarvam, sender, now: datetime,
) -> tuple[object | None, str]:
    """Try to fill one day. Returns (shift or None, what happened)."""
    tried: list[str] = []
    pool = candidates(conn, household, leave, day)
    policy = agency_policy(household, leave)
    if policy != "ask":
        pool = pool + agency_candidates(conn, household, leave, day)

    for entry in pool:
        tried.append(entry["name"])
        probe = absent["shift"].model_copy(update={
            "worker_name": entry["name"],
            "worker_phone": entry["phone"],
            "service": leave.service,
            "scope": absent["scope"],
        })
        envelope = await shift_ops._short_call(
            conn, probe, household, "pulse", entry["phone"], rail_for, sarvam
        )
        result = envelope.get("result") or {}
        if result.get("coming_today") is not True:
            continue
        committed = assess(envelope.get("transcript") or [], default_meridiem="am")
        if not (result.get("eta") or committed.anchor):
            continue

        shift = repo.insert_shift(conn, {
            "household_id": household.id,
            "service_date": day.isoformat(),
            "arrival_at": absent["shift"].arrival_at,
            "arrival_clock": absent["shift"].arrival_clock,
            "duration_hours": absent["shift"].duration_hours,
            "scope": absent["scope"],
            "scope_includes": absent["includes"],
            "scope_excludes": absent["excludes"],
            "worker_name": entry["name"],
            "worker_phone": entry["phone"],
            "worker_kind": entry["kind"],
            "reference_name": entry["reference"],
            "service": leave.service,
            "coverage_for": leave.worker_name,
            "courtesy": entry["kind"] == "household",
            "status": ShiftStatus.confirmed.value,
            **shift_ops.plan_times(
                day.isoformat(), absent["shift"].arrival_clock, household.timezone
            ),
        })
        repo.add_shift_event(conn, shift.id, "coverage_found", {
            "for": leave.worker_name, "reason": leave.reason, "kind": entry["kind"],
            "tried": tried,
        })

        # The ledger, not the invoice: a courtesy day is a debt, not a surcharge.
        repo.add_coverage(conn, {
            "household_id": household.id,
            "shift_id": shift.id,
            "service": leave.service,
            "service_date": day.isoformat(),
            "covering_name": entry["name"],
            "covering_phone": entry["phone"],
            "covering_for_name": leave.worker_name,
            "covering_for_phone": leave.worker_phone,
            "paid": entry["kind"] != "household",
            "amount": 0.0,
            "owed_back_to": entry["phone"] if entry["kind"] == "household" else "",
            "note": f"covered {leave.service} for {leave.worker_name} ({leave.reason or 'leave'})",
        })

        await shift_ops._tell_parent(conn, shift, household, "card", sender, now)
        await shift_ops._tell_child(conn, shift, household, "replacement", sender, now, {
            "reason": f"{leave.worker_name} on leave ({leave.reason or 'leave'})",
        })
        return shift, f"covered_by_{entry['kind']}"

    if policy == "ask":
        # A week of a stranger in the kitchen is a household decision, not ours.
        await _ask_child(conn, household, leave, day, tried, sender, now)
        return None, "needs_child_approval"

    await _escalate_dropped(conn, household, leave, day, tried, sender, now)
    return None, "uncovered"


async def _ask_child(conn, household, leave, day, tried, sender, now) -> None:
    contact = repo.get_contact(conn, household.id, "child")
    if contact is None:
        return
    body = (
        f"{household.name or 'Household'} · {day.isoformat()}\n"
        f"{leave.worker_name} is away for {len(dates_of(leave))} days ({leave.reason or 'leave'}), "
        f"and the people we trust are not free.\n"
        f"Tried: {', '.join(tried) or 'nobody'}.\n"
        f"An agency can send someone for the {leave.service or 'work'}. "
        f"Shall I book one, or leave it? Nobody outside the house has been called yet."
    )
    message = repo.add_outbox(conn, {
        "to_phone": contact.phone,
        "channel": "whatsapp",
        "language": contact.language,
        "body": body,
        "status": "pending",
        "household_id": household.id,
        "recipient_role": "child",
        "kind": "coverage_needs_approval",
    })
    if sender is not None:
        try:
            await sender.send(contact.phone, body)
            repo.mark_outbox_sent(conn, message.id)
        except Exception as exc:
            repo.mark_outbox_sent(conn, message.id, error=str(exc)[:300])


async def _escalate_dropped(conn, household, leave, day, tried, sender, now) -> None:
    contact = repo.get_contact(conn, household.id, "child")
    if contact is None:
        return
    body = (
        f"{household.name or 'Household'} · {day.isoformat()}\n"
        f"{leave.worker_name} is away ({leave.reason or 'leave'}) and nobody can cover "
        f"the {leave.service or 'work'}.\nTried: {', '.join(tried) or 'nobody'}.\n"
        f"Nothing has been promised to your parent."
    )
    message = repo.add_outbox(conn, {
        "to_phone": contact.phone, "channel": "whatsapp", "language": contact.language,
        "body": body, "status": "pending", "household_id": household.id,
        "recipient_role": "child", "kind": "coverage_failed",
    })
    if sender is not None:
        try:
            await sender.send(contact.phone, body)
            repo.mark_outbox_sent(conn, message.id)
        except Exception as exc:
            repo.mark_outbox_sent(conn, message.id, error=str(exc)[:300])


def _absent_shift(conn, household: Household, leave: LeaveRequest, day: date) -> dict | None:
    for shift in repo.list_shifts_on(conn, household.id, day.isoformat()):
        same_worker = not leave.worker_phone or shift.worker_phone == leave.worker_phone
        same_service = not leave.service or shift.service == leave.service
        if same_worker and same_service:
            return {
                "shift": shift,
                "scope": shift.scope,
                "includes": shift.scope_includes,
                "excludes": shift.scope_excludes,
            }
    # Nothing was written for that day yet: build the docket's version of it.
    for docket in repo.list_dockets(conn, household.id):
        if leave.service and docket.service != leave.service:
            continue
        if leave.worker_phone and docket.worker_phone != leave.worker_phone:
            continue
        if not planner.applies_on(docket, day):
            continue
        scope, includes, excludes = planner.scope_for(docket, planner.overrides_for(docket, day))
        clock = planner.overrides_for(docket, day).get("start_clock") or docket.start_clock
        return {
            "shift": Shift(
                id="",
                household_id=household.id,
                service_date=day.isoformat(),
                arrival_at=shift_ops._iso(
                    shift_ops._local(day.isoformat(), clock, household.timezone)
                ),
                arrival_clock=clock,
                duration_hours=planner.duration_for(docket, planner.overrides_for(docket, day)),
                service=docket.service,
                worker_name=docket.worker_name,
                worker_phone=docket.worker_phone,
            ),
            "scope": scope,
            "includes": includes,
            "excludes": excludes,
        }
    return None


async def _shift_dependents(
    conn, household: Household, leave: LeaveRequest, day: date,
    *, rail_for, sarvam, sender, now: datetime,
) -> list[dict]:
    """The cook hears before the morning, and only in the way the house agreed."""
    changes: list[dict] = []
    rules = [rule for rule in repo.list_coverage_rules(conn, household.id)
             if rule.when_service == leave.service]
    if not rules:
        return changes

    for rule in rules:
        for shift in repo.list_shifts_on(conn, household.id, day.isoformat()):
            if shift.service != rule.then_service:
                continue
            if shift.status in {ShiftStatus.cancelled.value, ShiftStatus.dropped.value}:
                continue
            includes = list(shift.scope_includes) + [item for item in rule.scope_add]
            excludes = [item for item in shift.scope_excludes if item not in rule.scope_remove]
            excludes += [item for item in rule.scope_remove if item not in excludes]
            note = rule.note or " + ".join(rule.scope_add)
            shift = repo.update_shift(
                conn, shift.id,
                scope_includes=includes,
                scope_excludes=excludes,
                notes=(shift.notes + f" | {note}").strip(" |"),
            )
            repo.add_shift_event(conn, shift.id, "scope_shifted", {
                "because": leave.service, "add": rule.scope_add, "remove": rule.scope_remove,
            })
            probe = shift.model_copy(update={"scope": note})
            envelope = await shift_ops._short_call(
                conn, probe, household, "scope", shift.worker_phone, rail_for, sarvam
            )
            understood = (envelope.get("result") or {}).get("understood")
            repo.add_shift_event(conn, shift.id, "scope_told", {"understood": understood, "note": note})
            await shift_ops._tell_parent(conn, shift, household, "card", sender, now)
            changes.append({"shift_id": shift.id, "worker": shift.worker_name, "note": note})
    return changes


async def apply_leave(
    conn, household: Household, leave: LeaveRequest, *, rail_for, sarvam=None, sender=None,
    settings=None, now: datetime | None = None,
) -> dict:
    """One leave, handled day by day: cover, shift the dependents, tell the right people."""
    now = now or datetime.now(UTC)
    plan = leave_rules.plan(leave, today=now.date())
    report: dict = {
        "leave_id": leave.id, "days": [], "scope_changes": [], "uncovered": [],
        "plan": {"days_absent": plan.days_absent, "routine": plan.routine,
                 "cover_needed": plan.cover_needed, "cover_expires_on": plan.cover_expires_on,
                 "reask_on": plan.reask_on, "why": plan.why},
    }

    # Inside the monthly allowance nothing is arranged at all: three days a month is
    # normal, and ringing four people because she took two is the behaviour that makes
    # a household feel watched. The slot is held and the record says why.
    if not plan.cover_needed:
        for day in dates_of(leave):
            absent = _absent_shift(conn, household, leave, day)
            if absent is None:
                report["days"].append({"date": day.isoformat(), "result": "nothing_scheduled"})
                continue
            original = absent["shift"]
            if original.id:
                repo.update_shift(
                    conn, original.id, status=ShiftStatus.cancelled.value,
                    pulse_at=None, pulse_retry_at=None, escalate_at=None, checkin_at=None,
                )
                repo.add_shift_event(conn, original.id, "slot_held", {
                    "reason": leave.reason, "until": plan.reask_on, "why": plan.why,
                    "cover": "none",
                })
            report["days"].append({"date": day.isoformat(), "result": "inside_allowance"})
        repo.mark_leave_handled(conn, leave.id)
        return report

    for day in dates_of(leave):
        if leave_rules.cover_expired(plan, day):
            # Past the day she said she is back. She is expected, not replaced.
            report["days"].append({"date": day.isoformat(), "result": "beyond_return_date"})
            continue
        absent = _absent_shift(conn, household, leave, day)
        if absent is None:
            report["days"].append({"date": day.isoformat(), "result": "nothing_scheduled"})
            continue

        original = absent["shift"]
        if original.id:
            repo.update_shift(
                conn, original.id,
                status=ShiftStatus.cancelled.value,
                pulse_at=None, pulse_retry_at=None, escalate_at=None, checkin_at=None,
            )
            repo.supersede_shift_messages(conn, original.id, role="parent", reason="worker on leave")
            repo.add_shift_event(conn, original.id, "worker_on_leave", {
                "reason": leave.reason, "source": leave.source.value,
                "reason_is_claim": plan.reason_is_claim,
                "slot_held_until": plan.cover_expires_on,
                "cover_may_stabilise": leave_rules.cover_may_stabilise(plan),
            })

        covered, outcome = await _cover_one(
            conn, household, leave, day, absent,
            rail_for=rail_for, sarvam=sarvam, sender=sender, now=now,
        )
        changes = await _shift_dependents(
            conn, household, leave, day, rail_for=rail_for, sarvam=sarvam, sender=sender, now=now
        )
        report["scope_changes"].extend(changes)
        report["days"].append({
            "date": day.isoformat(),
            "result": outcome,
            "coverage_shift_id": covered.id if covered else None,
        })
        if covered is None:
            report["uncovered"].append(day.isoformat())

    # The return date is a hedge, so it is re-asked on the day, never trusted. One
    # event on the arrangement is enough: the morning pulse does the asking.
    report["reask_on"] = plan.reask_on
    for shift in repo.list_shifts_on(conn, household.id, plan.reask_on):
        if not leave.service or shift.service == leave.service:
            repo.add_shift_event(conn, shift.id, "reask_return", {
                "why": "the return date she gave is a hedge, not a booking",
                "day": plan.reask_on,
            })
            break

    repo.mark_leave_handled(conn, leave.id)
    return report


async def tick_leaves(conn, *, rail_for, sarvam=None, sender=None, settings=None,
                      now: datetime | None = None) -> list[dict]:
    """Leaves nobody has handled yet, from a call or from the child's app."""
    reports = []
    households = {}
    for leave in _all_unhandled(conn):
        household = households.get(leave.household_id) or repo.get_household(conn, leave.household_id)
        if household is None:
            continue
        households[leave.household_id] = household
        reports.append(await apply_leave(
            conn, household, leave, rail_for=rail_for, sarvam=sarvam, sender=sender,
            settings=settings, now=now,
        ))
    return reports


def _all_unhandled(conn) -> list[LeaveRequest]:
    rows = conn.execute("SELECT * FROM leaves WHERE handled_at IS NULL ORDER BY start_date").fetchall()
    return [LeaveRequest(**dict(row)) for row in rows]

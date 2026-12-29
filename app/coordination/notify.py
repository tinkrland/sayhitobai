"""Who hears what, and when.

Two rules from the field shape every message here:

* the parent on site gets one clean message, once something is actually locked
  in, inside a window they are willing to be woken in. Never the failed calls.
* the adult child gets told when something went wrong, when the person changed,
  or when the bench ran out. They did not ask to be narrated a routine morning.

Every card carries the worker's full name, number and the agency or reference,
because the gate is where a confirmed shift actually fails.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from ..models import Contact, ContactRole, Household, Shift

IST = ZoneInfo("Asia/Kolkata")


def tz(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name or "Asia/Kolkata")
    except Exception:
        return IST


def to_local(iso_utc: str, zone: str) -> datetime:
    return datetime.fromisoformat(iso_utc).astimezone(tz(zone))


def pretty_date(iso_date: str) -> str:
    try:
        from datetime import date as date_cls

        return date_cls.fromisoformat(iso_date).strftime("%a, %d %b")
    except ValueError:
        return iso_date


def hold_until(contact: Contact, shift: Shift, now: datetime) -> str | None:
    """The earliest the parent may be messaged, or None to send right away."""
    if contact.role is not ContactRole.parent:
        return None
    zone = tz(contact.timezone)
    local_now = now.astimezone(zone)
    shift_day = datetime.fromisoformat(shift.arrival_at).astimezone(zone).date()
    start_h, start_m = (int(part) for part in contact.wake_start.split(":"))
    end_h, end_m = (int(part) for part in contact.wake_end.split(":"))
    wake_start = datetime.combine(shift_day, datetime.min.time(), zone).replace(
        hour=start_h, minute=start_m
    )
    wake_end = datetime.combine(shift_day, datetime.min.time(), zone).replace(
        hour=end_h, minute=end_m
    )
    if local_now < wake_start:
        return wake_start.astimezone(ZoneInfo("UTC")).isoformat()
    if local_now <= wake_end:
        return None
    return None


def _scope_lines(shift: Shift, language: str) -> str:
    """What is included, and what is not. "no shopping" prevents the morning
    argument that a scope boundary was never agreed."""
    includes = list(shift.scope_includes or [])
    excludes = list(shift.scope_excludes or [])
    scope = shift.scope or "as agreed"
    hindi = language.startswith("hi")
    lines = [f"Kaam: {scope}" if hindi else f"Work: {scope}"]
    if includes:
        lines.append(("Andar: " if hindi else "Includes: ") + ", ".join(includes))
    if excludes:
        lines.append(("Nahi: " if hindi else "Not included: ") + ", ".join(excludes))
    return "\n".join(lines)


def _gate_lines(shift: Shift) -> str:
    reference = shift.reference_name or "sayhitobai"
    return f"Phone: {shift.worker_phone or 'centre se pooch lein'}\nReference: {reference}"


def care_card(shift: Shift, household: Household, contact: Contact) -> str:
    """The long shift written out: window, routines, and the house's own terms.

    Every household runs this differently, so the card is where the difference
    lives. A regular aya and a last-minute replacement read the same lines.
    """
    from ..care import policy as care

    name = shift.substitute_name or shift.worker_name
    lines = care.terms(shift)
    hindi = contact.language.startswith("hi")
    head = "*Aaj ka aya shift set hai* ✅" if hindi else "*Today's aya shift is set* ✅"
    body = [head, f"{name} · {lines['window']}", _gate_lines(shift)]
    body.append("Routine:" if hindi else "Routine:")
    body.extend(f"  {item}" for item in lines["anchors"])
    if lines["rest"]:
        body.append(("Aaram: " if hindi else "Break: ") + lines["rest"])
    body.append(
        f"Poora shift: {shift.duration_hours:g} ghante" if hindi
        else f"Full shift: {shift.duration_hours:g} hours"
    )
    body.append(
        "Security ko yeh naam aur number bata dijiye." if hindi
        else "Please give this name and number at the gate."
    )
    return "\n".join(body)


def parent_card(shift: Shift, household: Household, contact: Contact) -> str:
    """The one message the parent gets. Readable, and enough for the gate."""
    if (shift.mode or "task") == "care":
        return care_card(shift, household, contact)
    name = shift.substitute_name or shift.worker_name
    clock = shift.eta_at and _clock_of(shift.eta_at, household.timezone) or shift.arrival_clock
    if contact.language.startswith("hi"):
        return (
            f"*Kaam set hai* ✅\n"
            f"{name} aa rahi hain\n"
            f"{_gate_lines(shift)}\n"
            f"Date: {pretty_date(shift.service_date)}\n"
            f"Time: {clock}\n"
            f"{_scope_lines(shift, contact.language)} · {shift.duration_hours:g} ghante\n\n"
            f"Security ko yeh naam aur number bata dijiye."
        )
    return (
        f"*All set* ✅\n"
        f"{name} is coming\n"
        f"{_gate_lines(shift)}\n"
        f"Date: {pretty_date(shift.service_date)}\n"
        f"Time: {clock}\n"
        f"{_scope_lines(shift, contact.language)} · {shift.duration_hours:g} hours\n\n"
        f"Please give this name and number at the gate."
    )


def parent_update(shift: Shift, household: Household, contact: Contact, kind: str) -> str:
    name = shift.substitute_name or shift.worker_name
    clock = _clock_of(shift.eta_at, household.timezone) if shift.eta_at else shift.arrival_clock
    if kind == "person_changed":
        if contact.language.startswith("hi"):
            return (
                f"Aaj {name} aa rahi hain, pehle wali nahi.\n"
                f"{_gate_lines(shift)}\n"
                f"Time: {clock}. Security ko yeh naam bata dijiye."
            )
        return (
            f"Today {name} is coming instead of the usual person.\n"
            f"{_gate_lines(shift)}\nTime: {clock}. Please tell the gate."
        )
    if kind == "delayed":
        if contact.language.startswith("hi"):
            return f"{name} thodi late hain. Ab {clock} tak pahunch jaayengi."
        return f"{name} is running late. New time: {clock}."
    if contact.language.startswith("hi"):
        return f"{name} {clock} par aa rahi hain."
    return f"{name} is coming at {clock}."


def parent_checkin(shift: Shift, household: Household, contact: Contact) -> str:
    name = shift.substitute_name or shift.worker_name
    if contact.language.startswith("hi"):
        return f"{name} aa gayi hain na? Haan ya nahi likh dijiye, bas."
    return f"Has {name} arrived? A simple yes or no is enough."


def child_alert(shift: Shift, household: Household, contact: Contact, kind: str, detail: dict) -> str:
    name = shift.substitute_name or shift.worker_name
    head = f"{household.name or 'Household'} · {pretty_date(shift.service_date)} {shift.arrival_clock}"
    if kind == "dropped":
        return (
            f"{head}\nNobody is confirmed. {detail.get('reason') or 'The bench ran out.'}\n"
            f"Last tried: {detail.get('tried') or 'the usual people'}.\n"
            f"Parent has not been messaged, so they are not waiting on a promise."
        )
    if kind == "replacement":
        return (
            f"{head}\nReplaced. {name} is coming at {shift.arrival_clock}.\n"
            f"{_gate_lines(shift)}\nReason: {detail.get('reason') or 'the original worker could not come'}."
        )
    if kind == "person_changed":
        return (
            f"{head}\nThe person changed. {name} is coming instead.\n"
            f"{_gate_lines(shift)}\nReason: {detail.get('reason') or 'substitute'}."
        )
    if kind == "anchor_missed":
        return (
            f"{head}\nMissed routine: {detail.get('anchor')}.\n"
            f"{name} was asked and said it was not done. Worth a call."
        )
    if kind == "coverage_needs_approval":
        return (
            f"{head}\n{detail.get('reason') or 'The usual person is away.'}\n"
            f"Tried: {detail.get('tried') or 'the trusted people'}.\n"
            f"An agency can cover the {shift.service or 'work'}. Your call, and nothing has been booked."
        )
    if kind == "arrival_failed":
        return (
            f"{head}\n{name} has not reached the house and is not answering.\n"
            f"{_gate_lines(shift)}\nThe parent has been asked, gently, whether anyone came."
        )
    return f"{head}\n{detail.get('reason') or kind}"


def render(kind: str, shift: Shift, household: Household, contact: Contact, detail: dict | None = None) -> str:
    detail = detail or {}
    # The child and the parent are two different readers: the parent gets the
    # arrangement, the child gets what went wrong with it.
    if contact.role is ContactRole.child and kind != "checkin":
        return child_alert(shift, household, contact, kind, detail)
    if kind == "card":
        return parent_card(shift, household, contact)
    if kind in {"person_changed", "delayed", "confirmed"}:
        return parent_update(shift, household, contact, kind)
    if kind == "checkin":
        return parent_checkin(shift, household, contact)
    return child_alert(shift, household, contact, kind, detail)


def _clock_of(iso_utc: str, zone: str) -> str:
    return to_local(iso_utc, zone).strftime("%H:%M")


def next_window_start(contact: Contact, day: datetime) -> datetime:
    start_h, start_m = (int(part) for part in contact.wake_start.split(":"))
    return day.replace(hour=start_h, minute=start_m, second=0, microsecond=0)


def window_is_open(contact: Contact, now: datetime) -> bool:
    zone = tz(contact.timezone)
    local_now = now.astimezone(zone)
    start_h, start_m = (int(part) for part in contact.wake_start.split(":"))
    end_h, end_m = (int(part) for part in contact.wake_end.split(":"))
    start = local_now.replace(hour=start_h, minute=start_m)
    end = local_now.replace(hour=end_h, minute=end_m)
    return start <= local_now <= end


def tomorrow_of(contact: Contact, now: datetime) -> datetime:
    return now.astimezone(tz(contact.timezone)) + timedelta(days=1)

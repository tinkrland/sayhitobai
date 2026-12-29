"""The household-facing surface.

The coordination loop answers "did someone come". This module answers the four
questions the household actually asks: what number do I ring, who gets told, where
is the appointment, and what happens when the rate was not what was agreed.

Nothing here places a call. The number is the household's, the calendar entry is
theirs to keep, and a dispute is a record rather than an adjudication: we did not
handle the cash, so we do not pretend to rule on it.
"""

from __future__ import annotations

import re
import sqlite3
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from . import repository as repo

IST = ZoneInfo("Asia/Kolkata")
E164 = re.compile(r"^\+[1-9]\d{7,14}$")

DEFAULT_POLICY = {
    "card_to_role": "parent",
    "decisions_to_role": "child",
    "quiet_start": "21:00",
    "quiet_end": "07:30",
}

# what the person who configured the household is told, and nothing else
DECISION_EVENTS = ("no_coverage", "rate_changed", "replacement_approval", "routine_missed")


def normalise_e164(value: str) -> str:
    digits = re.sub(r"[^\d+]", "", value or "")
    if digits.startswith("00"):
        digits = "+" + digits[2:]
    if not digits.startswith("+") and len(digits) == 10:
        digits = "+91" + digits
    if not E164.match(digits):
        raise ValueError(f"not an international phone number: {value!r}")
    return digits


# ---------------------------------------------------------------- the number


def provision_number(
    conn: sqlite3.Connection,
    household_id: str,
    e164: str,
    forward_to: str = "",
    provider: str = "heyphony",
    provider_ref: str = "",
) -> dict:
    """Give the household a number it owns.

    Turnkey means turnkey: the number is in the household's name, it is what the
    bai learns to recognise, and if the household leaves it can take the number
    with it. We do not hold a pool we rent back to them.
    """
    number = normalise_e164(e164)
    existing = repo.get_household_number(conn, household_id)
    if existing:
        return repo.update_number(
            conn,
            existing["id"],
            e164=number,
            forward_to=normalise_e164(forward_to) if forward_to else existing["forward_to"],
            provider=provider,
            provider_ref=provider_ref or existing["provider_ref"],
        )
    return repo.insert_number(
        conn,
        {
            "household_id": household_id,
            "e164": number,
            "forward_to": normalise_e164(forward_to) if forward_to else "",
            "provider": provider,
            "provider_ref": provider_ref,
            "owned_by": "household",
            "transferable": True,
        },
    )


def set_forwarding(conn: sqlite3.Connection, number_id: str, forward_to: str, mode: str = "always") -> dict | None:
    """Where a callback lands. The bai dials our number; the household answers hers."""
    target = normalise_e164(forward_to) if forward_to else ""
    return repo.update_number(conn, number_id, forward_to=target, forward_mode=mode)


def transfer_number(conn: sqlite3.Connection, number_id: str, note: str = "") -> dict | None:
    """The household leaves and keeps the number. Nothing is clawed back."""
    number = repo.get_number(conn, number_id)
    if number is None:
        return None
    return repo.update_number(
        conn,
        number_id,
        status="transferred",
        owned_by="household",
        transferable=1,
        forward_mode="off" if note else number["forward_mode"],
    )


def caller_id_for(conn: sqlite3.Connection, household_id: str) -> str | None:
    number = repo.get_household_number(conn, household_id)
    if number is None or number["status"] not in {"active", "transferred"}:
        return None
    return number["e164"]


def ingest_cdr(conn: sqlite3.Connection, payload: dict) -> dict:
    """A call detail record from the number provider.

    The content of a forwarded callback is not ours to hear, so the record is what
    we get: it happened, how long it lasted, and whether it reached her. A missed
    forwarded callback is the one case that must never be read as silence.
    """
    raw = payload or {}
    number = None
    if raw.get("household_id"):
        number = repo.get_household_number(conn, raw["household_id"])
    if number is None:
        # our number is the callee on an inbound call and the caller on an outbound
        for key in ("number", "to", "called", "from", "caller"):
            value = raw.get(key)
            if not value:
                continue
            try:
                candidate = normalise_e164(str(value))
            except ValueError:
                continue
            cur = conn.execute("SELECT * FROM numbers WHERE e164 = ?", (candidate,))
            row = cur.fetchone()
            if row:
                number = dict(row)
                break
    if number is None:
        raise ValueError(f"no household number matches this cdr: {raw!r}")

    frm = str(raw.get("from") or raw.get("caller") or "")
    to = str(raw.get("to") or raw.get("called") or number["e164"])
    direction = raw.get("direction") or ("inbound" if normalise_e164(to) == number["e164"] else "outbound")
    duration = int(raw.get("duration_s") or raw.get("duration") or 0)
    forwarded = direction == "inbound" and bool(number["forward_to"])
    event = repo.insert_call_event(
        conn,
        {
            "number_id": number["id"],
            "household_id": number["household_id"],
            "direction": direction,
            "from_e164": frm,
            "to_e164": to,
            "started_at": raw.get("started_at") or raw.get("timestamp") or "",
            "duration_s": duration,
            "forwarded": forwarded,
            "provider_call_id": str(raw.get("call_id") or raw.get("id") or ""),
            "raw": raw,
        },
    )
    missed = forwarded and duration == 0
    return {
        "event": event,
        "missed_callback": missed,
        "note": (
            "a callback reached the household and was not picked up; ask what was said "
            "or offer to place the call back"
            if missed
            else ""
        ),
    }


# ------------------------------------------------------------ who is told what


def policy_for(conn: sqlite3.Connection, household_id: str) -> dict:
    stored = repo.get_notify_policy(conn, household_id)
    return {**DEFAULT_POLICY, **(stored or {})}


def set_policy(conn: sqlite3.Connection, household_id: str, **fields) -> dict:
    return repo.upsert_notify_policy(conn, household_id, fields)


def in_quiet_hours(now_hhmm: str, quiet_start: str, quiet_end: str) -> bool:
    if quiet_start <= quiet_end:
        return quiet_start <= now_hhmm < quiet_end
    return now_hhmm >= quiet_start or now_hhmm < quiet_end


def recipients_for(conn: sqlite3.Connection, household_id: str, event: str, now: datetime | None = None) -> dict:
    """The card goes to the person in the house. Decisions go to whoever configured it.

    Everything else stays quiet: a child abroad does not want a play by play and a
    parent does not want to be managed. Quiet hours are the recipient's own clock,
    so the caller passes `now` in that clock rather than in IST.
    """
    policy = policy_for(conn, household_id)
    if event == "card":
        role = policy["card_to_role"]
    elif event in DECISION_EVENTS:
        role = policy["decisions_to_role"]
    else:
        role = ""
    now = now or datetime.now(IST)
    quiet = in_quiet_hours(now.strftime("%H:%M"), policy["quiet_start"], policy["quiet_end"])
    return {
        "event": event,
        "role": role,
        "quiet": quiet,
        "policy": policy,
        "send": bool(role) and not (quiet and event != "card"),
    }


# ---------------------------------------------------------------- the calendar


def add_event(
    conn: sqlite3.Connection,
    household_id: str,
    summary: str,
    starts_at: str,
    ends_at: str,
    location: str = "",
    description: str = "",
    request_id: str = "",
    shift_id: str = "",
) -> dict:
    return repo.insert_calendar_event(
        conn,
        {
            "household_id": household_id,
            "summary": summary,
            "starts_at": starts_at,
            "ends_at": ends_at,
            "location": location,
            "description": description,
            "request_id": request_id,
            "shift_id": shift_id,
        },
    )


def _utc_stamp(value: str, minutes: int = 0) -> str:
    moment = datetime.fromisoformat(value)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=IST)
    moment = moment.astimezone(timezone.utc) + timedelta(minutes=minutes)
    return moment.strftime("%Y%m%dT%H%M%SZ")


def ics_for(events: list[dict]) -> str:
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//sayhitobai//household calendar//EN",
        "CALSCALE:GREGORIAN",
    ]
    for event in events:
        lines += [
            "BEGIN:VEVENT",
            f"UID:{event['uid']}",
            f"DTSTAMP:{_utc_stamp(event['created_at'])}",
            f"DTSTART:{_utc_stamp(event['starts_at'])}",
            f"DTEND:{_utc_stamp(event['ends_at'])}",
            f"SUMMARY:{event['summary']}",
        ]
        if event.get("location"):
            lines.append(f"LOCATION:{event['location']}")
        if event.get("description"):
            lines.append(f"DESCRIPTION:{event['description']}")
        lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"


# ------------------------------------------------------------------- disputes


def open_dispute(
    conn: sqlite3.Connection,
    household_id: str,
    kind: str,
    raised_by: str,
    detail: str = "",
    agreed_amount: float | None = None,
    claimed_amount: float | None = None,
    request_id: str = "",
    shift_id: str = "",
) -> dict:
    if kind not in {"rate", "scope", "damage", "no_show"}:
        raise ValueError(f"unknown dispute kind: {kind!r}")
    if raised_by not in {"parent", "child", "worker", "centre"}:
        raise ValueError(f"unknown raiser: {raised_by!r}")
    return repo.insert_dispute(
        conn,
        {
            "household_id": household_id,
            "kind": kind,
            "raised_by": raised_by,
            "detail": detail,
            "agreed_amount": agreed_amount,
            "claimed_amount": claimed_amount,
            "request_id": request_id,
            "shift_id": shift_id,
        },
    )


def resolve_dispute(conn: sqlite3.Connection, dispute_id: str, resolution: str) -> dict | None:
    return repo.resolve_dispute(conn, dispute_id, resolution)

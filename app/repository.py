"""All SQL lives here. Everything above this layer deals in models."""

from __future__ import annotations

import sqlite3

from .db import dumps, loads, new_id, utcnow
from .models import (
    Contact,
    Coverage,
    CoverageRule,
    Docket,
    LeaveRequest,
    Household,
    HouseholdWorker,
    Shift,
    ShiftStatus,
    AttemptStatus,
    Booking,
    CallAttempt,
    HelpRequest,
    OutboxMessage,
    Provider,
    RequestStatus,
)

# --------------------------------------------------------------------------
# requests
# --------------------------------------------------------------------------


def insert_request(conn: sqlite3.Connection, values: dict) -> HelpRequest:
    now = utcnow()
    request_id = values.get("id") or new_id("req")
    row = {
        "id": request_id,
        "household_id": values["household_id"],
        "contact_phone": values["contact_phone"],
        "household_language": values["household_language"],
        "call_locale": values["call_locale"],
        "call_language_exact": int(bool(values.get("call_language_exact", True))),
        "call_language_note": values.get("call_language_note", ""),
        "raw_text": values.get("raw_text", ""),
        "transcript": values.get("transcript", ""),
        "service_type": values["service_type"],
        "service_detail": values.get("service_detail", ""),
        "needed_date": values.get("needed_date", ""),
        "time_window": values.get("time_window", ""),
        "duration_hours": float(values.get("duration_hours", 2.0)),
        "society": values.get("society", ""),
        "flat": values.get("flat", ""),
        "area": values.get("area", ""),
        "city": values.get("city", ""),
        "pincode": values.get("pincode", ""),
        "bhk": values.get("bhk", ""),
        "bathrooms": int(values.get("bathrooms", 0) or 0),
        "family_size": int(values.get("family_size", 0) or 0),
        "frequency": values.get("frequency", ""),
        "worker_type": values.get("worker_type", ""),
        "cooking_pref": values.get("cooking_pref", ""),
        "meals": values.get("meals", ""),
        "verification_required": int(bool(values.get("verification_required", False))),
        "budget_note": values.get("budget_note", ""),
        "notes": values.get("notes", ""),
        "confidence": float(values.get("confidence", 0.5)),
        "status": values.get("status", RequestStatus.received.value),
        "followup_round": int(values.get("followup_round", 0)),
        "created_at": now,
        "updated_at": now,
    }
    cols = ", ".join(row)
    marks = ", ".join("?" for _ in row)
    conn.execute(f"INSERT INTO requests ({cols}) VALUES ({marks})", tuple(row.values()))
    return get_request(conn, request_id)


def _request_from_row(row: sqlite3.Row) -> HelpRequest:
    data = dict(row)
    data["call_language_exact"] = bool(data["call_language_exact"])
    data["verification_required"] = bool(data.get("verification_required", 0))
    return HelpRequest(**data)


def get_request(conn: sqlite3.Connection, request_id: str) -> HelpRequest | None:
    row = conn.execute("SELECT * FROM requests WHERE id = ?", (request_id,)).fetchone()
    return _request_from_row(row) if row else None


def set_request_status(
    conn: sqlite3.Connection, request_id: str, status: RequestStatus
) -> None:
    conn.execute(
        "UPDATE requests SET status = ?, updated_at = ? WHERE id = ?",
        (status.value, utcnow(), request_id),
    )


def set_followup_round(conn: sqlite3.Connection, request_id: str, round_no: int) -> None:
    conn.execute(
        "UPDATE requests SET followup_round = ?, updated_at = ? WHERE id = ?",
        (round_no, utcnow(), request_id),
    )


def update_request_fields(conn: sqlite3.Connection, request_id: str, **fields) -> None:
    if not fields:
        return
    fields["updated_at"] = utcnow()
    assignments = ", ".join(f"{k} = ?" for k in fields)
    conn.execute(
        f"UPDATE requests SET {assignments} WHERE id = ?",
        (*fields.values(), request_id),
    )


# --------------------------------------------------------------------------
# providers
# --------------------------------------------------------------------------


def upsert_provider(conn: sqlite3.Connection, values: dict) -> Provider:
    existing = None
    if values.get("id"):
        existing = get_provider(conn, values["id"])
    elif values.get("phone"):
        row = conn.execute(
            "SELECT * FROM providers WHERE phone = ?", (values["phone"],)
        ).fetchone()
        existing = _provider_from_row(row) if row else None

    if existing:
        merged = existing.model_dump()
        merged.update({k: v for k, v in values.items() if v is not None})
        conn.execute(
            """UPDATE providers SET name=?, phone=?, kind=?, services=?, languages=?,
                   area=?, city=?, active=?, priority=? WHERE id=?""",
            (
                merged["name"],
                merged["phone"],
                merged["kind"],
                dumps(merged["services"]),
                dumps(merged["languages"]),
                merged["area"],
                merged["city"],
                int(bool(merged["active"])),
                int(merged["priority"]),
                existing.id,
            ),
        )
        return get_provider(conn, existing.id)

    provider_id = values.get("id") or new_id("prov")
    conn.execute(
        """INSERT INTO providers (id, name, phone, kind, services, languages, area,
               city, active, priority, confirmed_count, declined_count, created_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,0,0,?)""",
        (
            provider_id,
            values["name"],
            values["phone"],
            values.get("kind", "worker"),
            dumps(values.get("services", [])),
            dumps(values.get("languages", [])),
            values.get("area", ""),
            values.get("city", ""),
            int(bool(values.get("active", True))),
            int(values.get("priority", 100)),
            utcnow(),
        ),
    )
    return get_provider(conn, provider_id)


def _provider_from_row(row: sqlite3.Row) -> Provider:
    data = dict(row)
    data["services"] = loads(data["services"], [])
    data["languages"] = loads(data["languages"], [])
    data["active"] = bool(data["active"])
    return Provider(**data)


def get_provider(conn: sqlite3.Connection, provider_id: str) -> Provider | None:
    row = conn.execute("SELECT * FROM providers WHERE id = ?", (provider_id,)).fetchone()
    return _provider_from_row(row) if row else None


def list_providers(conn: sqlite3.Connection, active_only: bool = True) -> list[Provider]:
    sql = "SELECT * FROM providers"
    if active_only:
        sql += " WHERE active = 1"
    sql += " ORDER BY priority ASC, confirmed_count DESC"
    return [_provider_from_row(r) for r in conn.execute(sql).fetchall()]


def note_provider_outcome(conn: sqlite3.Connection, provider_id: str, confirmed: bool) -> None:
    column = "confirmed_count" if confirmed else "declined_count"
    conn.execute(
        f"UPDATE providers SET {column} = {column} + 1, last_contacted_at = ? WHERE id = ?",
        (utcnow(), provider_id),
    )


# --------------------------------------------------------------------------
# call attempts
# --------------------------------------------------------------------------


def _attempt_from_row(row: sqlite3.Row) -> CallAttempt:
    data = dict(row)
    data["result"] = loads(data["result"], {})
    data["transcript"] = loads(data["transcript"], [])
    data["error"] = loads(data["error"], None)
    return CallAttempt(**data)


def insert_attempt(conn: sqlite3.Connection, values: dict) -> CallAttempt:
    now = utcnow()
    attempt_id = values.get("id") or new_id("att")
    conn.execute(
        """INSERT INTO call_attempts (id, request_id, provider_id, round_no, attempt_no,
               idempotency_key, rail, status, created_at, updated_at)
           VALUES (?,?,?,?,?,?,?,?,?,?)""",
        (
            attempt_id,
            values["request_id"],
            values["provider_id"],
            int(values.get("round_no", 0)),
            int(values.get("attempt_no", 1)),
            values["idempotency_key"],
            values.get("rail", "simulated"),
            values.get("status", AttemptStatus.queued.value),
            now,
            now,
        ),
    )
    return get_attempt(conn, attempt_id)


def get_attempt(conn: sqlite3.Connection, attempt_id: str) -> CallAttempt | None:
    row = conn.execute("SELECT * FROM call_attempts WHERE id = ?", (attempt_id,)).fetchone()
    return _attempt_from_row(row) if row else None


def list_attempts(conn: sqlite3.Connection, request_id: str) -> list[CallAttempt]:
    rows = conn.execute(
        "SELECT * FROM call_attempts WHERE request_id = ? ORDER BY created_at ASC",
        (request_id,),
    ).fetchall()
    return [_attempt_from_row(r) for r in rows]


def update_attempt(conn: sqlite3.Connection, attempt_id: str, **fields) -> None:
    if not fields:
        return
    prepared = {}
    for key, value in fields.items():
        if key in {"result", "transcript", "error"}:
            prepared[key] = dumps(value) if value is not None else None
        elif isinstance(value, AttemptStatus):
            prepared[key] = value.value
        else:
            prepared[key] = value
    prepared["updated_at"] = utcnow()
    assignments = ", ".join(f"{k} = ?" for k in prepared)
    conn.execute(
        f"UPDATE call_attempts SET {assignments} WHERE id = ?",
        (*prepared.values(), attempt_id),
    )


def due_followups(conn: sqlite3.Connection, now_iso: str) -> list[CallAttempt]:
    rows = conn.execute(
        """SELECT * FROM call_attempts
           WHERE status IN ('no_answer','failed','declined')
             AND next_followup_at IS NOT NULL
             AND next_followup_at <= ?
           ORDER BY next_followup_at ASC""",
        (now_iso,),
    ).fetchall()
    return [_attempt_from_row(r) for r in rows]


# --------------------------------------------------------------------------
# bookings
# --------------------------------------------------------------------------


def upsert_booking(conn: sqlite3.Connection, booking: Booking) -> Booking:
    conn.execute(
        """INSERT INTO bookings (request_id, provider_id, worker_name, worker_phone,
               service_date, arrival_time, duration_hours, scope, frequency, rate_rupees,
               rate_basis, commission_rupees, replacement_days, police_verified,
               reference_name, confirmed_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
           ON CONFLICT(request_id) DO UPDATE SET
               provider_id=excluded.provider_id,
               worker_name=excluded.worker_name,
               worker_phone=excluded.worker_phone,
               service_date=excluded.service_date,
               arrival_time=excluded.arrival_time,
               duration_hours=excluded.duration_hours,
               scope=excluded.scope,
               frequency=excluded.frequency,
               rate_rupees=excluded.rate_rupees,
               rate_basis=excluded.rate_basis,
               commission_rupees=excluded.commission_rupees,
               replacement_days=excluded.replacement_days,
               police_verified=excluded.police_verified,
               reference_name=excluded.reference_name,
               confirmed_at=excluded.confirmed_at""",
        (
            booking.request_id,
            booking.provider_id,
            booking.worker_name,
            booking.worker_phone,
            booking.service_date,
            booking.arrival_time,
            booking.duration_hours,
            booking.scope,
            booking.frequency,
            booking.rate_rupees,
            booking.rate_basis,
            booking.commission_rupees,
            booking.replacement_days,
            None if booking.police_verified is None else int(booking.police_verified),
            booking.reference_name,
            booking.confirmed_at,
        ),
    )
    return get_booking(conn, booking.request_id)


def get_booking(conn: sqlite3.Connection, request_id: str) -> Booking | None:
    row = conn.execute(
        "SELECT * FROM bookings WHERE request_id = ?", (request_id,)
    ).fetchone()
    if not row:
        return None
    data = dict(row)
    if data.get("police_verified") is not None:
        data["police_verified"] = bool(data["police_verified"])
    return Booking(**data)


# --------------------------------------------------------------------------
# outbox
# --------------------------------------------------------------------------


def add_outbox(conn: sqlite3.Connection, values: dict) -> OutboxMessage:
    message_id = new_id("msg")
    conn.execute(
        """INSERT INTO outbox (id, request_id, to_phone, channel, language, body,
               status, created_at, household_id, shift_id, recipient_role, kind, hold_until)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            message_id,
            values.get("request_id") or "",
            values["to_phone"],
            values.get("channel", "whatsapp"),
            values["language"],
            values["body"],
            values.get("status", "pending"),
            utcnow(),
            values.get("household_id", ""),
            values.get("shift_id", ""),
            values.get("recipient_role", "household"),
            values.get("kind", "confirmation"),
            values.get("hold_until"),
        ),
    )
    return get_outbox(conn, message_id)


def due_outbox(conn: sqlite3.Connection, now_iso: str) -> list[OutboxMessage]:
    """Messages that were held for a wake window and are now allowed out."""
    rows = conn.execute(
        """SELECT * FROM outbox
           WHERE status = 'held' AND hold_until IS NOT NULL AND hold_until <= ?
           ORDER BY created_at ASC""",
        (now_iso,),
    ).fetchall()
    return [OutboxMessage(**dict(r)) for r in rows]


def supersede_shift_messages(
    conn: sqlite3.Connection, shift_id: str, *, role: str = "parent", reason: str = "superseded"
) -> int:
    """Cancel messages that have not gone out, so the parent gets one clean card.

    A held card for a shift that later dropped, or for a worker who was then
    replaced, must not arrive. One clean message is the whole promise to the
    parent, and it is only true if the older ones are withdrawn.
    """
    cursor = conn.execute(
        """UPDATE outbox SET status = 'cancelled', error = ?
           WHERE shift_id = ? AND recipient_role = ? AND status IN ('held', 'pending')""",
        (reason, shift_id, role),
    )
    return cursor.rowcount


def list_shift_outbox(conn: sqlite3.Connection, shift_id: str) -> list[OutboxMessage]:
    rows = conn.execute(
        "SELECT * FROM outbox WHERE shift_id = ? ORDER BY created_at ASC", (shift_id,)
    ).fetchall()
    return [OutboxMessage(**dict(r)) for r in rows]


def get_outbox(conn: sqlite3.Connection, message_id: str) -> OutboxMessage | None:
    row = conn.execute("SELECT * FROM outbox WHERE id = ?", (message_id,)).fetchone()
    return OutboxMessage(**dict(row)) if row else None


def list_outbox(conn: sqlite3.Connection, request_id: str) -> list[OutboxMessage]:
    rows = conn.execute(
        "SELECT * FROM outbox WHERE request_id = ? ORDER BY created_at ASC", (request_id,)
    ).fetchall()
    return [OutboxMessage(**dict(r)) for r in rows]


def mark_outbox_sent(conn: sqlite3.Connection, message_id: str, error: str | None = None) -> None:
    conn.execute(
        "UPDATE outbox SET status = ?, sent_at = ?, error = ? WHERE id = ?",
        ("failed" if error else "sent", utcnow() if not error else None, error, message_id),
    )


# --------------------------------------------------------------------------
# webhook de-duplication and translation cache
# --------------------------------------------------------------------------


def record_webhook_event(conn: sqlite3.Connection, event_id: str, payload: dict) -> bool:
    """Return True when this event is new, False when it is a redelivery."""
    try:
        conn.execute(
            "INSERT INTO webhook_events (id, received_at, payload) VALUES (?,?,?)",
            (event_id, utcnow(), dumps(payload)),
        )
        return True
    except sqlite3.IntegrityError:
        return False


def get_cached_translation(conn: sqlite3.Connection, source_hash: str) -> str | None:
    row = conn.execute(
        "SELECT text FROM translation_cache WHERE source_hash = ?", (source_hash,)
    ).fetchone()
    return row["text"] if row else None


def cache_translation(
    conn: sqlite3.Connection, source_hash: str, target_language: str, text: str
) -> None:
    conn.execute(
        """INSERT OR REPLACE INTO translation_cache (source_hash, target_language, text, created_at)
           VALUES (?,?,?,?)""",
        (source_hash, target_language, text, utcnow()),
    )


def list_requests_by_status(
    conn: sqlite3.Connection, status: RequestStatus
) -> list[HelpRequest]:
    rows = conn.execute(
        "SELECT * FROM requests WHERE status = ? ORDER BY created_at ASC",
        (status.value,),
    ).fetchall()
    return [_request_from_row(r) for r in rows]


# --------------------------------------------------------------------------
# households, the people we speak to, the bench
# --------------------------------------------------------------------------


def upsert_household(conn: sqlite3.Connection, values: dict) -> Household:
    household_id = values.get("id") or new_id("hh")
    existing = get_household(conn, household_id)
    now = utcnow()
    if existing:
        fields = {k: v for k, v in values.items() if k != "id"}
        if fields:
            assignments = ", ".join(f"{key} = ?" for key in fields)
            conn.execute(
                f"UPDATE households SET {assignments} WHERE id = ?",
                (*fields.values(), household_id),
            )
    else:
        conn.execute(
            """INSERT INTO households (id, name, address, short_address, area, city, timezone,
                   language, agency_fallback, region, created_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (
                household_id,
                values.get("name", ""),
                values.get("address", ""),
                values.get("short_address", ""),
                values.get("area", ""),
                values.get("city", ""),
                values.get("timezone", "Asia/Kolkata"),
                values.get("language", "hi-IN"),
                values.get("agency_fallback", "ask"),
                values.get("region", ""),
                now,
            ),
        )
    return get_household(conn, household_id)


def list_households(conn: sqlite3.Connection) -> list[Household]:
    rows = conn.execute("SELECT * FROM households ORDER BY created_at ASC").fetchall()
    return [Household(**dict(r)) for r in rows]


def get_household(conn: sqlite3.Connection, household_id: str) -> Household | None:
    row = conn.execute("SELECT * FROM households WHERE id = ?", (household_id,)).fetchone()
    return Household(**dict(row)) if row else None


def upsert_contact(conn: sqlite3.Connection, values: dict) -> Contact:
    contact_id = values.get("id") or new_id("ct")
    existing = get_contact(conn, values["household_id"], values["role"])
    payload = (
        values.get("name", ""),
        values["phone"],
        values.get("language", "hi-IN"),
        values.get("timezone", "Asia/Kolkata"),
        values.get("wake_start", "07:30"),
        values.get("wake_end", "08:00"),
        int(bool(values.get("voice_note", True))),
    )
    if existing:
        conn.execute(
            """UPDATE contacts SET name = ?, phone = ?, language = ?, timezone = ?,
                   wake_start = ?, wake_end = ?, voice_note = ? WHERE id = ?""",
            (*payload, existing.id),
        )
        return get_contact(conn, values["household_id"], values["role"])
    conn.execute(
        """INSERT INTO contacts (id, household_id, role, name, phone, language, timezone,
               wake_start, wake_end, voice_note, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
        (contact_id, values["household_id"], values["role"], *payload, utcnow()),
    )
    return get_contact(conn, values["household_id"], values["role"])


def get_contact(conn: sqlite3.Connection, household_id: str, role: str) -> Contact | None:
    row = conn.execute(
        "SELECT * FROM contacts WHERE household_id = ? AND role = ?", (household_id, role)
    ).fetchone()
    if not row:
        return None
    data = dict(row)
    data["voice_note"] = bool(data["voice_note"])
    return Contact(**data)


def list_contacts(conn: sqlite3.Connection, household_id: str) -> list[Contact]:
    rows = conn.execute(
        "SELECT * FROM contacts WHERE household_id = ?", (household_id,)
    ).fetchall()
    out = []
    for row in rows:
        data = dict(row)
        data["voice_note"] = bool(data["voice_note"])
        out.append(Contact(**data))
    return out


def upsert_household_worker(conn: sqlite3.Connection, values: dict) -> HouseholdWorker:
    worker_id = values.get("id") or new_id("hw")
    existing = conn.execute(
        "SELECT * FROM household_workers WHERE household_id = ? AND phone = ?",
        (values["household_id"], values["phone"]),
    ).fetchone()
    if existing:
        conn.execute(
            """UPDATE household_workers SET name = ?, kind = ?, language = ?, notes = ?,
                   priority = ? WHERE id = ?""",
            (
                values.get("name", ""),
                values.get("kind", "regular"),
                values.get("language", ""),
                values.get("notes", ""),
                int(values.get("priority", 100)),
                existing["id"],
            ),
        )
        return get_household_worker(conn, existing["id"])
    conn.execute(
        """INSERT INTO household_workers (id, household_id, name, phone, kind, language,
               notes, priority, created_at) VALUES (?,?,?,?,?,?,?,?,?)""",
        (
            worker_id,
            values["household_id"],
            values.get("name", ""),
            values["phone"],
            values.get("kind", "regular"),
            values.get("language", ""),
            values.get("notes", ""),
            int(values.get("priority", 100)),
            utcnow(),
        ),
    )
    return get_household_worker(conn, worker_id)


def get_household_worker(conn: sqlite3.Connection, worker_id: str) -> HouseholdWorker | None:
    row = conn.execute("SELECT * FROM household_workers WHERE id = ?", (worker_id,)).fetchone()
    return HouseholdWorker(**dict(row)) if row else None


def list_household_workers(
    conn: sqlite3.Connection, household_id: str, kind: str | None = None
) -> list[HouseholdWorker]:
    if kind:
        rows = conn.execute(
            """SELECT * FROM household_workers WHERE household_id = ? AND kind = ?
               ORDER BY priority ASC, last_confirmed_at DESC""",
            (household_id, kind),
        ).fetchall()
    else:
        rows = conn.execute(
            """SELECT * FROM household_workers WHERE household_id = ?
               ORDER BY priority ASC, last_confirmed_at DESC""",
            (household_id,),
        ).fetchall()
    return [HouseholdWorker(**dict(r)) for r in rows]


# --------------------------------------------------------------------------
# shifts
# --------------------------------------------------------------------------

SHIFT_COLUMNS = (
    "id", "request_id", "household_id", "service_date", "arrival_at", "arrival_clock",
    "duration_hours", "scope", "worker_name", "worker_phone", "worker_kind", "reference_name",
    "status", "eta_at", "substitute_name", "substitute_phone", "notes", "pulse_at",
    "pulse_retry_at", "escalate_at", "checkin_at", "verify_retry_at", "parent_notified_at",
    "child_notified_at", "docket_id", "service", "scope_includes", "scope_excludes",
    "mode", "end_clock", "anchors", "anchor_checked", "rest_included", "rest_clock",
    "rest_hours", "lunch_at_house", "awake_watch", "coverage_for", "courtesy",
    "created_at", "updated_at",
)


def insert_shift(conn: sqlite3.Connection, values: dict) -> Shift:
    shift_id = values.get("id") or new_id("shift")
    now = utcnow()
    payload = {
        "id": shift_id,
        "request_id": values.get("request_id"),
        "household_id": values["household_id"],
        "service_date": values["service_date"],
        "arrival_at": values["arrival_at"],
        "arrival_clock": values["arrival_clock"],
        "duration_hours": float(values.get("duration_hours", 2)),
        "scope": values.get("scope", ""),
        "worker_name": values.get("worker_name", ""),
        "worker_phone": values.get("worker_phone", ""),
        "worker_kind": values.get("worker_kind", "regular"),
        "reference_name": values.get("reference_name", ""),
        "status": values.get("status", ShiftStatus.planned.value),
        "eta_at": values.get("eta_at"),
        "substitute_name": values.get("substitute_name", ""),
        "substitute_phone": values.get("substitute_phone", ""),
        "notes": values.get("notes", ""),
        "pulse_at": values.get("pulse_at"),
        "pulse_retry_at": values.get("pulse_retry_at"),
        "escalate_at": values.get("escalate_at"),
        "checkin_at": values.get("checkin_at"),
        "verify_retry_at": values.get("verify_retry_at"),
        "parent_notified_at": None,
        "child_notified_at": None,
        "docket_id": values.get("docket_id", ""),
        "service": values.get("service", ""),
        "scope_includes": dumps(values.get("scope_includes", [])),
        "scope_excludes": dumps(values.get("scope_excludes", [])),
        "mode": values.get("mode", "task"),
        "end_clock": values.get("end_clock", ""),
        "anchors": dumps([a.model_dump() if hasattr(a, "model_dump") else a
                          for a in (values.get("anchors") or [])]),
        "anchor_checked": dumps(values.get("anchor_checked", [])),
        "rest_included": int(bool(values.get("rest_included", False))),
        "rest_clock": values.get("rest_clock", ""),
        "rest_hours": float(values.get("rest_hours", 0) or 0),
        "lunch_at_house": int(bool(values.get("lunch_at_house", False))),
        "awake_watch": int(bool(values.get("awake_watch", False))),
        "coverage_for": values.get("coverage_for", ""),
        "courtesy": int(bool(values.get("courtesy", False))),
        "created_at": now,
        "updated_at": now,
    }
    placeholders = ",".join("?" for _ in SHIFT_COLUMNS)
    conn.execute(
        f"INSERT INTO shifts ({','.join(SHIFT_COLUMNS)}) VALUES ({placeholders})",
        tuple(payload[column] for column in SHIFT_COLUMNS),
    )
    return get_shift(conn, shift_id)


def get_shift(conn: sqlite3.Connection, shift_id: str) -> Shift | None:
    row = conn.execute("SELECT * FROM shifts WHERE id = ?", (shift_id,)).fetchone()
    return _shift(row) if row else None


def _shift(row) -> Shift:
    data = dict(row)
    data["scope_includes"] = loads(data.get("scope_includes"), [])
    data["scope_excludes"] = loads(data.get("scope_excludes"), [])
    data["anchors"] = loads(data.get("anchors"), [])
    data["anchor_checked"] = loads(data.get("anchor_checked"), [])
    for flag in ("courtesy", "rest_included", "lunch_at_house", "awake_watch"):
        data[flag] = bool(data.get(flag))
    return Shift(**data)


def update_shift(conn: sqlite3.Connection, shift_id: str, **fields) -> Shift:
    # lists and dicts are JSON columns: the caller should not have to know that
    fields = {key: dumps(value) if isinstance(value, (list, dict)) else value
              for key, value in fields.items()}
    if fields:
        assignments = ", ".join(f"{key} = ?" for key in fields)
        conn.execute(
            f"UPDATE shifts SET {assignments}, updated_at = ? WHERE id = ?",
            (*fields.values(), utcnow(), shift_id),
        )
    return get_shift(conn, shift_id)


def list_shifts(conn: sqlite3.Connection, statuses: tuple[str, ...] | None = None) -> list[Shift]:
    if statuses:
        marks = ",".join("?" for _ in statuses)
        rows = conn.execute(
            f"SELECT * FROM shifts WHERE status IN ({marks}) ORDER BY arrival_at ASC", statuses
        ).fetchall()
    else:
        rows = conn.execute("SELECT * FROM shifts ORDER BY arrival_at ASC").fetchall()
    return [_shift(r) for r in rows]


def list_shifts_on(conn: sqlite3.Connection, household_id: str, service_date: str) -> list[Shift]:
    rows = conn.execute(
        "SELECT * FROM shifts WHERE household_id = ? AND service_date = ? ORDER BY arrival_clock ASC",
        (household_id, service_date),
    ).fetchall()
    return [_shift(r) for r in rows]


def shift_for_docket(conn: sqlite3.Connection, docket_id: str, service_date: str) -> Shift | None:
    row = conn.execute(
        "SELECT * FROM shifts WHERE docket_id = ? AND service_date = ?", (docket_id, service_date)
    ).fetchone()
    return _shift(row) if row else None


def list_household_shifts(conn: sqlite3.Connection, household_id: str) -> list[Shift]:
    rows = conn.execute(
        "SELECT * FROM shifts WHERE household_id = ? ORDER BY arrival_at DESC", (household_id,)
    ).fetchall()
    return [_shift(r) for r in rows]


def add_shift_event(conn: sqlite3.Connection, shift_id: str, kind: str, detail: dict) -> None:
    conn.execute(
        "INSERT INTO shift_events (id, shift_id, at, kind, detail) VALUES (?,?,?,?,?)",
        (new_id("ev"), shift_id, utcnow(), kind, dumps(detail)),
    )


def list_shift_events(conn: sqlite3.Connection, shift_id: str) -> list[dict]:
    rows = conn.execute(
        "SELECT * FROM shift_events WHERE shift_id = ? ORDER BY at ASC", (shift_id,)
    ).fetchall()
    return [{**dict(row), "detail": loads(row["detail"], {})} for row in rows]


# --------------------------------------------------------------------------
# the docket: recurring rhythms, the dependency matrix, the reciprocity ledger
# --------------------------------------------------------------------------


def upsert_docket(conn: sqlite3.Connection, values: dict) -> Docket:
    docket_id = values.get("id") or new_id("dk")
    existing = get_docket(conn, docket_id)
    payload = (
        values.get("service", "bartan"),
        values.get("worker_name", ""),
        values.get("worker_phone", ""),
        values.get("worker_role", ""),
        dumps(values.get("days", [])),
        values.get("mode", "task"),
        values.get("start_clock", "07:00"),
        values.get("end_clock", ""),
        float(values.get("duration_hours", 1.5)),
        values.get("after_service", ""),
        dumps([a.model_dump() if hasattr(a, "model_dump") else a
               for a in (values.get("anchors") or [])]),
        int(bool(values.get("rest_included", False))),
        values.get("rest_clock", ""),
        float(values.get("rest_hours", 0) or 0),
        int(bool(values.get("lunch_at_house", False))),
        int(bool(values.get("awake_watch", False))),
        values.get("region", ""),
        values.get("scope", ""),
        dumps(values.get("scope_includes", [])),
        dumps(values.get("scope_excludes", [])),
        dumps(values.get("heavy_days", {})),
        values.get("language", ""),
        int(bool(values.get("active", True))),
    )
    if existing:
        conn.execute(
            """UPDATE dockets SET service = ?, worker_name = ?, worker_phone = ?, worker_role = ?,
                   days = ?, mode = ?, start_clock = ?, end_clock = ?, duration_hours = ?,
                   after_service = ?, anchors = ?, rest_included = ?, rest_clock = ?,
                   rest_hours = ?, lunch_at_house = ?, awake_watch = ?, region = ?, scope = ?,
                   scope_includes = ?, scope_excludes = ?, heavy_days = ?, language = ?,
                   active = ? WHERE id = ?""",
            (*payload, docket_id),
        )
    else:
        conn.execute(
            """INSERT INTO dockets (id, household_id, service, worker_name, worker_phone,
                   worker_role, days, mode, start_clock, end_clock, duration_hours,
                   after_service, anchors, rest_included, rest_clock, rest_hours,
                   lunch_at_house, awake_watch, region, scope, scope_includes,
                   scope_excludes, heavy_days, language, active, created_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (docket_id, values["household_id"], *payload, utcnow()),
        )
    return get_docket(conn, docket_id)


def _docket(row) -> Docket:
    data = dict(row)
    data["days"] = loads(data.get("days"), [])
    data["scope_includes"] = loads(data.get("scope_includes"), [])
    data["scope_excludes"] = loads(data.get("scope_excludes"), [])
    data["heavy_days"] = loads(data.get("heavy_days"), {})
    data["anchors"] = loads(data.get("anchors"), [])
    for flag in ("rest_included", "lunch_at_house", "awake_watch", "active"):
        data[flag] = bool(data.get(flag))
    return Docket(**data)


def get_docket(conn: sqlite3.Connection, docket_id: str) -> Docket | None:
    row = conn.execute("SELECT * FROM dockets WHERE id = ?", (docket_id,)).fetchone()
    return _docket(row) if row else None


def list_dockets(conn: sqlite3.Connection, household_id: str, active_only: bool = True) -> list[Docket]:
    clause = " AND active = 1" if active_only else ""
    rows = conn.execute(
        f"SELECT * FROM dockets WHERE household_id = ?{clause} ORDER BY start_clock ASC",
        (household_id,),
    ).fetchall()
    return [_docket(r) for r in rows]


def upsert_coverage_rule(conn: sqlite3.Connection, values: dict) -> CoverageRule:
    rule_id = values.get("id") or new_id("cr")
    existing = get_coverage_rule(conn, rule_id)
    payload = (
        values["when_service"],
        values["then_service"],
        dumps(values.get("scope_add", [])),
        dumps(values.get("scope_remove", [])),
        values.get("note", ""),
        int(bool(values.get("active", True))),
    )
    if existing:
        conn.execute(
            """UPDATE coverage_rules SET when_service = ?, then_service = ?, scope_add = ?,
                   scope_remove = ?, note = ?, active = ? WHERE id = ?""",
            (*payload, rule_id),
        )
    else:
        conn.execute(
            """INSERT INTO coverage_rules (id, household_id, when_service, then_service,
                   scope_add, scope_remove, note, active, created_at) VALUES (?,?,?,?,?,?,?,?,?)""",
            (rule_id, values["household_id"], *payload, utcnow()),
        )
    return get_coverage_rule(conn, rule_id)


def _rule(row) -> CoverageRule:
    data = dict(row)
    data["scope_add"] = loads(data.get("scope_add"), [])
    data["scope_remove"] = loads(data.get("scope_remove"), [])
    data["active"] = bool(data.get("active"))
    return CoverageRule(**data)


def get_coverage_rule(conn: sqlite3.Connection, rule_id: str) -> CoverageRule | None:
    row = conn.execute("SELECT * FROM coverage_rules WHERE id = ?", (rule_id,)).fetchone()
    return _rule(row) if row else None


def list_coverage_rules(conn: sqlite3.Connection, household_id: str) -> list[CoverageRule]:
    rows = conn.execute(
        "SELECT * FROM coverage_rules WHERE household_id = ? AND active = 1", (household_id,)
    ).fetchall()
    return [_rule(r) for r in rows]


def add_coverage(conn: sqlite3.Connection, values: dict) -> Coverage:
    coverage_id = values.get("id") or new_id("cov")
    conn.execute(
        """INSERT INTO coverages (id, household_id, shift_id, service, service_date,
               covering_name, covering_phone, covering_for_name, covering_for_phone,
               paid, amount, owed_back_to, note, created_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (
            coverage_id,
            values["household_id"],
            values.get("shift_id", ""),
            values.get("service", ""),
            values.get("service_date", ""),
            values.get("covering_name", ""),
            values.get("covering_phone", ""),
            values.get("covering_for_name", ""),
            values.get("covering_for_phone", ""),
            int(bool(values.get("paid", False))),
            float(values.get("amount", 0) or 0),
            values.get("owed_back_to", ""),
            values.get("note", ""),
            utcnow(),
        ),
    )
    return get_coverage(conn, coverage_id)


def _coverage(row) -> Coverage:
    data = dict(row)
    data["paid"] = bool(data.get("paid"))
    return Coverage(**data)


def get_coverage(conn: sqlite3.Connection, coverage_id: str) -> Coverage | None:
    row = conn.execute("SELECT * FROM coverages WHERE id = ?", (coverage_id,)).fetchone()
    return _coverage(row) if row else None


def list_coverages(conn: sqlite3.Connection, household_id: str) -> list[Coverage]:
    rows = conn.execute(
        "SELECT * FROM coverages WHERE household_id = ? ORDER BY service_date DESC", (household_id,)
    ).fetchall()
    return [_coverage(r) for r in rows]


def favours_owed_to(conn: sqlite3.Connection, household_id: str, phone: str) -> int:
    """How many unpaid favours this person is holding over the house.

    This is the reciprocity ledger doing its job: the person who covered for
    someone else gets asked first when the next gap opens.
    """
    row = conn.execute(
        """SELECT COUNT(*) AS n FROM coverages
           WHERE household_id = ? AND owed_back_to = ? AND paid = 0""",
        (household_id, phone),
    ).fetchone()
    return int(row["n"]) if row else 0


def add_leave(conn: sqlite3.Connection, values: dict) -> LeaveRequest:
    leave_id = values.get("id") or new_id("lv")
    conn.execute(
        """INSERT INTO leaves (id, household_id, worker_name, worker_phone, service,
               start_date, end_date, reason, source, handled_at, created_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
        (
            leave_id,
            values["household_id"],
            values.get("worker_name", ""),
            values.get("worker_phone", ""),
            values.get("service", ""),
            values["start_date"],
            values.get("end_date") or values["start_date"],
            values.get("reason", ""),
            values.get("source", "call"),
            None,
            utcnow(),
        ),
    )
    return get_leave(conn, leave_id)


def get_leave(conn: sqlite3.Connection, leave_id: str) -> LeaveRequest | None:
    row = conn.execute("SELECT * FROM leaves WHERE id = ?", (leave_id,)).fetchone()
    return LeaveRequest(**dict(row)) if row else None


def list_leaves(
    conn: sqlite3.Connection, household_id: str, unhandled_only: bool = False
) -> list[LeaveRequest]:
    clause = " AND handled_at IS NULL" if unhandled_only else ""
    rows = conn.execute(
        f"SELECT * FROM leaves WHERE household_id = ?{clause} ORDER BY start_date ASC",
        (household_id,),
    ).fetchall()
    return [LeaveRequest(**dict(r)) for r in rows]


def mark_leave_handled(conn: sqlite3.Connection, leave_id: str) -> None:
    conn.execute("UPDATE leaves SET handled_at = ? WHERE id = ?", (utcnow(), leave_id))


# --------------------------------------------------------------------------
# numbers, notify policy, calendar, disputes
# --------------------------------------------------------------------------


def insert_number(conn: sqlite3.Connection, values: dict) -> dict:
    now = utcnow()
    row = {
        "id": values.get("id") or new_id("num"),
        "household_id": values["household_id"],
        "e164": values["e164"],
        "provider": values.get("provider", "heyphony"),
        "provider_ref": values.get("provider_ref", ""),
        "forward_to": values.get("forward_to", ""),
        "forward_mode": values.get("forward_mode", "always"),
        "status": values.get("status", "active"),
        "owned_by": values.get("owned_by", "household"),
        "transferable": 1 if values.get("transferable", True) else 0,
        "created_at": now,
        "updated_at": now,
    }
    conn.execute(
        """INSERT INTO numbers (id, household_id, e164, provider, provider_ref,
               forward_to, forward_mode, status, owned_by, transferable,
               created_at, updated_at)
           VALUES (:id, :household_id, :e164, :provider, :provider_ref,
               :forward_to, :forward_mode, :status, :owned_by, :transferable,
               :created_at, :updated_at)""",
        row,
    )
    conn.commit()
    return get_number(conn, row["id"])


def get_number(conn: sqlite3.Connection, number_id: str) -> dict | None:
    cur = conn.execute("SELECT * FROM numbers WHERE id = ?", (number_id,))
    row = cur.fetchone()
    return dict(row) if row else None


def get_household_number(conn: sqlite3.Connection, household_id: str) -> dict | None:
    cur = conn.execute(
        "SELECT * FROM numbers WHERE household_id = ? ORDER BY created_at DESC LIMIT 1",
        (household_id,),
    )
    row = cur.fetchone()
    return dict(row) if row else None


def update_number(conn: sqlite3.Connection, number_id: str, **fields) -> dict | None:
    if not fields:
        return get_number(conn, number_id)
    fields["updated_at"] = utcnow()
    assignments = ", ".join(f"{key} = :{key}" for key in fields)
    params = dict(fields)
    params["id"] = number_id
    conn.execute(f"UPDATE numbers SET {assignments} WHERE id = :id", params)
    conn.commit()
    return get_number(conn, number_id)


def insert_call_event(conn: sqlite3.Connection, values: dict) -> dict:
    row = {
        "id": values.get("id") or new_id("cdr"),
        "number_id": values["number_id"],
        "household_id": values["household_id"],
        "direction": values["direction"],
        "from_e164": values.get("from_e164", ""),
        "to_e164": values.get("to_e164", ""),
        "started_at": values.get("started_at") or utcnow(),
        "duration_s": int(values.get("duration_s") or 0),
        "forwarded": 1 if values.get("forwarded") else 0,
        "provider_call_id": values.get("provider_call_id", ""),
        "raw": dumps(values.get("raw", {})),
    }
    conn.execute(
        """INSERT INTO call_events (id, number_id, household_id, direction,
               from_e164, to_e164, started_at, duration_s, forwarded,
               provider_call_id, raw)
           VALUES (:id, :number_id, :household_id, :direction, :from_e164,
               :to_e164, :started_at, :duration_s, :forwarded,
               :provider_call_id, :raw)""",
        row,
    )
    conn.commit()
    return {**row, "forwarded": bool(row["forwarded"])}


def list_call_events(conn: sqlite3.Connection, household_id: str, limit: int = 50) -> list[dict]:
    cur = conn.execute(
        "SELECT * FROM call_events WHERE household_id = ? ORDER BY started_at DESC LIMIT ?",
        (household_id, limit),
    )
    return [{**dict(row), "forwarded": bool(row["forwarded"])} for row in cur.fetchall()]


def get_notify_policy(conn: sqlite3.Connection, household_id: str) -> dict | None:
    cur = conn.execute("SELECT * FROM notify_policies WHERE household_id = ?", (household_id,))
    row = cur.fetchone()
    return dict(row) if row else None


def upsert_notify_policy(conn: sqlite3.Connection, household_id: str, values: dict) -> dict:
    current = get_notify_policy(conn, household_id) or {
        "card_to_role": "parent",
        "decisions_to_role": "child",
        "quiet_start": "21:00",
        "quiet_end": "07:30",
    }
    merged = {**current, **{k: v for k, v in values.items() if v is not None}}
    conn.execute(
        """INSERT INTO notify_policies (household_id, card_to_role, decisions_to_role,
               quiet_start, quiet_end, updated_at)
           VALUES (:household_id, :card_to_role, :decisions_to_role,
               :quiet_start, :quiet_end, :updated_at)
           ON CONFLICT(household_id) DO UPDATE SET
               card_to_role = excluded.card_to_role,
               decisions_to_role = excluded.decisions_to_role,
               quiet_start = excluded.quiet_start,
               quiet_end = excluded.quiet_end,
               updated_at = excluded.updated_at""",
        {
            "household_id": household_id,
            "card_to_role": merged["card_to_role"],
            "decisions_to_role": merged["decisions_to_role"],
            "quiet_start": merged["quiet_start"],
            "quiet_end": merged["quiet_end"],
            "updated_at": utcnow(),
        },
    )
    conn.commit()
    return get_notify_policy(conn, household_id)


def insert_calendar_event(conn: sqlite3.Connection, values: dict) -> dict:
    row = {
        "id": values.get("id") or new_id("cal"),
        "household_id": values["household_id"],
        "request_id": values.get("request_id", ""),
        "shift_id": values.get("shift_id", ""),
        "uid": values.get("uid") or f"{new_id('cal')}@sayhitobai.in",
        "summary": values["summary"],
        "starts_at": values["starts_at"],
        "ends_at": values["ends_at"],
        "location": values.get("location", ""),
        "description": values.get("description", ""),
        "created_at": utcnow(),
    }
    conn.execute(
        """INSERT INTO calendar_events (id, household_id, request_id, shift_id, uid,
               summary, starts_at, ends_at, location, description, created_at)
           VALUES (:id, :household_id, :request_id, :shift_id, :uid, :summary,
               :starts_at, :ends_at, :location, :description, :created_at)""",
        row,
    )
    conn.commit()
    return row


def list_calendar_events(conn: sqlite3.Connection, household_id: str, limit: int = 100) -> list[dict]:
    cur = conn.execute(
        "SELECT * FROM calendar_events WHERE household_id = ? ORDER BY starts_at ASC LIMIT ?",
        (household_id, limit),
    )
    return [dict(row) for row in cur.fetchall()]


def insert_dispute(conn: sqlite3.Connection, values: dict) -> dict:
    row = {
        "id": values.get("id") or new_id("dsp"),
        "household_id": values["household_id"],
        "request_id": values.get("request_id", ""),
        "shift_id": values.get("shift_id", ""),
        "kind": values["kind"],
        "raised_by": values["raised_by"],
        "detail": values.get("detail", ""),
        "agreed_amount": values.get("agreed_amount"),
        "claimed_amount": values.get("claimed_amount"),
        "status": "open",
        "resolution": "",
        "created_at": utcnow(),
        "resolved_at": "",
    }
    conn.execute(
        """INSERT INTO disputes (id, household_id, request_id, shift_id, kind,
               raised_by, detail, agreed_amount, claimed_amount, status,
               resolution, created_at, resolved_at)
           VALUES (:id, :household_id, :request_id, :shift_id, :kind, :raised_by,
               :detail, :agreed_amount, :claimed_amount, :status, :resolution,
               :created_at, :resolved_at)""",
        row,
    )
    conn.commit()
    return get_dispute(conn, row["id"])


def get_dispute(conn: sqlite3.Connection, dispute_id: str) -> dict | None:
    cur = conn.execute("SELECT * FROM disputes WHERE id = ?", (dispute_id,))
    row = cur.fetchone()
    return dict(row) if row else None


def list_disputes(conn: sqlite3.Connection, household_id: str, status: str | None = None) -> list[dict]:
    if status:
        cur = conn.execute(
            "SELECT * FROM disputes WHERE household_id = ? AND status = ? ORDER BY created_at DESC",
            (household_id, status),
        )
    else:
        cur = conn.execute(
            "SELECT * FROM disputes WHERE household_id = ? ORDER BY created_at DESC",
            (household_id,),
        )
    return [dict(row) for row in cur.fetchall()]


def resolve_dispute(conn: sqlite3.Connection, dispute_id: str, resolution: str, status: str = "resolved") -> dict | None:
    conn.execute(
        "UPDATE disputes SET status = ?, resolution = ?, resolved_at = ? WHERE id = ?",
        (status, resolution, utcnow(), dispute_id),
    )
    conn.commit()
    return get_dispute(conn, dispute_id)

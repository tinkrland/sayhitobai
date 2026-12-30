"""SQLite persistence. One file, WAL mode, JSON columns as TEXT.

SQLite is deliberate: the whole coordination loop is a few thousand rows a day,
and a single file keeps local development and tests honest. The repository layer
is the only place that touches SQL, so swapping to Postgres later is mechanical.
"""

from __future__ import annotations

import json
import os
import sqlite3
import uuid
from datetime import datetime, timezone

SCHEMA = """
CREATE TABLE IF NOT EXISTS requests (
    id TEXT PRIMARY KEY,
    household_id TEXT NOT NULL,
    contact_phone TEXT NOT NULL,
    household_language TEXT NOT NULL,
    call_locale TEXT NOT NULL,
    call_language_exact INTEGER NOT NULL DEFAULT 1,
    call_language_note TEXT NOT NULL DEFAULT '',
    raw_text TEXT NOT NULL DEFAULT '',
    transcript TEXT NOT NULL DEFAULT '',
    service_type TEXT NOT NULL,
    service_detail TEXT NOT NULL DEFAULT '',
    needed_date TEXT NOT NULL DEFAULT '',
    time_window TEXT NOT NULL DEFAULT '',
    duration_hours REAL NOT NULL DEFAULT 2.0,
    society TEXT NOT NULL DEFAULT '',
    flat TEXT NOT NULL DEFAULT '',
    area TEXT NOT NULL DEFAULT '',
    city TEXT NOT NULL DEFAULT '',
    pincode TEXT NOT NULL DEFAULT '',
    bhk TEXT NOT NULL DEFAULT '',
    bathrooms INTEGER NOT NULL DEFAULT 0,
    family_size INTEGER NOT NULL DEFAULT 0,
    frequency TEXT NOT NULL DEFAULT '',
    worker_type TEXT NOT NULL DEFAULT '',
    cooking_pref TEXT NOT NULL DEFAULT '',
    meals TEXT NOT NULL DEFAULT '',
    verification_required INTEGER NOT NULL DEFAULT 0,
    budget_note TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT '',
    confidence REAL NOT NULL DEFAULT 0.5,
    status TEXT NOT NULL,
    followup_round INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS providers (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    phone TEXT NOT NULL,
    kind TEXT NOT NULL,
    services TEXT NOT NULL DEFAULT '[]',
    languages TEXT NOT NULL DEFAULT '[]',
    area TEXT NOT NULL DEFAULT '',
    city TEXT NOT NULL DEFAULT '',
    active INTEGER NOT NULL DEFAULT 1,
    priority INTEGER NOT NULL DEFAULT 100,
    confirmed_count INTEGER NOT NULL DEFAULT 0,
    declined_count INTEGER NOT NULL DEFAULT 0,
    last_contacted_at TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS call_attempts (
    id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL,
    provider_id TEXT NOT NULL,
    round_no INTEGER NOT NULL DEFAULT 0,
    attempt_no INTEGER NOT NULL DEFAULT 1,
    idempotency_key TEXT NOT NULL UNIQUE,
    rail TEXT NOT NULL DEFAULT 'simulated',
    status TEXT NOT NULL,
    result TEXT NOT NULL DEFAULT '{}',
    transcript TEXT NOT NULL DEFAULT '[]',
    error TEXT,
    next_followup_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_attempts_request ON call_attempts(request_id);
CREATE INDEX IF NOT EXISTS idx_attempts_followup ON call_attempts(status, next_followup_at);

CREATE TABLE IF NOT EXISTS bookings (
    request_id TEXT PRIMARY KEY,
    provider_id TEXT NOT NULL,
    worker_name TEXT NOT NULL,
    worker_phone TEXT NOT NULL DEFAULT '',
    service_date TEXT NOT NULL,
    arrival_time TEXT NOT NULL,
    duration_hours REAL NOT NULL,
    scope TEXT NOT NULL DEFAULT '',
    frequency TEXT NOT NULL DEFAULT '',
    rate_rupees REAL,
    rate_basis TEXT NOT NULL DEFAULT '',
    commission_rupees REAL,
    replacement_days REAL,
    police_verified INTEGER,
    reference_name TEXT NOT NULL DEFAULT '',
    confirmed_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS outbox (
    id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL,
    to_phone TEXT NOT NULL,
    channel TEXT NOT NULL DEFAULT 'whatsapp',
    language TEXT NOT NULL,
    body TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    created_at TEXT NOT NULL,
    sent_at TEXT,
    error TEXT
);

CREATE INDEX IF NOT EXISTS idx_outbox_request ON outbox(request_id);

CREATE TABLE IF NOT EXISTS households (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL DEFAULT '',
    address TEXT NOT NULL DEFAULT '',
    short_address TEXT NOT NULL DEFAULT '',
    area TEXT NOT NULL DEFAULT '',
    city TEXT NOT NULL DEFAULT '',
    timezone TEXT NOT NULL DEFAULT 'Asia/Kolkata',
    language TEXT NOT NULL DEFAULT 'hi-IN',
    agency_fallback TEXT NOT NULL DEFAULT 'ask',
    region TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS contacts (
    id TEXT PRIMARY KEY,
    household_id TEXT NOT NULL,
    role TEXT NOT NULL,
    name TEXT NOT NULL DEFAULT '',
    phone TEXT NOT NULL,
    language TEXT NOT NULL DEFAULT 'hi-IN',
    timezone TEXT NOT NULL DEFAULT 'Asia/Kolkata',
    wake_start TEXT NOT NULL DEFAULT '07:30',
    wake_end TEXT NOT NULL DEFAULT '08:00',
    voice_note INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_contacts_household ON contacts(household_id);
CREATE UNIQUE INDEX IF NOT EXISTS idx_contacts_role ON contacts(household_id, role);

CREATE TABLE IF NOT EXISTS household_workers (
    id TEXT PRIMARY KEY,
    household_id TEXT NOT NULL,
    name TEXT NOT NULL DEFAULT '',
    phone TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT 'regular',
    language TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT '',
    priority INTEGER NOT NULL DEFAULT 100,
    last_confirmed_at TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_workers_household ON household_workers(household_id);

CREATE TABLE IF NOT EXISTS shifts (
    id TEXT PRIMARY KEY,
    request_id TEXT,
    household_id TEXT NOT NULL,
    service_date TEXT NOT NULL,
    arrival_at TEXT NOT NULL,
    arrival_clock TEXT NOT NULL,
    duration_hours REAL NOT NULL DEFAULT 2,
    scope TEXT NOT NULL DEFAULT '',
    worker_name TEXT NOT NULL DEFAULT '',
    worker_phone TEXT NOT NULL DEFAULT '',
    worker_kind TEXT NOT NULL DEFAULT 'regular',
    reference_name TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'planned',
    eta_at TEXT,
    substitute_name TEXT NOT NULL DEFAULT '',
    substitute_phone TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT '',
    pulse_at TEXT,
    pulse_retry_at TEXT,
    escalate_at TEXT,
    checkin_at TEXT,
    verify_retry_at TEXT,
    parent_notified_at TEXT,
    child_notified_at TEXT,
    docket_id TEXT NOT NULL DEFAULT '',
    service TEXT NOT NULL DEFAULT '',
    mode TEXT NOT NULL DEFAULT 'task',
    end_clock TEXT NOT NULL DEFAULT '',
    anchors TEXT NOT NULL DEFAULT '[]',
    anchor_checked TEXT NOT NULL DEFAULT '[]',
    rest_included INTEGER NOT NULL DEFAULT 0,
    rest_clock TEXT NOT NULL DEFAULT '',
    rest_hours REAL NOT NULL DEFAULT 0,
    lunch_at_house INTEGER NOT NULL DEFAULT 0,
    awake_watch INTEGER NOT NULL DEFAULT 0,
    scope_includes TEXT NOT NULL DEFAULT '[]',
    scope_excludes TEXT NOT NULL DEFAULT '[]',
    coverage_for TEXT NOT NULL DEFAULT '',
    courtesy INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_shifts_status ON shifts(status);
CREATE INDEX IF NOT EXISTS idx_shifts_household ON shifts(household_id);

CREATE TABLE IF NOT EXISTS dockets (
    id TEXT PRIMARY KEY,
    household_id TEXT NOT NULL,
    service TEXT NOT NULL DEFAULT 'bartan',
    worker_name TEXT NOT NULL DEFAULT '',
    worker_phone TEXT NOT NULL DEFAULT '',
    worker_role TEXT NOT NULL DEFAULT '',
    days TEXT NOT NULL DEFAULT '[]',
    mode TEXT NOT NULL DEFAULT 'task',
    start_clock TEXT NOT NULL DEFAULT '07:00',
    end_clock TEXT NOT NULL DEFAULT '',
    duration_hours REAL NOT NULL DEFAULT 1.5,
    after_service TEXT NOT NULL DEFAULT '',
    anchors TEXT NOT NULL DEFAULT '[]',
    rest_included INTEGER NOT NULL DEFAULT 0,
    rest_clock TEXT NOT NULL DEFAULT '',
    rest_hours REAL NOT NULL DEFAULT 0,
    lunch_at_house INTEGER NOT NULL DEFAULT 0,
    awake_watch INTEGER NOT NULL DEFAULT 0,
    region TEXT NOT NULL DEFAULT '',
    scope TEXT NOT NULL DEFAULT '',
    scope_includes TEXT NOT NULL DEFAULT '[]',
    scope_excludes TEXT NOT NULL DEFAULT '[]',
    heavy_days TEXT NOT NULL DEFAULT '{}',
    language TEXT NOT NULL DEFAULT '',
    active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_dockets_household ON dockets(household_id);

CREATE TABLE IF NOT EXISTS coverage_rules (
    id TEXT PRIMARY KEY,
    household_id TEXT NOT NULL,
    when_service TEXT NOT NULL,
    then_service TEXT NOT NULL,
    scope_add TEXT NOT NULL DEFAULT '[]',
    scope_remove TEXT NOT NULL DEFAULT '[]',
    note TEXT NOT NULL DEFAULT '',
    active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_rules_household ON coverage_rules(household_id);

CREATE TABLE IF NOT EXISTS coverages (
    id TEXT PRIMARY KEY,
    household_id TEXT NOT NULL,
    shift_id TEXT NOT NULL DEFAULT '',
    service TEXT NOT NULL DEFAULT '',
    service_date TEXT NOT NULL DEFAULT '',
    covering_name TEXT NOT NULL DEFAULT '',
    covering_phone TEXT NOT NULL DEFAULT '',
    covering_for_name TEXT NOT NULL DEFAULT '',
    covering_for_phone TEXT NOT NULL DEFAULT '',
    paid INTEGER NOT NULL DEFAULT 0,
    amount REAL NOT NULL DEFAULT 0,
    owed_back_to TEXT NOT NULL DEFAULT '',
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_coverages_household ON coverages(household_id);

CREATE TABLE IF NOT EXISTS leaves (
    id TEXT PRIMARY KEY,
    household_id TEXT NOT NULL,
    worker_name TEXT NOT NULL DEFAULT '',
    worker_phone TEXT NOT NULL DEFAULT '',
    service TEXT NOT NULL DEFAULT '',
    start_date TEXT NOT NULL,
    end_date TEXT NOT NULL,
    reason TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT 'call',
    handled_at TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_leaves_household ON leaves(household_id);

CREATE TABLE IF NOT EXISTS shift_events (
    id TEXT PRIMARY KEY,
    shift_id TEXT NOT NULL,
    at TEXT NOT NULL,
    kind TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS idx_shift_events ON shift_events(shift_id);

CREATE TABLE IF NOT EXISTS webhook_events (
    id TEXT PRIMARY KEY,
    received_at TEXT NOT NULL,
    payload TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS translation_cache (
    source_hash TEXT PRIMARY KEY,
    target_language TEXT NOT NULL,
    text TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:16]}"


def connect(path: str | None = None) -> sqlite3.Connection:
    db_path = path or os.getenv("SAYHITOBAI_DB", "sayhitobai.db")
    conn = sqlite3.connect(
        db_path, timeout=30.0, isolation_level=None, check_same_thread=False
    )
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(SCHEMA)
    conn.executescript(SCHEMA_V2)
    # the two service categories are named as the household names them
    for table in ("shifts", "dockets"):
        conn.execute(f"UPDATE {table} SET mode = 'bai' WHERE mode = 'task'")
        conn.execute(f"UPDATE {table} SET mode = 'aya' WHERE mode = 'care'")
    conn.commit()
    _add_missing_columns(conn)


# Columns added after the first schema. SQLite has no ADD COLUMN IF NOT EXISTS,
# so the intended shape lives in SCHEMA and this brings an older file up to it.
_ADDED_COLUMNS = {
    "requests": {
        "society": "TEXT NOT NULL DEFAULT ''",
        "flat": "TEXT NOT NULL DEFAULT ''",
        "bhk": "TEXT NOT NULL DEFAULT ''",
        "bathrooms": "INTEGER NOT NULL DEFAULT 0",
        "family_size": "INTEGER NOT NULL DEFAULT 0",
        "frequency": "TEXT NOT NULL DEFAULT ''",
        "worker_type": "TEXT NOT NULL DEFAULT ''",
        "cooking_pref": "TEXT NOT NULL DEFAULT ''",
        "meals": "TEXT NOT NULL DEFAULT ''",
        "verification_required": "INTEGER NOT NULL DEFAULT 0",
        "budget_note": "TEXT NOT NULL DEFAULT ''",
    },
    "call_attempts": {"rail": "TEXT NOT NULL DEFAULT 'simulated'"},
    "outbox": {
        "household_id": "TEXT NOT NULL DEFAULT ''",
        "shift_id": "TEXT NOT NULL DEFAULT ''",
        "recipient_role": "TEXT NOT NULL DEFAULT 'household'",
        "kind": "TEXT NOT NULL DEFAULT 'confirmation'",
        "hold_until": "TEXT",
    },
    "bookings": {
        "frequency": "TEXT NOT NULL DEFAULT ''",
        "rate_basis": "TEXT NOT NULL DEFAULT ''",
        "commission_rupees": "REAL",
        "replacement_days": "REAL",
        "police_verified": "INTEGER",
        "reference_name": "TEXT NOT NULL DEFAULT ''",
    },
}


def _add_missing_columns(conn: sqlite3.Connection) -> None:
    for table, columns in _ADDED_COLUMNS.items():
        existing = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}
        if not existing:
            continue
        for name, ddl in columns.items():
            if name not in existing:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}")


def loads(raw: str | None, fallback):
    if raw is None or raw == "":
        return fallback
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return fallback


def dumps(value) -> str:
    return json.dumps(value, ensure_ascii=False)

# ---------------------------------------------------------------------------
# The household surface: the number it keeps, who is told what, the calendar,
# and the record of a disagreement. Everything above is the coordination loop;
# everything below is what makes it usable by a household rather than a test.
# ---------------------------------------------------------------------------

SCHEMA_V2 = """
CREATE TABLE IF NOT EXISTS numbers (
    id TEXT PRIMARY KEY,
    household_id TEXT NOT NULL,
    e164 TEXT NOT NULL UNIQUE,
    provider TEXT NOT NULL DEFAULT 'heyphony',
    provider_ref TEXT NOT NULL DEFAULT '',
    forward_to TEXT NOT NULL DEFAULT '',
    forward_mode TEXT NOT NULL DEFAULT 'always',
    status TEXT NOT NULL DEFAULT 'active',
    owned_by TEXT NOT NULL DEFAULT 'household',
    transferable INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_numbers_household ON numbers(household_id);

CREATE TABLE IF NOT EXISTS call_events (
    id TEXT PRIMARY KEY,
    number_id TEXT NOT NULL,
    household_id TEXT NOT NULL,
    direction TEXT NOT NULL,
    from_e164 TEXT NOT NULL DEFAULT '',
    to_e164 TEXT NOT NULL DEFAULT '',
    started_at TEXT NOT NULL,
    duration_s INTEGER NOT NULL DEFAULT 0,
    forwarded INTEGER NOT NULL DEFAULT 0,
    provider_call_id TEXT NOT NULL DEFAULT '',
    raw TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_call_events_household ON call_events(household_id);

CREATE TABLE IF NOT EXISTS notify_policies (
    household_id TEXT PRIMARY KEY,
    card_to_role TEXT NOT NULL DEFAULT 'parent',
    decisions_to_role TEXT NOT NULL DEFAULT 'child',
    quiet_start TEXT NOT NULL DEFAULT '21:00',
    quiet_end TEXT NOT NULL DEFAULT '07:30',
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS calendar_events (
    id TEXT PRIMARY KEY,
    household_id TEXT NOT NULL,
    request_id TEXT NOT NULL DEFAULT '',
    shift_id TEXT NOT NULL DEFAULT '',
    uid TEXT NOT NULL UNIQUE,
    summary TEXT NOT NULL,
    starts_at TEXT NOT NULL,
    ends_at TEXT NOT NULL,
    location TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_calendar_household ON calendar_events(household_id);

CREATE TABLE IF NOT EXISTS disputes (
    id TEXT PRIMARY KEY,
    household_id TEXT NOT NULL,
    request_id TEXT NOT NULL DEFAULT '',
    shift_id TEXT NOT NULL DEFAULT '',
    kind TEXT NOT NULL,
    raised_by TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT '',
    agreed_amount REAL,
    claimed_amount REAL,
    status TEXT NOT NULL DEFAULT 'open',
    resolution TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    resolved_at TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_disputes_household ON disputes(household_id);
"""

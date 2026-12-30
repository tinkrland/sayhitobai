"""Domain models and the state machines they move through.

Request lifecycle:
    received -> structured -> searching -> confirmed
                                     \\-> unfilled
    (cancelled from any live state)

Call attempt lifecycle (one attempt = one call to one centre):
    queued -> calling -> confirmed
                      \\-> declined | no_answer | failed
    (cancelled when another centre confirms first)
"""

from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field


class ServiceType(str, Enum):
    jharu_pocha = "jharu_pocha"
    bartan = "bartan"
    cooking = "cooking"
    laundry = "laundry"
    other = "other"


class ProviderKind(str, Enum):
    worker = "worker"
    agency = "agency"
    centre = "centre"


class RequestStatus(str, Enum):
    received = "received"
    structured = "structured"
    searching = "searching"
    pending_verification = "pending_verification"  # a centre named a worker; she has not spoken yet
    confirmed = "confirmed"
    unfilled = "unfilled"
    cancelled = "cancelled"


class AttemptStatus(str, Enum):
    queued = "queued"
    calling = "calling"
    confirmed = "confirmed"
    # a polite yes with no clock time: not booked, not lost, keep the bench warm
    tentative = "tentative"
    declined = "declined"
    no_answer = "no_answer"
    failed = "failed"
    cancelled = "cancelled"


OPEN_ATTEMPT_STATUSES = {AttemptStatus.queued.value, AttemptStatus.calling.value}

FAILED_ATTEMPT_STATUSES = {
    AttemptStatus.no_answer.value,
    AttemptStatus.failed.value,
    AttemptStatus.declined.value,
    AttemptStatus.tentative.value,
}


class HelpRequestDraft(BaseModel):
    """What Sarvam pulls out of a household's voice note or message.

    Only what the family can reasonably know. The things a centre needs that a
    family may not think of (bathrooms, gate pass) are
    either left empty here and asked on the call, or asked at intake if the
    extraction heard them.
    """

    service_type: ServiceType = ServiceType.other
    service_detail: str = ""
    # The model reports what it heard ("tomorrow"); the calendar arithmetic
    # happens in code, so "kal" cannot drift to the wrong day.
    relative_day: str = Field(default="none", description="today|tomorrow|day_after|explicit|none")
    needed_date: str = Field(default="", description="YYYY-MM-DD")
    time_window: str = Field(default="", description="24h local window, e.g. 07:00-09:00")
    duration_hours: float = 2.0

    society: str = ""
    flat: str = ""
    area: str = ""
    city: str = ""
    pincode: str = ""
    bhk: str = ""
    bathrooms: int = 0
    family_size: int = 0

    frequency: str = Field(default="", description="daily|alternate_days|weekly|one_time|monthly")
    worker_type: str = Field(default="", description="cleaning|cooking|both|childcare|eldercare")
    cooking_pref: str = Field(default="", description="veg|non_veg|both|not_applicable")
    meals: str = ""
    verification_required: bool = False
    budget_note: str = ""
    notes: str = ""
    confidence: float = 0.5


class HelpRequest(BaseModel):
    id: str
    household_id: str
    contact_phone: str
    household_language: str
    call_locale: str
    call_language_exact: bool
    call_language_note: str
    raw_text: str
    transcript: str

    service_type: ServiceType
    service_detail: str
    needed_date: str
    time_window: str
    duration_hours: float

    society: str = ""
    flat: str = ""
    area: str = ""
    city: str = ""
    pincode: str = ""
    bhk: str = ""
    bathrooms: int = 0
    family_size: int = 0
    frequency: str = ""
    worker_type: str = ""
    cooking_pref: str = ""
    meals: str = ""
    verification_required: bool = False
    budget_note: str = ""
    notes: str = ""

    confidence: float
    status: RequestStatus
    followup_round: int
    created_at: str
    updated_at: str


class Provider(BaseModel):
    """A centre, an agency, or a worker we already have a number for."""

    id: str
    name: str
    phone: str
    kind: ProviderKind
    services: list[str] = Field(default_factory=list)
    languages: list[str] = Field(default_factory=list)
    area: str = ""
    city: str = ""
    active: bool = True
    priority: int = 100
    confirmed_count: int = 0
    declined_count: int = 0
    last_contacted_at: str | None = None
    created_at: str = ""


class CallAttempt(BaseModel):
    id: str
    request_id: str
    provider_id: str
    round_no: int
    attempt_no: int
    idempotency_key: str
    rail: str = "simulated"
    status: AttemptStatus
    result: dict = Field(default_factory=dict)
    transcript: list[dict] = Field(default_factory=list)
    error: dict | None = None
    next_followup_at: str | None = None
    created_at: str = ""
    updated_at: str = ""


class Booking(BaseModel):
    request_id: str
    provider_id: str
    worker_name: str
    worker_phone: str
    service_date: str
    arrival_time: str
    duration_hours: float
    scope: str
    frequency: str = ""
    rate_rupees: float | None = None
    rate_basis: str = ""
    police_verified: bool | None = None
    # who vouched for this worker: the agency name the guard will hear at the gate
    reference_name: str = ""
    confirmed_at: str


class OutboxMessage(BaseModel):
    id: str
    request_id: str = ""
    to_phone: str
    channel: str = "whatsapp"
    language: str = "hi-IN"
    body: str
    status: str
    created_at: str
    sent_at: str | None = None
    error: str | None = None
    household_id: str = ""
    shift_id: str = ""
    recipient_role: str = "household"
    kind: str = "confirmation"
    hold_until: str | None = None


# --------------------------------------------------------------------------
# the morning: households, the people we speak to, and the shift itself
# --------------------------------------------------------------------------


class ShiftMode(str, Enum):
    bai = "bai"   # a job with a little flexibility: bartan, jharu-pocha, cooking
    aya = "aya"   # a clock somebody is waiting on: 8, 12 or 24 hours of care


class Anchor(BaseModel):
    """One timed routine inside a care shift. 10:00 meds is not a suggestion."""

    clock: str
    what: str
    kind: str = "routine"     # meds | mobility | meal | rest | hygiene | nebulizer | bp
    hard: bool = True
    meal_relation: str = ""   # before_food | after_food | empty_stomach


class ContactRole(str, Enum):
    parent = "parent"      # on site, gets one clean message
    child = "child"        # pays, lives elsewhere, gets escalations only
    self_user = "self_user"


class ShiftStatus(str, Enum):
    planned = "planned"        # booked, worker not yet heard from
    tentative = "tentative"    # polite yes, no clock time: bench stays warm
    confirmed = "confirmed"    # worker said a time on the phone
    at_risk = "at_risk"        # 6:30 and 6:45 both unanswered
    replacing = "replacing"    # cascade in progress
    dropped = "dropped"        # bench exhausted, child escalated
    arrived = "arrived"
    cancelled = "cancelled"
    done = "done"


class Contact(BaseModel):
    id: str
    household_id: str
    role: ContactRole
    name: str
    phone: str
    language: str = "hi-IN"
    timezone: str = "Asia/Kolkata"
    # the window they are willing to be messaged in, household-local
    wake_start: str = "07:30"
    wake_end: str = "08:00"
    voice_note: bool = True
    created_at: str = ""


class Household(BaseModel):
    id: str
    name: str
    address: str = ""
    short_address: str = ""
    area: str = ""
    city: str = ""
    timezone: str = "Asia/Kolkata"
    language: str = "hi-IN"
    region: str = ""             # bengal, odisha, assam: the rest default follows it
    # never | ask | always. A stranger for one morning is normal; for a week it
    # is a loyalty problem the adult child has to decide.
    agency_fallback: str = "ask"
    created_at: str = ""


class HouseholdWorker(BaseModel):
    """A saved regular worker or a known substitute, ranked for the bench."""

    id: str
    household_id: str
    name: str
    phone: str
    kind: str = "regular"  # regular | substitute
    language: str = ""
    notes: str = ""
    priority: int = 100
    last_confirmed_at: str | None = None
    created_at: str = ""


class Shift(BaseModel):
    id: str
    request_id: str | None = None
    household_id: str
    service_date: str            # YYYY-MM-DD, household-local
    arrival_at: str              # UTC ISO
    arrival_clock: str           # HH:MM, household-local
    duration_hours: float = 2.0
    scope: str = ""
    worker_name: str = ""
    worker_phone: str = ""
    worker_kind: str = "regular"
    reference_name: str = ""     # agency or reference, for the security gate
    status: ShiftStatus = ShiftStatus.planned
    eta_at: str | None = None
    substitute_name: str = ""
    substitute_phone: str = ""
    notes: str = ""
    pulse_at: str | None = None
    pulse_retry_at: str | None = None
    escalate_at: str | None = None
    checkin_at: str | None = None
    verify_retry_at: str | None = None
    parent_notified_at: str | None = None
    child_notified_at: str | None = None
    # A confirmed shift decays: the person can change at any point, so every
    # generation of the arrangement is its own promise. The parent only ever hears
    # about a generation whose human confirmed on the phone herself.
    generation: int = 0
    verified_directly: bool = False
    parent_notified_gen: int = -1
    # the docket rhythm this shift came from, and what the scope actually covers
    docket_id: str = ""
    service: str = ""
    scope_includes: list[str] = Field(default_factory=list)
    scope_excludes: list[str] = Field(default_factory=list)
    mode: str = ShiftMode.bai.value
    end_clock: str = ""
    anchors: list[Anchor] = Field(default_factory=list)
    anchor_checked: list[str] = Field(default_factory=list)
    rest_included: bool = False
    rest_clock: str = ""
    rest_hours: float = 0.0
    lunch_at_house: bool = False
    awake_watch: bool = False
    coverage_for: str = ""       # the worker whose leave this shift covers
    courtesy: bool = False       # a favour, not an invoice
    created_at: str = ""
    updated_at: str = ""

    @property
    def arrival_clock_now(self) -> str:
        return self.eta_at or self.arrival_clock


class LeaveSource(str, Enum):
    call = "call"          # the worker told us on the phone
    child = "child"        # the adult child set it in the app
    agency = "agency"
    silence = "silence"    # nobody could reach them, treated as leave


class Docket(BaseModel):
    """A recurring rhythm, not an appointment.

    "bartika daily 07:00 for 1.5 hours, Wednesday deep pocha 2.5 hours, Sunday
    off" is one docket. Every morning still gets re-verified, because the docket
    is a habit and the shift is a promise.
    """

    id: str
    household_id: str
    service: str = ServiceType.bartan.value
    worker_name: str = ""
    worker_phone: str = ""
    worker_role: str = ""            # bartan_bai, cook, aya, bai
    mode: str = ShiftMode.bai.value
    days: list[int] = Field(default_factory=list)   # 0=Mon .. 6=Sun
    start_clock: str = "07:00"
    end_clock: str = ""
    duration_hours: float = 1.5
    # v1: this chore cannot start until that one is done (bartan before cooking)
    after_service: str = ""
    # v2: the clock, the routines, and the household's own terms
    anchors: list[Anchor] = Field(default_factory=list)
    rest_included: bool = False
    rest_clock: str = ""
    rest_hours: float = 0.0
    lunch_at_house: bool = False
    awake_watch: bool = False
    region: str = ""
    scope: str = ""
    scope_includes: list[str] = Field(default_factory=list)
    scope_excludes: list[str] = Field(default_factory=list)
    heavy_days: dict = Field(default_factory=dict)  # {"2": {"duration_hours": 2.5, "extra_scope": "pocha"}}
    language: str = ""
    active: bool = True
    created_at: str = ""


class CoverageRule(BaseModel):
    """One worker's absence shifts another worker's scope, and only in the way
    the house already agreed to. The cook washes the vessels she cooks in, not
    the post-meal plates."""

    id: str
    household_id: str
    when_service: str
    then_service: str
    scope_add: list[str] = Field(default_factory=list)
    scope_remove: list[str] = Field(default_factory=list)
    note: str = ""
    active: bool = True
    created_at: str = ""


class Coverage(BaseModel):
    """The reciprocity ledger. A day of courtesy coverage is not a price change,
    it is a debt that gets repaid the way the house already repays it."""

    id: str
    household_id: str
    shift_id: str = ""
    service: str = ""
    service_date: str = ""
    covering_name: str = ""
    covering_phone: str = ""
    covering_for_name: str = ""
    covering_for_phone: str = ""
    paid: bool = False
    amount: float = 0.0
    owed_back_to: str = ""     # phone of whoever is owed the favour
    note: str = ""
    created_at: str = ""


class LeaveRequest(BaseModel):
    id: str
    household_id: str
    worker_name: str = ""
    worker_phone: str = ""
    service: str = ""
    start_date: str = ""
    end_date: str = ""
    reason: str = ""           # gaon, festival, rain, wedding, illness
    source: LeaveSource = LeaveSource.call
    handled_at: str | None = None
    created_at: str = ""


class ShiftEvent(BaseModel):
    id: str
    shift_id: str
    at: str
    kind: str
    detail: dict = Field(default_factory=dict)

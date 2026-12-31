"""The leave ruleset, grounded in climate/09-leave-and-territory.md.

Every number here came out of fieldwork, not out of a product idea:

* three days a month is the allowance a household treats as normal, so one missing
  morning is not misconduct and must never start a replacement
* the gaon trip is routine and seasonal, five days minimum, up to seventeen for a
  daughter's wedding
* the failure mode is not the absence but the unfilled gap: a household that cannot
  cover two weeks hires somebody permanently and the regular comes back to a slot
  that no longer exists
* so cover is created with an expiry and the regular's slot is held for the whole
  absence, no matter who is standing in it
* the return date she names is unreliable by default ("she will never come at the
  time she says"), so it is re-asked on the day, never trusted
* gaon is the village: routine, reasonless. an emergency is the reason-bearing visit.
  the reason is recorded as a claim and never verified
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

CHUTTI_PER_MONTH = 3      # "3 days per month is the allowed leave"
GAON_MIN_DAYS = 5         # "she will stay for 5 days minimum"
GAON_MAX_DAYS = 17        # a daughter's wedding, from the Bengaluru thread
GAP_TOLERANCE_DAYS = 3    # beyond this the household stops waiting and hires

ROUTINE_REASONS = ("", "gaon", "village", "festival", "tyohaar", "rain", "barsaat")
EMERGENCY_REASONS = ("illness", "death", "wedding", "shaadi", "hospital", "function")

# an aya sits with a person; she does not wash the house's vessels. the spillover ask
# is a chore-shift thing, and asking the wrong worker is worse than not asking
SPILLOVER_ELIGIBLE = {"cooking": "bartan", "jharu_pocha": "bartan"}


@dataclass(frozen=True)
class LeavePlan:
    service: str
    worker_name: str
    days_absent: int
    routine: bool
    reason: str
    reason_is_claim: bool
    slot_protected: bool
    cover_needed: bool
    cover_expires_on: str
    reask_on: str
    why: str


def _days(start: str, end: str) -> int:
    try:
        first, last = date.fromisoformat(start), date.fromisoformat(end or start)
    except ValueError:
        return 1
    return max(1, (last - first).days + 1)


def is_emergency(reason: str) -> bool:
    """A reason is what makes a visit an emergency, and gaon is not a reason."""
    lowered = (reason or "").strip().lower()
    return any(word in lowered for word in EMERGENCY_REASONS)


def plan(leave, *, today: date | None = None) -> LeavePlan:
    """What a leave means, deterministically, before anybody is called."""
    today = today or date.today()
    reason = (leave.reason or "").strip().lower()
    days = _days(leave.start_date, leave.end_date or leave.start_date)
    emergency = is_emergency(reason)
    routine = not emergency

    cover_needed = days > GAP_TOLERANCE_DAYS
    # cover ends when she said she is back, or when the leave itself ends, whichever
    # is later: a badli must never outlive the arrangement she was covering
    cover_expires = leave.end_date or leave.start_date

    if emergency:
        why = ("an emergency is the reason-bearing visit: record the reason as a claim, "
               "never verify it, never argue, then ask kab tak")
    elif days <= CHUTTI_PER_MONTH:
        why = "inside the monthly allowance: no replacement, no escalation, nothing to arrange"
    else:
        why = "a routine village trip: dates are the whole question and the slot stays hers"

    return LeavePlan(
        service=leave.service or "",
        worker_name=leave.worker_name or "",
        days_absent=days,
        routine=routine,
        reason=reason,
        reason_is_claim=emergency,
        slot_protected=True,
        cover_needed=cover_needed,
        cover_expires_on=cover_expires,
        reask_on=cover_expires,
        why=why,
    )


def should_reask(plan_: LeavePlan, day: date) -> bool:
    """Ask on the day she named, and not before. The date is a hedge, not a booking."""
    try:
        return day >= date.fromisoformat(plan_.reask_on)
    except ValueError:
        return False


def slot_held(plan_: LeavePlan, day: date) -> bool:
    """Her place is hers for the whole absence, including while a badli is in it."""
    return plan_.slot_protected


def cover_expired(plan_: LeavePlan, day: date) -> bool:
    """Cover dies on the return date: it never quietly becomes the new arrangement."""
    try:
        return day > date.fromisoformat(plan_.cover_expires_on)
    except ValueError:
        return True


def cover_may_stabilise(plan_: LeavePlan) -> bool:
    """Never. Cover is a dated arrangement, not a new docket.

    The Bengaluru household hired a full-time replacement after two weeks and the
    regular came back to nothing. So a badli can hold the kitchen for as long as the
    leave runs and can never be written down as the household's arrangement: the
    docket stays the regular's, and cover dies on the return date.
    """
    return False


def spillover_ask(service: str, empty_services, locale: str = "hi", name: str = "") -> str | None:
    """The one-day bartan favour for whoever is already in the house.

    Returns None when this shift is not the right person to ask, or when the gap is
    not a vessel gap. The vessels pile up first in every account of a missed morning,
    and the person already inside the house is the cheapest answer to them.
    """
    from .register import favour_ask

    gap = SPILLOVER_ELIGIBLE.get((service or "").lower())
    if not gap or gap not in {str(item).lower() for item in (empty_services or [])}:
        return None
    return favour_ask(locale, name)

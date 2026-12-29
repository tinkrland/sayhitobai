"""v2: the long aya shift, where the clock is the whole point.

v1 chores bend: if the bartan finishes at 08:10 instead of 08:00, cooking still
happens. A 6-to-12-hour elder-care shift does not bend. Somebody is in bed
waiting to be helped out of it, and a medicine at 10:00 is not a suggestion.

So care shifts get their own rules:

* hard time anchors, each one named on the card, not implied;
* earlier chasing, because a replacement has to be able to still arrive on time;
* a check on the medical routines during the shift, not just on arrival;
* and the household's own terms written out (lunch at the house, the one hour
  post-lunch rest, or continuous awake watch), so a regular aya and a
  last-minute replacement are told exactly the same thing.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from ..models import Anchor, Shift

CARE_MIN_HOURS = 6.0
CARE_MAX_HOURS = 12.0

# Earlier than v1 on purpose: a stranger needs time to reach the house.
CARE_PULSE_LEAD_MIN = 120
CARE_RETRY_AFTER_MIN = 25
CARE_ESCALATE_AFTER_MIN = 45
CARE_CHECKIN_AFTER_MIN = 10
ANCHOR_GRACE_MIN = 10

# Where the afternoon actually works this way, an aya eats at the house and rests
# with the parent. Elsewhere it has to be asked, not assumed.
REGIONAL_REST = {
    "bengal": {"lunch_at_house": True, "rest_included": True, "rest_hours": 1.0, "rest_clock": "14:00"},
    "west bengal": {"lunch_at_house": True, "rest_included": True, "rest_hours": 1.0, "rest_clock": "14:00"},
    "odisha": {"lunch_at_house": True, "rest_included": True, "rest_hours": 1.0, "rest_clock": "14:00"},
    "orissa": {"lunch_at_house": True, "rest_included": True, "rest_hours": 1.0, "rest_clock": "14:00"},
    "assam": {"lunch_at_house": True, "rest_included": True, "rest_hours": 1.0, "rest_clock": "14:00"},
}


def regional_default(region: str) -> dict:
    return dict(REGIONAL_REST.get((region or "").strip().lower(), {}))


def problems_for(values: dict) -> list[str]:
    """What has to be settled before a care shift can be promised to anyone."""
    found: list[str] = []
    start = values.get("start_clock") or ""
    end = values.get("end_clock") or ""
    hours = float(values.get("duration_hours") or 0)

    if not end:
        found.append("care shift needs an end_clock: a 6 to 12 hour window, stated")
    if not (CARE_MIN_HOURS <= hours <= CARE_MAX_HOURS):
        found.append(f"care shift must be {CARE_MIN_HOURS:g} to {CARE_MAX_HOURS:g} hours, got {hours:g}")
    if start and end and end <= start:
        found.append("end_clock must be after start_clock")

    anchors = values.get("anchors") or []
    if not anchors:
        found.append("care shift needs its anchors: bed, tea, meds, mobility, meals")
    for anchor in anchors:
        clock = anchor.get("clock") if isinstance(anchor, dict) else getattr(anchor, "clock", "")
        what = anchor.get("what") if isinstance(anchor, dict) else getattr(anchor, "what", "")
        if start and end and clock and not (start <= clock <= end):
            found.append(f"anchor {clock} ({what}) falls outside the shift")

    if not values.get("rest_included") and not values.get("awake_watch"):
        found.append(
            "say whether lunch and the post-lunch rest are included, "
            "or that it is continuous awake watch: an aya should never have to ask"
        )
    return found


def terms(shift: Shift) -> dict:
    """The one line the parent, the child, the regular aya and a replacement all read."""
    window = shift.arrival_clock
    if shift.end_clock:
        window = f"{shift.arrival_clock}-{shift.end_clock}"
    anchors = [
        f"{anchor.clock} {anchor.what}" for anchor in (shift.anchors or [])
    ]
    if shift.awake_watch:
        rest = "continuous awake watch, no afternoon rest"
    elif shift.rest_included:
        rest = f"lunch at house + {shift.rest_hours:g} hr post-lunch rest"
        if shift.rest_clock:
            rest = f"{rest} from {shift.rest_clock}"
    else:
        rest = ""
    return {"window": window, "anchors": anchors, "rest": rest}


def anchor_due(shift: Shift, now_local: datetime) -> Anchor | None:
    """The next routine whose time has passed and nobody has confirmed it."""
    checked = set(shift.anchor_checked or [])
    for anchor in shift.anchors or []:
        if anchor.clock in checked:
            continue
        hour, minute = (int(part) for part in anchor.clock.split(":"))
        due = now_local.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if now_local >= due + timedelta(minutes=ANCHOR_GRACE_MIN):
            return anchor
    return None

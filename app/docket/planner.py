"""The docket: the household's rhythm, turned into today's shifts.

Western apps model a booking as an isolated calendar event. A desi household is a
rhythm: bartan every morning, jharu daily, pocha on Wednesday, cooking twice a
day, and a Sunday where nobody comes. The docket is that rhythm written down once,
and every morning still gets re-verified, because a habit is not a promise.

Materialising is idempotent: one shift per docket per date, no matter how often
the planner runs. That is what makes it safe on a timer.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from .. import repository as repo
from ..care import policy as care
from ..models import Docket, Household, Shift
from ..coordination import shifts as shift_ops

UTC = timezone.utc


def applies_on(docket: Docket, day: date) -> bool:
    """Monday is 0, matching Python and the way the child thinks about a week."""
    return day.weekday() in (docket.days or [])


def overrides_for(docket: Docket, day: date) -> dict:
    """Wednesday is a heavier pocha, and the docket says so once."""
    return dict((docket.heavy_days or {}).get(str(day.weekday()), {}) or {})


def scope_for(docket: Docket, overrides: dict) -> tuple[str, list[str], list[str]]:
    scope = docket.scope or docket.service.replace("_", " ")
    includes = list(docket.scope_includes)
    excludes = list(docket.scope_excludes)
    extra = overrides.get("extra_scope")
    if extra:
        scope = f"{scope} + {extra}"
        includes.append(extra)
    includes.extend(overrides.get("scope_includes", []) or [])
    excludes.extend(overrides.get("scope_excludes", []) or [])
    return scope, includes, excludes


def duration_for(docket: Docket, overrides: dict) -> float:
    return float(overrides.get("duration_hours", docket.duration_hours))


def rest_for(docket: Docket, household: Household) -> dict:
    """The house's terms, with the regional default only where nothing was said."""
    if (docket.mode or "task") != "care":
        return {}
    terms = {
        "rest_included": docket.rest_included,
        "rest_clock": docket.rest_clock,
        "rest_hours": docket.rest_hours,
        "lunch_at_house": docket.lunch_at_house,
        "awake_watch": docket.awake_watch,
    }
    if not terms["rest_included"] and not terms["awake_watch"]:
        terms.update(care.regional_default(docket.region or household.region))
    return terms


def ordered_start(conn, household: Household, docket: Docket, day: date, clock: str) -> tuple[str, dict]:
    """v1: a chore can wait for the one it depends on, as long as it still lines up.

    Bartan finishing at 08:10 is fine. Cooking starting before it is not.
    """
    if not docket.after_service:
        return clock, {}
    for shift in repo.list_shifts_on(conn, household.id, day.isoformat()):
        if shift.service != docket.after_service:
            continue
        if shift.status in {"cancelled", "dropped"}:
            return clock, {"dependency": docket.after_service, "dependency_missing": True}
        late_clock = shift.arrival_clock
        if shift.eta_at:
            late_clock = shift.eta_at and shift_ops.notify._clock_of(
                shift.eta_at, household.timezone
            )
        hour, minute = (int(part) for part in late_clock.split(":"))
        finish = hour * 60 + minute + int(round(shift.duration_hours * 60)) + 15
        own_hour, own_minute = (int(part) for part in clock.split(":"))
        if finish > own_hour * 60 + own_minute:
            moved = f"{finish // 60:02d}:{finish % 60:02d}"
            return moved, {"dependency": docket.after_service, "moved_from": clock,
                           "dependency_clock": late_clock}
    return clock, {}


def leave_covers(conn, household_id: str, worker_phone: str, service: str, day: date) -> bool:
    stamp = day.isoformat()
    for leave in repo.list_leaves(conn, household_id):
        if leave.start_date <= stamp <= (leave.end_date or leave.start_date):
            if leave.worker_phone and leave.worker_phone != worker_phone:
                continue
            if leave.service and service and leave.service != service:
                continue
            return True
    return False


async def materialise(
    conn,
    household: Household,
    *,
    from_date: date | None = None,
    days: int = 2,
    rail_for=None,
    sarvam=None,
    sender=None,
    settings=None,
    now: datetime | None = None,
    verify_today: bool = True,
) -> list[Shift]:
    """Write today's and tomorrow's shifts from the rhythm, skipping leave days."""
    now = now or datetime.now(UTC)
    start = from_date or now.astimezone(shift_ops.notify.tz(household.timezone)).date()
    created: list[Shift] = []

    for docket in repo.list_dockets(conn, household.id):
        if not docket.worker_phone:
            continue
        for offset in range(days):
            day = start + timedelta(days=offset)
            if not applies_on(docket, day):
                continue
            if leave_covers(conn, household.id, docket.worker_phone, docket.service, day):
                continue
            if repo.shift_for_docket(conn, docket.id, day.isoformat()):
                continue

            overrides = overrides_for(docket, day)
            clock = overrides.get("start_clock") or docket.start_clock
            if offset == 0 and now.astimezone(shift_ops.notify.tz(household.timezone)) >= \
                    shift_ops._local(day.isoformat(), clock, household.timezone):
                continue  # today's start has passed; tomorrow is the next promise
            scope, includes, excludes = scope_for(docket, overrides)
            start_clock, reorder = ordered_start(
                conn, household, docket, day, clock
            )
            booking = _Booking(
                service_date=day.isoformat(),
                arrival_time=start_clock,
                duration_hours=duration_for(docket, overrides),
                scope=scope,
                worker_name=docket.worker_name,
                worker_phone=docket.worker_phone,
                reference_name="household",
            )
            shift = await shift_ops.create_shift(
                conn,
                booking=booking,
                household=household,
                rail_for=rail_for or (lambda phone, kind: None),
                sarvam=sarvam,
                sender=sender,
                settings=settings,
                now=now,
                verify=verify_today and offset == 0,
                mode=docket.mode or "task",
                end_clock=docket.end_clock,
                anchors=list(docket.anchors or []),
                rest=rest_for(docket, household),
            )
            shift = repo.update_shift(
                conn,
                shift.id,
                docket_id=docket.id,
                service=docket.service,
                scope=scope,
                scope_includes=includes,
                scope_excludes=excludes,
            )
            repo.add_shift_event(conn, shift.id, "planned_from_docket", {
                "docket_id": docket.id,
                "service": docket.service,
                "mode": shift.mode,
                "weekday": day.weekday(),
                "heavy": bool(overrides),
                **reorder,
            })
            created.append(shift)
    return created


class _Booking:
    """The small shape create_shift needs, without a request behind it."""

    def __init__(self, **values):
        self.request_id = ""
        self.provider_id = ""
        self.worker_name = values.get("worker_name", "")
        self.worker_phone = values.get("worker_phone", "")
        self.service_date = values["service_date"]
        self.arrival_time = values.get("arrival_time", "07:00")
        self.duration_hours = values.get("duration_hours", 1.5)
        self.scope = values.get("scope", "")
        self.reference_name = values.get("reference_name", "")
        self.confirmed_at = ""


def week_ahead(conn, household: Household, *, days: int = 7, now: datetime | None = None) -> list[dict]:
    """What the child sees when they open the household: the coming week, unbooked included."""
    now = now or datetime.now(UTC)
    start = now.astimezone(shift_ops.notify.tz(household.timezone)).date()
    plan: list[dict] = []
    for offset in range(days):
        day = start + timedelta(days=offset)
        booked = {shift.docket_id: shift for shift in repo.list_shifts_on(conn, household.id, day.isoformat())}
        for docket in repo.list_dockets(conn, household.id):
            if not applies_on(docket, day):
                continue
            shift = booked.get(docket.id)
            on_leave = leave_covers(conn, household.id, docket.worker_phone, docket.service, day)
            plan.append({
                "date": day.isoformat(),
                "weekday": day.weekday(),
                "service": docket.service,
                "worker": docket.worker_name,
                "clock": (overrides_for(docket, day).get("start_clock") or docket.start_clock),
                "mode": docket.mode or "task",
                "end_clock": docket.end_clock,
                "duration_hours": duration_for(docket, overrides_for(docket, day)),
                "shift_id": shift.id if shift else None,
                "status": shift.status.value if shift else ("leave" if on_leave else "unplanned"),
                "heavy": bool(overrides_for(docket, day)),
            })
    return plan

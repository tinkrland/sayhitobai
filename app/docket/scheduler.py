"""The one timer.

Materialise today's and tomorrow's rhythm, handle any leave nobody has handled,
then run the morning. Everything is idempotent, so this can run every five
minutes without a second thought.
"""

from __future__ import annotations

from datetime import datetime, timezone

from .. import repository as repo
from ..coordination import shifts as shift_ops
from . import coverage, planner

UTC = timezone.utc


async def tick(conn, *, rail_for, sarvam=None, sender=None, settings=None,
               now: datetime | None = None, days: int = 2) -> dict:
    now = now or datetime.now(UTC)
    planned: list[str] = []
    for household in repo.list_households(conn):
        shifts = await planner.materialise(
            conn, household, days=days, rail_for=rail_for, sarvam=sarvam,
            sender=sender, settings=settings, now=now,
        )
        planned.extend(shift.id for shift in shifts)

    leaves = await coverage.tick_leaves(
        conn, rail_for=rail_for, sarvam=sarvam, sender=sender, settings=settings, now=now
    )
    morning = await shift_ops.tick(
        conn, rail_for=rail_for, sarvam=sarvam, sender=sender, settings=settings, now=now
    )
    return {"planned": planned, "leaves": leaves, "morning": morning}

"""The leave ruleset: numbers from the fieldwork, not from the product."""
from __future__ import annotations

import os
import pathlib
import sys
from dataclasses import dataclass
from datetime import date

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.coordination import leave  # noqa: E402
from app.coordination import register as reg  # noqa: E402


@dataclass
class FakeLeave:
    service: str = "bartan"
    worker_name: str = "Sunita"
    start_date: str = "2026-12-31"
    end_date: str = "2027-01-02"
    reason: str = ""


def main() -> None:
    today = date(2026, 12, 31)

    # a three day trip inside the allowance arranges nothing at all
    short = leave.plan(FakeLeave(), today=today)
    assert short.days_absent == 3, short
    assert short.routine and not short.cover_needed, short
    assert short.slot_protected, short
    assert "allowance" in short.why, short.why

    # ten days in the village is routine, and the slot is still hers
    gaon = leave.plan(FakeLeave(start_date="2027-01-05", end_date="2027-01-14",
                                reason="gaon"), today=today)
    assert gaon.days_absent == 10 and gaon.routine, gaon
    assert gaon.cover_needed, gaon                      # the gap is what forces a hire
    assert gaon.slot_protected, gaon
    assert gaon.cover_expires_on == "2027-01-14", gaon  # cover dies when she is back
    assert gaon.reask_on == "2027-01-14", gaon

    # an emergency is the reason-bearing visit, and the reason is a claim
    wedding = leave.plan(FakeLeave(start_date="2027-02-01", end_date="2027-02-17",
                                   reason="wedding"), today=today)
    assert not wedding.routine and wedding.reason_is_claim, wedding
    assert wedding.days_absent == 17, wedding
    assert wedding.slot_protected, wedding

    # the return date is re-asked on the day, never trusted before it
    assert not leave.should_reask(gaon, date(2027, 1, 13))
    assert leave.should_reask(gaon, date(2027, 1, 14))
    assert leave.should_reask(gaon, date(2027, 1, 20))

    # cover never quietly becomes the new arrangement
    assert not leave.cover_expired(gaon, date(2027, 1, 14))
    assert leave.cover_expired(gaon, date(2027, 1, 15))
    # and her place survives the cover being in it
    assert leave.slot_held(gaon, date(2027, 1, 9))

    # the favour goes to the person already in the house, for vessels only
    ask = leave.spillover_ask("cooking", ["bartan"], "hi", "Sunita")
    assert ask and "Sunita" in ask, ask
    assert not reg.audit_line(ask), reg.audit_line(ask)   # no money, no yes/no, no call centre
    assert "plate" in ask.lower(), ask                    # the eating plates are not hers
    assert leave.spillover_ask("aya", ["bartan"], "hi", "Sunita") is None
    assert leave.spillover_ask("cooking", [], "hi", "Sunita") is None
    assert leave.spillover_ask("cooking", ["jharu_pocha"], "hi", "Sunita") is None

    # the same ask exists in every language the market speaks
    for locale in ("hi", "pa", "bn", "ml", "mr", "ta"):
        line = leave.spillover_ask("cooking", ["bartan"], locale, "didi")
        assert line and not reg.audit_line(line), (locale, reg.audit_line(line or ""))

    # cover can never become the arrangement
    assert leave.cover_may_stabilise(gaon) is False
    assert leave.cover_may_stabilise(wedding) is False
    coverage_src = pathlib.Path("app/docket/coverage.py").read_text()
    assert "upsert_docket" not in coverage_src, "cover must never be written as a docket"

    print("leave: allowance, gap, slot, cover expiry, re-ask and the vessel favour all hold")


if __name__ == "__main__":
    main()

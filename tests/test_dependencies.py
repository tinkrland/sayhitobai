"""The chase clock, the favour register, and what must never be said."""
from __future__ import annotations

import os
import sys
from datetime import UTC, datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.coordination import register as reg  # noqa: E402
from app.coordination import social  # noqa: E402


def main() -> None:
    # a named callback time is a chase, not a no
    now = datetime(2026, 12, 30, 1, 0, tzinfo=UTC)          # 06:30 IST
    stall = social.chase_delay(social.CALLBACK_STALL, now)
    roster = social.chase_delay(social.ROSTER_UNCERTAIN, now)
    assert stall.isoformat() == "2026-12-30T01:15:00+00:00", stall
    assert roster.isoformat() == "2026-12-30T01:15:00+00:00", roster
    assert social.chase_delay(social.FIRM, now) is None
    assert social.chase_delay(social.SOFT_HEDGE, now) is None
    # after 06:45 the roster answer is tomorrow's, not this morning's
    late = datetime(2026, 12, 30, 3, 0, tzinfo=UTC)          # 08:30 IST
    assert social.chase_delay(social.ROSTER_UNCERTAIN, late).date().isoformat() == "2026-12-31"

    # the favour is offered, not charged, and never asks for a haan
    for locale in ("hi", "pa", "bn", "ml", "mr", "ta"):
        line = reg.favour_ask(locale)
        assert line.strip(), locale
        problems = reg.audit_line(line)
        assert not problems, (locale, problems, line)
        assert "plate" in line or "pathram" in line or "paathirangal" in line, locale

    # the openers are wh-questions, so they survive the yes/no rule
    for locale in ("hi", "pa", "bn", "ml", "mr", "ta"):
        regs = reg.register_for(locale)
        line = regs.opener.format(hello=regs.hello, name=regs.worker_female,
                                  address="", clock="9", parent=regs.parent_ref)
        assert not reg.asks_yes_no(line), (locale, line)
        assert not reg.audit_line(line), (locale, reg.audit_line(line))

    # and the rule actually catches the thing it exists for
    assert reg.asks_yes_no("aaj aa jaayengi?")
    assert reg.asks_yes_no("theek hai?")
    assert not reg.asks_yes_no("aaj kitne baje pahunchogi?")
    assert reg.audit_line("Kripya batayein, aap aa jaayengi? rate 500") == [
        "call-centre word: kripya", "money: rate", "yes/no question",
    ]
    # gaon is the village trip: routine, reasonless, dates are the question
    from app.coordination import social as soc
    routine = soc.classify("gaon ja rahi hoon das din ke liye", from_centre=False)
    assert routine.state == soc.GAON, routine
    assert routine.next_action == "protect_slot", routine
    for line in ("someone is sick", "somebody died", "some function is there"):
        read = soc.classify(line, from_centre=False)
        assert read.state == soc.EMERGENCY, (line, read)
        assert read.next_action == "record_reason_and_dates", (line, read)
    # and a same-day sick line is still the ordinary chutti, not an emergency
    chutti = soc.classify("aaj chutti chahiye, tabiyat theek nahi", from_centre=False)
    assert chutti.state == soc.CHUTTI, chutti

    print("chase clock, favour register, line audit and the gaon/emergency split all behave")


if __name__ == "__main__":
    main()

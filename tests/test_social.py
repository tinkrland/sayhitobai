"""The social-state layer, offline: the speech act decides, not the model.

Run:  python3 tests/test_social.py
"""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.coordination import social  # noqa: E402
from app.coordination.commitment import CONFIRMED, TENTATIVE, assess  # noqa: E402

PASSED: list[str] = []


def ok(name: str) -> None:
    PASSED.append(name)
    print(f"ok  {name}")


def main() -> None:
    # the polite hedge never books, and the fallback stays warm
    for phrase in ("haan dekhti hoon", "subah batati hoon", "try karti hoon", "शायद देख लेती हूँ"):
        read = social.classify(phrase)
        # "subah batati hoon" is its own class now: a promise to decide later,
        # which the system answers by ringing at 06:30 rather than waiting
        expected = social.DEFERRED if "subah" in phrase else social.SOFT_HEDGE
        assert read.state == expected, (phrase, read.state)
        assert read.bookable is False and read.keeps_chasing is True
    ok("a polite hedge is soft_hedge, never bookable, and keeps chasing")

    # a centre's promise is a promise to go and ask somebody else
    read = social.classify("kal kisi ko bhej denge", from_centre=True)
    assert read.state == social.PROXY and read.next_action == "extract_direct_number", read
    read = social.classify("kal kisi ko bhej denge")
    assert read.bookable is False, "the same words from a worker are still not a commitment"
    ok("a proxy promise is proxy_unverified and demands the worker's own number")

    # silence is an answer, not a timeout
    read = social.classify("")
    assert read.state == social.SILENCE and read.next_action == "re_dispatch"
    ok("silence is silent_drop and starts morning dispatch")

    # "bas paanch minute" is 25 to 40 minutes, and a landmark
    read = social.classify("bas paanch minute mein pahunch rahi hoon", context="arrival")
    assert read.state == social.TIME_COMPRESSION, read.state
    assert 25 <= social.buffer_eta(read.buffer_minutes) <= 40
    assert "kahan tak pahunchi" in read.ask
    # the band is 25 to 45 minutes: "five minutes" is the low end, not the claim
    assert social.buffer_eta(5) == 25 and social.buffer_eta(90) == 45
    ok("time compression is buffered to 25-40 minutes and asks for a landmark")

    # a real commitment still books
    read = social.classify("haan, aath baje aa jaungi")
    assert read.state == social.FIRM and read.bookable is True, read
    ok("a firm yes with a clock time is still bookable")

    # and a no is a no
    read = social.classify("nahi aa paungi, chutti hai")
    assert read.state == social.DECLINE and read.next_action == "re_dispatch"
    ok("a decline is a decline, in her words")

    # the whole-call read agrees with the layer
    assert assess(["kal kisi ko bhej denge"]).kind == TENTATIVE
    assert assess(["haan aa jaungi", "dekhti hoon"]).kind == TENTATIVE, "a hedge after a yes is not a yes"
    committed = assess(["haan aa jaungi, 8 baje"])
    assert committed.kind == CONFIRMED and committed.anchor == "08:00", committed
    ok("the whole-call read cannot be talked into a booking by a centre's promise")

    print(f"\n{len(PASSED)} social-state checks passed")


if __name__ == "__main__":
    main()

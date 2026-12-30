"""The rules, measured against invented speech rather than assumed correct.

Run:  python3 tests/test_social_dataset.py
"""

from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import measure_social  # noqa: E402


def main() -> None:
    rows = measure_social.load()
    assert len(rows) >= 40, f"the invented dataset is too thin to measure anything: {len(rows)} rows"

    states = {row["expected"] for row in rows}
    from app.coordination.social import (
        CHUTTI, DECLINE, FIRM, GAON, PROXY, SILENCE, SOFT_HEDGE, TIME_COMPRESSION,
    )

    # the six original states still have to be there; the taxonomy only added
    assert {FIRM, SOFT_HEDGE, PROXY, TIME_COMPRESSION, DECLINE, SILENCE} <= states, states
    assert {CHUTTI, GAON} <= states, states

    report = measure_social.measure(verbose=False)
    bad = measure_social.failures(report)
    assert not bad, bad
    assert report["overall"] >= 0.75, report["overall"]
    print(f"social dataset: {report['rows']} invented utterances, "
          f"{report['overall']:.0%} read correctly, every state above its floor")


if __name__ == "__main__":
    main()

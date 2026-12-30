"""Measure the deterministic social-state classifier against invented speech.

The rules in app/coordination/social.py are not a prompt, so they can be scored.
This reads climate/data/social-states.jsonl (invented utterances, labelled by state)
and prints a confusion table plus per-state recall.

Run:  python3 scripts/measure_social.py [--verbose]
Exit code is 1 when a state drops below its floor, so a rule that stops matching
real speech is a red test rather than a quiet regression.
"""

from __future__ import annotations

import json
import os
import sys
from collections import Counter, defaultdict

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.coordination.social import (  # noqa: E402
    DECLINE, FIRM, PROXY, SILENCE, SOFT_HEDGE, TIME_COMPRESSION, classify,
)

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(BASE, "climate", "data", "social-states.jsonl")
FIELDWORK = os.path.join(BASE, "climate", "data", "fieldwork-states.jsonl")

ALIASES = {
    "decline": DECLINE, "declined": DECLINE, "no": DECLINE,
    "silence": SILENCE, "silent_drop": SILENCE, "silent": SILENCE,
    "firm": FIRM, "confirmed": FIRM,
    "soft_hedge": SOFT_HEDGE, "hedge": SOFT_HEDGE, "soft hedge": SOFT_HEDGE,
    "proxy_unverified": PROXY, "proxy": PROXY, "proxy promise": PROXY,
    "time_compression": TIME_COMPRESSION, "time compression": TIME_COMPRESSION,
    "compression": TIME_COMPRESSION,
}

FLOOR = {FIRM: 0.7, SOFT_HEDGE: 0.7, PROXY: 0.6, DECLINE: 0.7,
         TIME_COMPRESSION: 0.6, SILENCE: 0.8}


def load(path: str = DATA) -> list[dict]:
    rows = []
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            row = json.loads(line)
            label = str(row.get("state") or row.get("label") or "").strip().lower()
            row["expected"] = str(ALIASES.get(label.lower().strip(), label))
            row["utterance"] = str(row.get("utterance") or row.get("text") or "").strip()
            # an empty utterance is the silence state, not a broken row
            if row["expected"] and (row["utterance"] or row["expected"] == SILENCE):
                rows.append(row)
    return rows


def measure(verbose: bool = False) -> dict:
    rows = load(DATA) + load(FIELDWORK)
    hits: Counter = Counter()
    totals: Counter = Counter()
    misses: dict[str, list[dict]] = defaultdict(list)

    for row in rows:
        speaker = str(row.get("speaker") or "").lower()
        from_centre = "centre" in speaker or "agency" in speaker
        # a landmark only means anything when the call is asking where she is
        context = "arrival" if row["expected"] in {"real_landmark", "time_compression"} else "booking"
        read = classify(row["utterance"], from_centre=from_centre, context=context)
        totals[str(row["expected"])] += 1
        if read.state == row["expected"]:
            hits[str(row["expected"])] += 1
        else:
            misses[str(row["expected"])].append({"utterance": row["utterance"],
                                            "expected": row["expected"],
                                            "got": read.state})

    report = {
        "rows": len(rows),
        "overall": (sum(hits.values()) / len(rows)) if rows else 0.0,
        "per_state": {state: hits[state] / totals[state] for state in totals},
        "totals": dict(totals),
        "misses": {state: rows for state, rows in misses.items()},
    }

    if verbose:
        print(f"{len(rows)} invented utterances\n")
        for state in sorted(totals):
            print(f"  {state:<18} {hits[state]:>3}/{totals[state]:<3} {report['per_state'][state]:.0%}")
        print(f"\n  overall            {report['overall']:.0%}")
        for state, rows_ in report["misses"].items():
            print(f"\n  missed as {state}:")
            for row in rows_[:6]:
                print(f"    [{row['got']}] {row['utterance'][:88]}")
    return report


def failures(report: dict) -> list[str]:
    bad = []
    for state, floor in FLOOR.items():
        recall = report["per_state"].get(state)
        if recall is not None and recall < floor:
            bad.append(f"{state}: {recall:.0%} below {floor:.0%}")
    return bad


def main() -> int:
    report = measure(verbose=True)
    bad = failures(report)
    if bad:
        print("\nbelow the floor:")
        for line in bad:
            print("  " + line)
        return 1
    print("\nevery state is above its floor")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

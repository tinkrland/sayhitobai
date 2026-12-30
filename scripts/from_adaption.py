"""Bring AdaptionLabs' invented rows into the referee set.

The five runs follow the five intent families of climate/02-linguistic-grounding.md
(commitment spectrum, centre deflection, time compression, substitution and leave,
scope pushback). Each row is an utterance plus the intent class it belongs to, and
the class maps onto one of the sixteen states in app/coordination/social.py.

    python3 scripts/from_adaption.py            # report what is ready
    python3 scripts/from_adaption.py --merge    # download, map, write the jsonl
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import os
import pathlib
import urllib.error
import urllib.request

API = "https://api.prod.adaptionlabs.ai/api/v1"
OUT = pathlib.Path("climate/data")
FAMILIES = (
    "sayhitobai_commitment_spectrum",
    "sayhitobai_centre_deflection",
    "sayhitobai_time_compression",
    "sayhitobai_substitution_leave",
    "sayhitobai_scope_pushback",
)

# the five families, and the state each intent class grounds
INTENT_TO_STATE = {
    "hard_commit": "hard_commit", "polite_hedge": "soft_hedge",
    "deferred_answer": "deferred_answer", "conditional_escape": "conditional_escape",
    "proxy_promise": "proxy_unverified", "callback_stall": "callback_stall",
    "roster_uncertainty": "roster_uncertainty",
    "time_compression": "time_compression", "real_landmark": "real_landmark",
    "unverified_badli": "unverified_badli", "allowed_chutti": "allowed_chutti",
    "gaon_leave": "gaon_leave",
    "time_ceiling": "scope_pushback", "task_exclusion_probe": "scope_pushback",
    "long_shift_cue": "scope_pushback",
}

TEXT_KEYS = ("enhanced_prompt", "utterance", "text", "input", "prompt", "question", "statement")
LABEL_KEYS = ("enhanced_completion", "intent", "intent_class", "state", "label", "completion")


def _get(path: str, key: str) -> bytes:
    req = urllib.request.Request(API + path, headers={"Authorization": f"Bearer {key}"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return resp.read()


def _post(path: str, key: str, body: dict) -> bytes:
    req = urllib.request.Request(
        API + path, data=json.dumps(body).encode(), method="POST",
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        return resp.read()


def datasets(key: str) -> list[dict]:
    return json.loads(_get("/datasets", key)).get("datasets", [])


def pick(row: dict, keys: tuple[str, ...]) -> str:
    for name in keys:
        for actual, value in row.items():
            if actual.lower().strip() == name and isinstance(value, str) and value.strip():
                return value.strip()
    for name in keys:
        for actual, value in row.items():
            if name in actual.lower() and isinstance(value, str) and value.strip():
                return value.strip()
    return ""


def parse(payload: bytes) -> list[dict]:
    text = payload.decode("utf-8", "replace").strip()
    if text.startswith("enhanced_prompt") or (text.split("\n", 1)[0].count(",") == 1
                                             and "prompt" in text.split("\n", 1)[0]):
        return list(csv.DictReader(io.StringIO(text)))
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        lines = [line for line in text.splitlines() if line.strip()]
        try:
            return [json.loads(line) for line in lines]
        except json.JSONDecodeError:
            return []
    for key in ("rows", "data", "items", "dataset", "records"):
        if isinstance(data, dict) and isinstance(data.get(key), list):
            return data[key]
    return data if isinstance(data, list) else []


def label_to_state(label: str) -> str:
    """A completion may be the token, or a sentence that names it."""
    if not label:
        return ""
    if label in INTENT_TO_STATE:
        return INTENT_TO_STATE[label]
    flat = label.replace("-", "_").replace(" ", "_")
    for token, state in INTENT_TO_STATE.items():
        if token in flat:
            return state
    return ""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--merge", action="store_true")
    args = ap.parse_args()
    key = os.environ.get("ADAPTIONLABS_API_KEY")
    if not key:
        print("no ADAPTIONLABS_API_KEY in the environment")
        return 2

    ready, written = [], []
    for meta in datasets(key):
        name = meta.get("name") or ""
        if not name.startswith("sayhitobai_"):
            continue
        status = meta.get("status")
        print(f"{name:42s} {status:10s} rows={meta.get('row_count')}")
        if status != "succeeded":
            continue
        try:
            rows = parse(_get(f"/datasets/{meta['dataset_id']}/download", key))
        except urllib.error.HTTPError as exc:
            print(f"  download refused ({exc.code}): {exc.read()[:120]!r}")
            continue
        mapped, unmapped = [], 0
        for row in rows:
            text = pick(row, TEXT_KEYS)
            label = pick(row, LABEL_KEYS).lower().strip()
            state = label_to_state(label)
            if not text or not state:
                unmapped += 1
                continue
            mapped.append({"utterance": text, "state": state, "intent": label,
                           "speaker": pick(row, ("speaker", "role")) or "bai",
                           "source": name})
        if mapped:
            ready.append((name, len(mapped)))
            if args.merge:
                target = OUT / f"adaption-{name.replace('sayhitobai_', '')}.jsonl"
                target.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in mapped),
                                  encoding="utf-8")
                written.append(str(target))
        print(f"  mapped {len(mapped)} rows, skipped {unmapped}")

    if not ready:
        print("\nnothing finished yet: the runs are still generating on adaption's side")
    for path in written:
        print("wrote", path)
    return 0 if ready else 1


if __name__ == "__main__":
    raise SystemExit(main())

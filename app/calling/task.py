"""A call described as a goal and a schema, not a script.

This is adapted from `callheavy/src/task.py` in tinkrland/heyphony, which got the
shape right: a call is a goal, a `must_collect` schema, a success condition and a
language. The vocabulary (result_status, call_outcome, the four state envelope)
is borrowed from CALL-E's developer docs, credited there, and produced here by
our own code with no vendor in the path.

Why a schema and not prose: a transcript is something a person has to read. A
validated object is something the scheduler can act on. And a schema nobody
checks is a wish, which is why `validate` runs locally on every extracted answer
before anything gets booked.
"""

from __future__ import annotations

import json

RESULT_STATUS = ("pending", "available", "unavailable", "not_applicable")
CALL_OUTCOMES = ("completed", "no_answer", "busy", "declined", None)

# The json-schema features this lane honours. Anything outside it is refused
# before the call, because a model asked for $ref will happily return something
# and the failure then looks like an empty result rather than a bad schema.
SUPPORTED = ("type", "properties", "required", "enum", "description", "items", "additionalProperties")
UNSUPPORTED = ("$ref", "oneOf", "anyOf", "allOf", "not", "patternProperties")

JSON_TYPES = {
    "object": dict,
    "array": list,
    "string": str,
    "number": (int, float),
    "integer": int,
    "boolean": bool,
}

UNKNOWN = "unknown"


def task(goal, must_collect, success, *, notes=None, language=None) -> dict:
    """One call, described before it is placed."""
    return {
        "goal": str(goal or "").strip(),
        "must_collect": must_collect,
        "success": str(success or "").strip(),
        "notes": notes or "",
        "language": language,
    }


def clarifications(item: dict, phone: str | None = None) -> list[dict]:
    """What is missing before this call is worth placing."""
    missing: list[dict] = []
    if not item.get("goal"):
        missing.append({"needs": "goal", "why": "a call without a goal is a wrong number with extra steps"})
    if phone is not None and not str(phone or "").strip():
        missing.append({"needs": "phone", "why": "no number to reach the centre on"})
    if not item.get("must_collect"):
        missing.append({"needs": "must_collect", "why": "without a schema the call returns a summary somebody has to read"})
    else:
        missing.extend(schema_problems(item["must_collect"]))
    if not item.get("success"):
        missing.append({"needs": "success", "why": "how would either side know the call achieved anything"})
    return missing


def schema_problems(schema) -> list[dict]:
    problems: list[dict] = []
    text = json.dumps(schema)
    for feature in UNSUPPORTED:
        if f'"{feature}"' in text:
            problems.append({
                "needs": "schema",
                "unsupported": feature,
                "why": "unsupported by the extraction contract, so it would pass and return an empty object",
            })
    if not isinstance(schema, dict) or schema.get("type") != "object":
        problems.append({"needs": "schema", "unsupported": "root", "why": "the result is an object, because a call has fields"})
    return problems


def normalize(schema) -> dict:
    """One shape for a task's fields.

    Some tasks are written as a json schema and some as a flat field map. The
    validator, the field list and the extraction prompt must all read both, or a
    short call's answer is silently thrown away as an unknown key.
    """
    schema = schema or {}
    if not isinstance(schema, dict) or schema.get("properties"):
        return schema if isinstance(schema, dict) else {}
    properties = {key: spec for key, spec in schema.items()
                  if isinstance(spec, dict) and "type" in spec}
    if not properties:
        return schema
    return {"type": "object", "properties": properties, "required": list(schema.get("required") or [])}


def validate(value, schema, path: str = "$") -> list[dict]:
    """A small validator for exactly the subset a call result needs."""
    problems: list[dict] = []
    schema = normalize(schema)
    if not isinstance(schema, dict):
        return [{"path": path, "problem": "schema", "why": "the schema is an object"}]

    kind = schema.get("type")
    if kind:
        expected = JSON_TYPES.get(kind)
        if expected is None:
            problems.append({"path": path, "problem": "type", "why": f"unsupported type {kind!r}"})
        elif kind == "integer" and isinstance(value, bool):
            problems.append({"path": path, "problem": "type", "why": "a boolean is not an integer"})
        elif not isinstance(value, expected) or (kind != "boolean" and isinstance(value, bool)):
            problems.append({"path": path, "problem": "type", "why": f"expected {kind}, got {type(value).__name__}"})

    if "enum" in schema and value not in (schema.get("enum") or []):
        problems.append({"path": path, "problem": "enum", "why": f"{value!r} is not one of {schema['enum']}"})

    if isinstance(value, dict):
        properties = schema.get("properties") or {}
        for key in schema.get("required") or []:
            if key not in value:
                problems.append({"path": f"{path}.{key}", "problem": "required", "why": "the call was supposed to answer this"})
        for key, subschema in properties.items():
            if key in value:
                problems.extend(validate(value[key], subschema, f"{path}.{key}"))
        if schema.get("additionalProperties") is False:
            for key in value:
                if key not in properties:
                    problems.append({"path": f"{path}.{key}", "problem": "additional", "why": "the schema is strict"})

    if isinstance(value, list) and isinstance(schema.get("items"), dict):
        for index, entry in enumerate(value):
            problems.extend(validate(entry, schema["items"], f"{path}[{index}]"))
    return problems


def envelope(result=None, schema=None, transcript=None, outcome=None, error=None) -> dict:
    """The four state answer, produced locally."""
    problems = validate(result, schema) if (schema and result is not None) else []
    if error:
        status = "not_applicable"
        error = dict(error) if isinstance(error, dict) else {"code": str(error)}
    elif problems:
        status = "unavailable"
        error = {
            "code": "result_invalid",
            "message": "the extracted answer did not survive its own schema",
            "problems": problems,
        }
    elif result is None:
        status = "unavailable"
        error = {"code": "result_failed", "message": "no result was extracted from the transcript"}
    else:
        status = "available"
        error = None

    return {
        "result_status": status,
        "result": result if status == "available" else None,
        "error": error,
        "call_outcome": outcome if outcome in CALL_OUTCOMES else None,
        "transcript": [dict(turn) for turn in (transcript or []) if isinstance(turn, dict)],
    }


def fields(schema: dict) -> list[dict]:
    rows = []
    for key, subschema in (normalize(schema).get("properties") or {}).items():
        subschema = subschema or {}
        rows.append({
            "field": key,
            "type": subschema.get("type"),
            "description": subschema.get("description"),
            "enum": subschema.get("enum"),
        })
    return rows


def extract_prompt(item: dict, transcript: list[dict]) -> str:
    """The question we ask our own model after the call. Deterministic text, diffable, testable."""
    lines = ["a phone call has finished. read the transcript and answer only what was asked for.", ""]
    lines.append(f"the goal of the call was: {item.get('goal')}")
    if item.get("notes"):
        lines.append(f"context: {item['notes']}")
    schema = normalize(item.get("must_collect") or {})
    if schema.get("properties"):
        lines.append("")
        lines.append("answer these fields, and nothing else:")
        for row in fields(schema):
            detail = f"- {row['field']} ({row['type']})"
            if row.get("enum"):
                detail += f", one of {row['enum']}"
            if row.get("description"):
                detail += f": {row['description']}"
            lines.append(detail)
        lines.append("")
        lines.append(f'use the string "{UNKNOWN}" for anything the call did not establish. never guess, '
                     "and never invent a field that is not listed.")
        lines.append(
            f'for a number or a true/false field, "{UNKNOWN}" is the answer unless they actually said it: '
            "never default to 0 and never default to false, because a zero and an unverified "
            "worker are facts, not blanks."
        )
    lines.append("")
    lines.append("transcript:")
    for turn in transcript or []:
        if isinstance(turn, dict):
            speaker = turn.get("speaker") or "unknown"
            lines.append(f"[{turn.get('offset', '?')}] {speaker}: {turn.get('text', '')}")
    lines.append("")
    lines.append("reply with one json object and nothing else.")
    return "\n".join(lines)

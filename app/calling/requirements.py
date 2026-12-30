"""What an urban Indian domestic help centre actually needs to know.

Researched from how agencies and placement centres in metros work, not invented:

* a centre routes by walking distance, so it needs the society or tower and the
  flat, not just the city;
* pricing is quoted per task slot and moves with area, BHK, number of family
  members, hours and whether it is daily or monthly (Bangalore part time
  2,500 to 5,000 a month for one slot; live in 15,000 to 25,000);
* there is no contract in this market. a centre will name a badli when the regular cannot
  come, and that name is the only thing worth having: ask who will come, never what the
  policy is. what the agency charges her is not ours to model;
* gated societies ask for ID and police verification before a gate pass, so
  "police verified" is a real field and not a nice to have;
* cooking is priced and staffed differently by veg or non veg and by how many
  meals, so those are separate questions;
* a trial visit and a notice period are normal, and asking about them up front
  is what stops the daily "is she coming today" call.

Every field below is either something the household should tell us once, or
something the centre must answer on the call. The split matters: we ask the
family only what they know, and the call fills the rest.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .task import UNKNOWN


@dataclass(frozen=True)
class Question:
    """One thing to establish, and why it is worth a turn on the phone."""

    key: str
    label: str
    why: str
    asked_of: str = "centre"  # "household" | "centre"
    enum: tuple[str, ...] = ()


# --- what the household tells us at intake ---------------------------------
HOUSEHOLD_FIELDS: tuple[Question, ...] = (
    Question("society", "society or tower", "a centre routes by walking distance", "household"),
    Question("flat", "flat or house number", "gate entry and no wrong door", "household"),
    Question("area", "locality", "which cluster of workers covers this", "household"),
    Question("city", "city", "which centres exist to call", "household"),
    Question("pincode", "pincode", "same as locality, easier to match", "household"),
    Question("bhk", "home size (1/2/3 BHK)", "a 3 BHK is two workers or double hours", "household"),
    Question("bathrooms", "number of bathrooms", "bathrooms are the slowest part of the visit", "household"),
    Question("family_size", "how many people live there", "utensils and laundry scale with people", "household"),
    Question("frequency", "how often", "daily, alternate days, weekly or one time",
             "household", ("daily", "alternate_days", "weekly", "one_time", "monthly")),
    Question("worker_type", "which kind of help", "cleaning, cooking, both, or care",
             "household", ("cleaning", "cooking", "both", "childcare", "eldercare")),
    Question("cooking_pref", "veg or non veg", "centres staff and price these separately",
             "household", ("veg", "non_veg", "both", "not_applicable")),
    Question("meals", "how many meals", "one meal is a different slot from three", "household"),
    Question("time_window", "preferred time", "morning and evening slots fill first", "household"),
    Question("duration_hours", "hours per visit", "the unit everything is priced in", "household"),
    Question("start_date", "when to start", "today, tomorrow, or from the 1st", "household"),
    Question("verification_required", "police verification needed", "gated societies demand it", "household"),
    Question("budget_note", "what they expect to pay", "so the centre's quote is a comparison, not a surprise", "household"),
    Question("notes", "anything else", "pets, no lift, fourth floor, a strict mother in law", "household"),
)

# --- what the centre must answer before we book ----------------------------
CENTRE_SCHEMA: dict = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "can_serve": {"type": "boolean", "description": "can they send someone for this work in this area"},
        "start_date": {"type": "string", "description": "YYYY-MM-DD they can start, or unknown"},
        "arrival_time": {"type": "string", "description": "clock time the worker will arrive, 24h HH:MM"},
        "duration_hours": {"type": "number", "description": "hours per visit they are quoting for"},
        "frequency_confirmed": {
            "type": "string",
            "enum": ["daily", "alternate_days", "weekly", "one_time", "monthly", "unknown"],
            "description": "the schedule they agreed to",
        },
        "worker_name": {"type": "string", "description": "name of the person who will come"},
        "worker_phone": {"type": "string", "description": "number to reach that person on the day"},
        "rate_amount": {"type": "number", "description": "the money they asked for, in rupees"},
        "rate_basis": {
            "type": "string",
            "enum": ["per_visit", "per_hour", "monthly", "unknown"],
            "description": "what that amount buys",
        },
        "police_verified": {"type": "boolean", "description": "is the worker police verified or ID checked"},
        "worker_languages": {"type": "string", "description": "languages the worker speaks"},
        "scope_agreed": {"type": "string", "description": "the tasks they agreed to, in their words"},
        "alternative_time": {"type": "string", "description": "the nearest slot they offered instead, if any"},
        "decline_reason": {"type": "string", "description": "why they cannot serve this, in their words"},
        "notes": {"type": "string", "description": "anything else the household should know"},
    },
    # Only can_serve is required at the schema level. A centre that declines must
    # still produce a valid answer, and a call that established a yes but never
    # said the scope out loud should not be thrown away: the booking gate below
    # decides what a real arrangement needs.
    "required": ["can_serve"],
}

# The subset that has to be present for a booking to be real, checked after the
# schema passes. A yes without a person and a time is not an arrangement.
BOOKABLE_REQUIRED = ("can_serve", "arrival_time", "worker_name")

UNKNOWN_VALUES = {UNKNOWN, "", None, "none", "null", "not applicable"}


@dataclass
class CentreAnswer:
    """A centre's answer, with the unknown sentinel already stripped out."""

    values: dict = field(default_factory=dict)

    @classmethod
    def from_result(cls, result: dict) -> "CentreAnswer":
        clean = {
            key: value
            for key, value in (result or {}).items()
            if value not in UNKNOWN_VALUES
        }
        return cls(values=clean)

    @property
    def can_serve(self) -> bool:
        return self.values.get("can_serve") is True

    @property
    def bookable(self) -> bool:
        return self.can_serve and all(
            self.values.get(key) not in UNKNOWN_VALUES for key in BOOKABLE_REQUIRED[1:]
        )

    def missing_for_booking(self) -> list[str]:
        # An explicit no ends the questions. An *unknown* answer does not: at the
        # start of the call nothing has been said yet, and treating silence as a
        # refusal hangs up on the first turn.
        if self.values.get("can_serve") is False:
            return []
        return [
            key
            for key in BOOKABLE_REQUIRED[1:]
            if self.values.get(key) in UNKNOWN_VALUES
        ]


def household_gaps(request_fields: dict) -> list[str]:
    """What the family did not say, which the call should establish instead.

    These become extra questions for the centre rather than blockers at intake,
    because the whole point is that the household should not have to know that
    a 3 BHK with two bathrooms is two hours of work.
    """
    gaps = []
    for question in HOUSEHOLD_FIELDS:
        if question.key in {"notes", "budget_note"}:
            continue
        value = request_fields.get(question.key)
        if value in UNKNOWN_VALUES or value == 0:
            gaps.append(question.key)
    return gaps

WORKER_SCHEMA = {
    "coming": {
        "type": "boolean",
        "description": "is she actually coming on the day and in the window asked",
    },
    "arrival_time": {"type": "string", "description": "the clock time she says she will arrive, HH:MM"},
    "rate_amount": {"type": "number", "description": "what she is being paid for this visit, if it comes up"},
    "alternative_time": {"type": "string", "description": "the nearest time she offered instead, if any"},
    "decline_reason": {"type": "string", "description": "why she cannot come, in her words"},
    "notes": {"type": "string", "description": "one short line worth passing to the household"},
}

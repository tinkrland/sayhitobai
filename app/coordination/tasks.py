"""The short calls: worker verification, the 6:30 pulse, the arrival check.

These are not conversations, they are 15 to 40 second confirmations, so each one
gets its own tiny schema and its own spoken script. They run on the same rail as
the booking calls, which means the same "goal, schema, validated answer" contract
applies to a 20 second check as to a two minute negotiation.
"""

from __future__ import annotations

from ..calling.task import UNKNOWN, envelope, extract_prompt, task, validate
from ..languages import CallLanguage
from ..models import Household, Shift
from ..services.sarvam import SarvamClient

WORKER_VERIFY_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "knows_address": {"type": "boolean", "description": "do they know the society, wing and flat"},
        "knows_time": {"type": "boolean", "description": "do they know the arrival time"},
        "knows_scope": {"type": "boolean", "description": "do they know the work and the hours"},
        "will_come": {
            "type": "boolean",
            "description": "only true if she described this house on today's round, not a polite haan",
        },
        "route_today": {"type": "string", "description": "the round she described: order of houses today"},
        "flats_before": {"type": "number", "description": "how many houses before this one today"},
        "leaving_home": {"type": "string", "description": "clock time she leaves her own house, HH:MM"},
        "substitute_name": {"type": "string", "description": "if someone else is coming, their name"},
        "substitute_phone": {"type": "string", "description": "if someone else is coming, their number"},
        "notes": {"type": "string", "description": "one short line in their language"},
    },
    "required": ["will_come"],
}

PULSE_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "route_today": {
            "type": "string",
            "description": "the round she described today: where she starts, which flats, in what order",
        },
        "flats_before": {
            "type": "number",
            "description": "how many houses she has before this one today",
        },
        "leaving_home": {"type": "string", "description": "clock time she is leaving her own house, HH:MM"},
        "eta": {"type": "string", "description": "clock time she will reach this house, HH:MM"},
        "coming_today": {
            "type": "boolean",
            "description": "only true if her described route actually includes this house today",
        },
        "commitment": {
            "type": "string",
            "enum": ["firm", "hedge", "none"],
            "description": "firm only with a clock time for this house; hedge for dekhti hoon / try karungi",
        },
        "substitute_name": {"type": "string", "description": "name of the person coming instead, if any"},
        "substitute_phone": {"type": "string", "description": "number of the person coming instead"},
        "reason": {"type": "string", "description": "why not, in their words, if this house is not on her route"},
        "notes": {"type": "string", "description": "one short line"},
    },
    "required": [],
}

ARRIVAL_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "arrived": {"type": "boolean", "description": "have they reached the house"},
        "eta": {"type": "string", "description": "if not yet, the clock time they will arrive, HH:MM"},
        "notes": {"type": "string", "description": "one short line"},
    },
    "required": ["arrived"],
}


SCOPE_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "understood": {"type": "boolean", "description": "did they understand what changed today"},
        "will_do": {"type": "boolean", "description": "will they do the extra bit today"},
        "notes": {"type": "string", "description": "one short line"},
    },
    "required": ["understood"],
}


def scope_task(shift: Shift, household: Household, language: CallLanguage, note: str) -> dict:
    goal = (
        f"Tell {shift.worker_name} that today the {shift.service or 'work'} changed: {note}. "
        "Confirm they understood, and that it is for today only."
    )
    success = "They understood the change, and whether they will do it today."
    return task(goal, SCOPE_SCHEMA, success,
                notes="Do not offer money for this. It is the favour the house already agreed to.",
                language=language)


ANCHOR_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "done": {"type": "boolean", "description": "was this routine actually done"},
        "note": {"type": "string", "description": "one short line, their words"},
    },
    "required": ["done"],
}


def anchor_task(shift: Shift, household: Household, language: CallLanguage, what: str) -> dict:
    goal = (
        f"Ask {shift.worker_name} whether this was done: {what}. "
        "It is a medical routine for the elder at home. One question, one answer."
    )
    success = "Whether it was done, and one line on why not if it was missed."
    return task(goal, ANCHOR_SCHEMA, success,
                notes="Do not scold. If it was missed, ask when it will be done.",
                language=language)


def _address(shift: Shift, household: Household) -> str:
    parts = [shift.notes or "", household.address or ""]
    return " ".join(part for part in parts if part).strip() or "the house"


def worker_verify_task(shift: Shift, household: Household, language: CallLanguage) -> dict:
    goal = (
        f"Check with {shift.worker_name}, in under 30 seconds, that {_address(shift, household)} "
        f"is on her round today at {shift.arrival_clock}: which houses she has before this one, "
        f"what time she leaves home, and whether she knows the wing, flat and the work "
        f"({shift.scope or 'as agreed'})."
    )
    success = (
        "Her round today with a clock time for this house, or the name and number of the person "
        "coming instead. A bare yes is not an answer: it is what everyone says."
    )
    return task(goal, WORKER_VERIFY_SCHEMA, success,
                notes=f"Reference: {shift.reference_name or 'the agency'}. Do not ask 'aap aa rahi hain?' "
                      "as a yes/no question: she will say yes because it is polite. Ask about the round "
                      "and the time instead, and let the yes fall out of that.",
                language=language)


def pulse_task(shift: Shift, household: Household, language: CallLanguage,
               favour: str = "") -> dict:
    """The 6:30 call, which is not a yes/no question.

    She is awake and deciding her round for the day in this exact window. A "haan"
    costs her nothing and commits her to nothing, and in this market nobody rings
    back to say they are not coming: they simply do not come, and send the badli or
    nobody. So the call works the round out loud instead: where she is starting, how
    many houses are before this one, what time she leaves, what time she reaches
    {address}. A clock time that survives that conversation is the confirmation. A
    polite yes is not.
    """
    goal = (
        f"It is 6:30 in the morning and {shift.worker_name} is deciding her round for today. "
        f"Talk her through it: where she is starting, how many houses she has before "
        f"{_address(shift, household)}, what time she leaves home, and what time she will reach "
        f"this house for the {shift.arrival_clock} shift. Never ask 'aap aa rahi hain?' as a "
        f"yes/no question: she will say haan because it is polite, and then may not come."
    )
    success = (
        "A clock time she will reach this house, arrived at by describing her round, or the name "
        "and number of the person coming in her place. 'Dekhti hoon', 'try karungi', 'subah "
        "batati hoon' or a haan with no time is a hedge, not a confirmation."
    )
    notes = ("It is early morning. Be brief, warm and human, like a neighbour, never like a "
             "call centre. Do not scold, do not argue. Never accept 'bas paanch minute' or "
             "'nikal rahi hoon' as an answer: ask what time she will reach. If she says "
             "someone else is coming, take that person's name and number before the call ends.")
    if favour:
        # One extra sentence, after the round is settled, never before it. A favour asked
        # of somebody who has not yet said what time she is coming turns the call into a
        # negotiation and the round never gets worked out.
        notes += (" Once her round is settled, say this, in her language, and take any answer "
                  "as the answer: " + favour)
    return task(goal, PULSE_SCHEMA, success, notes=notes, language=language)


def arrival_task(shift: Shift, household: Household, language: CallLanguage) -> dict:
    goal = (
        f"Check whether {shift.worker_name} has reached {_address(shift, household)} for the "
        f"{shift.arrival_clock} shift, and if not, what time they will reach."
    )
    success = "Arrived yes or no, and if not, a clock time."
    return task(goal, ARRIVAL_SCHEMA, success, notes="One question, no small talk.", language=language)


SHORT_SCRIPTS = {
    "verify": {
        "hi": "{name} दीदी, नमस्ते। मैं {ref} से बोल रहा हूँ। आज {clock} बजे {where} जाना है, आपको पता है ना?",
        "ta": "{name}, வணக்கம். இன்று {clock} மணிக்கு {where} வரணும், தெரியுமா?",
        "en": "Hello {name}, calling from {ref}. You are going to {where} at {clock} today, right?",
    },
    "pulse": {
        "hi": "{name} दीदी, नमस्ते। बस पूछना था, आज आपका राउट क्या है? {where} कितने बजे पहुँचेंगी?",
        "ta": "{name}, வணக்கம். இன்று உங்கள் ரவுண்ட் என்ன? {where} எத்தனை மணிக்கு வருவீங்க?",
        "en": "Hi {name}, morning. What's your round today? What time will you reach {where}?",
    },
    "anchor": {
        "hi": "{name} दीदी, {note} — हो गया? हाँ या नहीं।",
        "ta": "{name}, {note} — முடிந்ததா? ஆம் அல்லது இல்லை.",
        "en": "{name}, {note} — done? Yes or no.",
    },
    "scope": {
        "hi": "{name} दीदी, नमस्ते। आज थोड़ा बदलाव है: {note}। सिर्फ आज के लिए। ठीक है?",
        "ta": "{name}, வணக்கம். இன்று சிறு மாற்றம்: {note}. இன்று மட்டும். சரியா?",
        "en": "Hi {name}, a small change today: {note}. Today only. Is that alright?",
    },
    "arrival": {
        "hi": "{name} दीदी, पहुँच गईं {where}? कितने बजे तक पहुँचेंगी?",
        "ta": "{name}, {where} வந்துவிட்டீர்களா? எத்தனை மணிக்கு?",
        "en": "Hi {name}, have you reached {where}? What time will you get there?",
    },
}


def opening_for(kind: str, shift: Shift, household: Household, language: CallLanguage) -> str:
    scripts = SHORT_SCRIPTS.get(kind, SHORT_SCRIPTS["pulse"])
    template = scripts.get(language.locale.split("-")[0], scripts["en"])
    return template.format(
        name=shift.worker_name or "didi",
        ref=shift.reference_name or "sayhitobai",
        clock=shift.arrival_clock,
        where=household.short_address or _address(shift, household),
        note=getattr(shift, "scope_note", "") or shift.scope,
    )


class ShortCallAgent:
    """A three or four turn confirmation call, same JSON protocol as the booking agent."""

    def __init__(
        self,
        *,
        item: dict,
        kind: str,
        shift: Shift,
        household: Household,
        language: CallLanguage,
        sarvam: SarvamClient | None,
        max_turns: int = 4,
    ):
        self.item = item
        self.kind = kind
        self.shift = shift
        self.household = household
        self.language = language
        self.sarvam = sarvam
        self.max_turns = max_turns
        self.values: dict = {}
        self.transcript: list[dict] = []
        self.turns = 0
        self.closing = False
        self.finished_reason: str | None = None
        self._capturable = set((item["must_collect"].get("properties") or {}).keys())

    # -- conversation -----------------------------------------------------
    async def opening(self) -> str:
        line = opening_for(self.kind, self.shift, self.household, self.language)
        self.transcript.append({"speaker": "agent", "text": line})
        self.turns += 1
        return line

    async def respond(self, utterance: str) -> str | None:
        self.transcript.append({"speaker": "worker", "text": utterance})
        if self.turns >= self.max_turns:
            self.closing = True
            return None
        self.turns += 1
        payload = await self._ask(utterance)
        say = str(payload.get("say") or "").strip()
        captured = payload.get("captured") if isinstance(payload.get("captured"), dict) else {}
        for key, value in captured.items():
            if key in self._capturable and value not in (None, "", UNKNOWN):
                self.values[key] = value
        self.closing = bool(payload.get("closing")) or self._settled()
        if say:
            self.transcript.append({"speaker": "agent", "text": say})
        return say or None

    def _settled(self) -> bool:
        if self.kind == "verify":
            return "will_come" in self.values and "knows_address" in self.values
        if self.kind == "pulse":
            return "coming_today" in self.values
        return "arrived" in self.values

    async def _ask(self, utterance: str) -> dict:
        if self.sarvam is None:
            return {}
        system = self._system()
        user = (
            f"CALL KIND: {self.kind}\n"
            f"TURN {self.turns} OF {self.max_turns}\n"
            f"ALREADY CAPTURED: {self.values or 'nothing yet'}\n\n"
            f'THEY JUST SAID: "{utterance}"'
        )
        try:
            return await self.sarvam.complete_json(system, user)
        except Exception:
            return {}

    def _system(self) -> str:
        fields = ", ".join(sorted(self._capturable))
        return (
            "You are making a very short phone confirmation call for sayhitobai, a domestic help "
            f"coordination service in India. Speak only {self.language.spoken_name}. "
            "One short sentence per turn, warm and human, never more than one question.\n\n"
            f"GOAL: {self.item['goal']}\n"
            f"CONTEXT: {self.item.get('notes') or 'nothing else'}\n\n"
            "If they hedge (dekhti hoon, karta hoon, try karungi) do not accept it as a yes: "
            "gently ask for a clock time.\n"
            "Reply with one JSON object only: "
            '{"say": "<what you say next>", "captured": {<fields heard>}, "closing": false}\n'
            f"FIELDS YOU MAY CAPTURE: {fields}"
        )

    # -- answer -----------------------------------------------------------
    async def finalize(self) -> dict:
        result = dict(self.values) or None
        if result is not None:
            problems = validate(result, self.item["must_collect"])
            if problems:
                result = None
        return envelope(
            result=result,
            schema=self.item["must_collect"],
            transcript=self.transcript,
            outcome="completed" if result else "no_answer",
        )

    def extract_prompt(self) -> str:
        return extract_prompt(self.item, self.transcript)

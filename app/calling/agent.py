"""The goal-oriented calling agent.

Two ways in, because a call can reach us two ways:

* live, turn by turn, for a rail that hands us the conversation as it happens;
* as a finished transcript, for a rail that only returns what was said.

Both end at the same place: a schema-validated object or an honest
`unavailable`, never a paragraph someone has to interpret. No dialer lives here
and no audio is touched, which is deliberate: the transport is somebody else's
job, the goal is ours.
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field

from ..languages import CallLanguage
from ..models import HelpRequest, Provider
from ..services.sarvam import SarvamClient
from .plan import build_task, opening_line, system_prompt
from .task import normalize
from .requirements import CENTRE_SCHEMA, CentreAnswer
from .task import UNKNOWN, envelope, extract_prompt, validate

CAPTURABLE = set((CENTRE_SCHEMA.get("properties") or {}).keys())


@dataclass
class Turn:
    say: str
    closing: bool = False
    captured: dict = field(default_factory=dict)


class GoalCallAgent:
    """Holds the goal, fills the schema, decides when the call is done."""

    def __init__(
        self,
        *,
        request: HelpRequest,
        provider: Provider,
        language: CallLanguage,
        sarvam: SarvamClient | None = None,
        max_turns: int = 10,
        max_seconds: int = 240,
    ):
        self.request = request
        self.provider = provider
        self.language = language
        self.sarvam = sarvam
        self.item = build_task(request, provider, language)
        # what this call is allowed to bring back comes from its own task, not from
        # a list of centre fields: her own call answers about her round
        declared = (normalize(self.item.get("must_collect") or {}).get("properties") or {})
        self.capturable = set(declared) | set(CAPTURABLE)
        self.max_turns = max_turns
        self.max_seconds = max_seconds
        self.values: dict = {}
        self.transcript: list[dict] = []
        self.turns = 0
        self.closing = False
        self.finished_reason: str | None = None
        self._started = time.monotonic()

    # -- state ------------------------------------------------------------
    @property
    def elapsed(self) -> float:
        return time.monotonic() - self._started

    @property
    def audience(self) -> str:
        return self.item.get("audience") or "centre"

    def _missing(self) -> list[str]:
        if self.audience == "worker":
            # her own call has two questions, and neither of them is who she is
            return [key for key in ("coming", "arrival_time") if key not in self.values]
        if self.values.get("can_serve") is False:
            return []
        missing: list[str] = []
        if "can_serve" not in self.values:
            missing.append("can_serve")
        missing.extend(CentreAnswer(values=self.values).missing_for_booking())
        # Gate entry is a household requirement, not a nice to have, so it is a
        # question the call has to hear answered rather than assume.
        if self.request.verification_required and "police_verified" not in self.values:
            missing.append("police_verified")
        return missing

    @property
    def bookable(self) -> bool:
        if self.audience == "worker":
            return bool(self.values.get("coming")) and bool(self.values.get("arrival_time"))
        return CentreAnswer(values=self.values).bookable

    def _state_block(self) -> str:
        known = ", ".join(f"{k}={v}" for k, v in self.values.items()) or "nothing yet"
        missing = ", ".join(self._missing()) or "nothing, the call has what it needs"
        return (
            f"TURN {self.turns + 1} OF {self.max_turns}\n"
            f"ALREADY CAPTURED: {known}\n"
            f"STILL NEEDED: {missing}"
        )

    # -- conversation -----------------------------------------------------
    async def opening(self) -> Turn:
        return await self._ask("START THE CALL. One line of introduction, then the first question.")

    async def respond(self, utterance: str) -> Turn:
        self.transcript.append({"speaker": "centre", "text": utterance})
        if self._spent():
            return self._close("timed_out")
        return await self._ask(f'THEY JUST SAID: "{utterance}"')

    def silence(self) -> Turn:
        self.transcript.append({"speaker": "centre", "text": "(silence)"})
        if self._silences >= 1 or self._spent():
            return self._close("no_answer")
        self._silences += 1
        return Turn(say=self._fallback("again"), closing=False)

    _silences = 0

    async def _ask(self, instruction: str) -> Turn:
        self.turns += 1
        say = ""
        payload: dict = {}
        if self.sarvam is not None:
            for attempt in range(2):
                try:
                    payload = await self.sarvam.complete_json(
                        system_prompt(self.item, self.language),
                        f"{self._state_block()}\n\n{instruction}",
                    )
                    break
                except Exception:
                    payload = {}
                    if attempt == 0:
                        await asyncio.sleep(0.5)
        say = str(payload.get("say") or "").strip()
        captured = payload.get("captured") if isinstance(payload.get("captured"), dict) else {}
        self._absorb(captured)
        if not say:
            # A model hiccup is not a silent line. Ask them to bear with us
            # rather than accusing them of not being there.
            say = self._fallback("hold" if not payload else ("close" if self.closing else "again"))

        closing = bool(payload.get("closing")) or not self._missing()
        self.transcript.append({"speaker": "agent", "text": say})
        if closing:
            self.closing = True
            self.finished_reason = self.finished_reason or "completed"
        return Turn(say=say, closing=closing, captured=dict(self.values))

    def _spent(self) -> bool:
        return self.turns >= self.max_turns or self.elapsed >= self.max_seconds

    def _close(self, reason: str) -> Turn:
        self.closing = True
        self.finished_reason = self.finished_reason or reason
        line = self._fallback("close")
        self.transcript.append({"speaker": "agent", "text": line})
        return Turn(say=line, closing=True, captured=dict(self.values))

    def _absorb(self, captured: dict) -> None:
        for key, value in captured.items():
            if key not in self.capturable or value in (None, "", UNKNOWN):
                continue
            self.values[key] = _coerce(key, value)
        if self.values.get("can_serve") is False:
            # A no ends the questions about arrival and rates.
            for key in ("arrival_time", "worker_name", "worker_phone", "rate_amount"):
                self.values.pop(key, None)

    def _fallback(self, kind: str) -> str:
        name = self.language.spoken_name
        if kind == "hold":
            return {
                "Hindi": "एक मिनट, मैं देखता हूँ।",
                "Tamil": "ஒரு நிமிடம், பார்க்கிறேன்.",
            }.get(name, "One moment, let me check.")
        if kind == "again":
            return {
                "Hindi": "माफ़ कीजिए, आवाज़ नहीं आई। क्या आप सुन रहे हैं?",
                "Tamil": "மன்னிக்கவும், கேட்கவில்லை. நீங்கள் கேட்கிறீர்களா?",
            }.get(name, "Sorry, I could not hear you. Are you there?")
        return {
            "Hindi": "ठीक है, धन्यवाद। घर वालों को जानकारी भेज दी जाएगी। नमस्ते।",
            "Tamil": "சரி, நன்றி. விவரங்களை அனுப்புகிறோம்.",
        }.get(name, "Alright, thank you. I will pass this on. Goodbye.")

    def greeting(self) -> str:
        return opening_line(self.request, self.provider, self.language)

    # -- answers ----------------------------------------------------------
    def result(self) -> dict | None:
        """The captured values, or None if the call established nothing."""
        if not self.values:
            return None
        clean = {key: _coerce(key, value) for key, value in self.values.items()}
        # A yes without a person and a time is not an arrangement.
        if clean.get("can_serve") is True and not self.bookable:
            clean.setdefault("notes", "")
        return clean

    async def finalize(self) -> dict:
        """End of call: fill any gap from the whole transcript, then answer.

        Turn by turn capture is what makes the conversation feel responsive, but
        a model that spends a turn asking a follow-up will sometimes forget to
        record what it was just told. The transcript does not forget, so the
        answer is assembled from it before the schema is checked.
        """
        if self.sarvam is not None and self.transcript and not self.bookable:
            await self._merge_from_transcript()
        return self.envelope()

    async def _merge_from_transcript(self) -> None:
        try:
            payload = await self.sarvam.complete_json(
                "You extract structured answers from a phone transcript. "
                "Reply with one JSON object and nothing else.",
                extract_prompt(self.item, self.transcript),
            )
        except Exception:
            return
        if not isinstance(payload, dict):
            return
        for key, value in payload.items():
            if key not in self.capturable or value in (None, "", UNKNOWN):
                continue
            self.values.setdefault(key, _coerce(key, value))

    def envelope(self) -> dict:
        # the answer is checked against this call's own task, not against a centre's
        return envelope(
            result=self.result(),
            schema=self.item.get("must_collect") or CENTRE_SCHEMA,
            transcript=self.transcript,
            outcome=_outcome(self.finished_reason, self.values),
        )

    async def extract_from_transcript(self, transcript: list[dict]) -> dict:
        """For a rail that returns a finished transcript instead of turns.

        Same contract, different door: the model is asked the deterministic
        extraction prompt and the answer goes through the same validator.
        """
        self.transcript = transcript or []
        if self.sarvam is None:
            return envelope(result=None, schema=self.item.get("must_collect") or CENTRE_SCHEMA,
                            transcript=self.transcript, outcome="completed")
        try:
            payload = await self.sarvam.complete_json(
                "You extract structured answers from a phone transcript. Reply with one JSON object.",
                extract_prompt(self.item, self.transcript),
            )
        except Exception:
            payload = {}
        if isinstance(payload, dict):
            self._absorb(payload)
        self.finished_reason = self.finished_reason or "completed"
        return self.envelope()

    def validate_result(self, result: dict) -> list[dict]:
        return validate(result, CENTRE_SCHEMA)


def _outcome(reason: str | None, values: dict) -> str:
    if reason == "no_answer":
        return "no_answer"
    if reason == "timed_out":
        return "busy"
    if values.get("can_serve") is False:
        return "declined"
    return "completed"


def _coerce(key: str, value):
    if key in {"can_serve", "police_verified", "coming", "arrived", "understood",
               "will_do", "done", "knows_address", "knows_time", "will_come"}:
        if isinstance(value, bool):
            return value
        text = str(value).strip().lower()
        return text in {"true", "yes", "haan", "ha", "1", "y", "verified"}
    if key in {"duration_hours", "rate_amount"}:
        try:
            return float(str(value).replace("₹", "").replace(",", "").strip())
        except ValueError:
            return value
    return str(value).strip()

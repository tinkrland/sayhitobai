"""Does "haan" mean yes?

The whole product rests on this file. In this market a phone yes is often
"I'll come if nothing closer turns up", so a literal system books a slot that
was never committed and the household finds out at 9 am.

This is deliberately deterministic: phrase lists and a time anchor, no model.
A model can be argued with, and a booking decision should not be. The lists are
multilingual because the hedge is not an English phenomenon.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta

CONFIRMED = "confirmed"
TENTATIVE = "tentative"
DECLINED = "declined"

# "no" first: a decline outranks any yes in the same sentence.
DECLINE_MARKERS = (
    "nahi aa", "nahi aaungi", "nahi aaunga", "nahi aa paungi", "nahi aa payungi",
    "nahi ho payega", "nahi ho paayega", "nahi kar paungi", "nahi kar paayenge",
    "nahi bhej", "bhej nahi", "aaj band", "band hai", "chhutti", "chutti",
    "gaon ja rahi", "gaon ja raha", "gaon jana", "bahar ja rahi", "bahar gayi",
    "can't come", "cannot come", "not coming", "won't come", "no one available",
    "kisi ko nahi bhej", "koi nahi hai", "nahi aayengi", "nahi aayega",
    "नहीं आ", "नहीं भेज", "नहीं हो पाएगा", "छुट्टी", "गाँव जा", "गांव जा", "बंद है",
    "வர முடியாது", "வரமாட்ட", "வேண்டாம்",
    "আসতে পারব না", "আসব না",
    "येणार नाही", "येऊ शकत नाही",
)

# A centre's "kal kisi ko bhej denge" is deliberately NOT in the confirm list: it is
# a promise to go and ask somebody else, and it becomes a booking only when the
# person it names has been rung and said a time. See social.PROXY.

# The polite yes. These are the soft nos that look like commitment.
HEDGE_MARKERS = (
    "dekhti hoon", "dekhti hu", "dekh ke batati", "dekh kar batati", "dekh leti",
    "karta hoon", "karti hoon", "kar deti hoon", "try karti", "try karta",
    "koshish", "batati hoon", "batati hu", "bata dungi", "bata dunga",
    "subah batati", "shaam tak bata", "baad mein bata", "phone karti hoon",
    "ho sakta hai", "shayad", "pata nahi", "malum nahi", "confirm nahi",
    "pakka nahi", "sochenge", "soch ke", "dekhna padega", "aana padega dekhte",
    "maybe", "i'll try", "let me check", "will let you know", "not sure",
    "देखती हूँ", "देखती हूं", "देख लेती", "करती हूँ", "कोशिश", "बताती हूँ",
    "बताती हूं", "शायद", "पता नहीं", "मालूम नहीं", "पक्का नहीं", "सोचेंगे",
    "பார்க்கிறேன்", "சொல்கிறேன்", "உறுதி இல்லை",
    "দেখি", "জানিয়ে দেব", "নিশ্চিত না",
    "बघते", "सांगते", "नक्की नाही",
)

CONFIRM_MARKERS = (
    "aa jaungi", "aa jaunga", "aa jaayegi", "aa jayegi", "aa jaayenge", "aa jayenge",
    "aa rahi hoon", "aa raha hoon", "aa rahi hu", "pahunch jaungi", "pahunch jaunga",
    "pahunch jaayegi", "aaungi", "aaunga", "aa jayengi",
    "aa jayengi", "aa jayenga", "pahunch jayengi", "pahunch jayega",
    "pakka", "pakka aa", "yes", "haan ji aa", "haan aa", "ha aa",
    "आ जाऊँगी", "आ जाऊंगी", "आ जाएगी", "आ जाएंगे", "आ जाएँगी", "आएँगी", "पहुँच जाऊँगी",
    "भेज देंगे", "भेज सकते", "भेज सकती", "भेजेंगे", "भेजेगी",
    "भेज रहे", "पक्का",
    "வருகிறேன்", "அனுப்புகிறோம்", "நிச்சயம்",
    "আসব", "পাঠাব",
    "येईन", "पाठवू",
)

WEAK_YES = ("haan", "ha", "han", "theek hai", "thik hai", "ok", "okay", "ji",
            "हाँ", "हां", "ठीक है", "ஆமாம்", "হ্যাঁ", "हो")

HOUR_WORDS = {
    "ek": 1, "do": 2, "teen": 3, "char": 4, "chaar": 4, "paanch": 5, "panch": 5,
    "chhah": 6, "chah": 6, "chhe": 6, "saat": 7, "aath": 8, "nau": 9, "nau": 9,
    "das": 10, "gyarah": 11, "barah": 12,
    "एक": 1, "दो": 2, "तीन": 3, "चार": 4, "पाँच": 5, "पांच": 5, "छह": 6, "छः": 6,
    "सात": 7, "आठ": 8, "नौ": 9, "दस": 10, "ग्यारह": 11, "बारह": 12,
    "ஒன்று": 1, "இரண்டு": 2, "மூன்று": 3, "நான்கு": 4, "ஐந்து": 5, "ஆறு": 6,
    "ஏழு": 7, "எட்டு": 8, "ஒன்பது": 9, "பத்து": 10,
}

_HOUR = "|".join(sorted(HOUR_WORDS, key=len, reverse=True))
# No \b around the hour: Python's word boundaries behave badly around Indic
# vowel signs (a letter plus a combining mark is not one "word" to it), so a
# boundary before "सात" fails and every Devanagari clock time reads as silence.
CLOCK_RE = re.compile(rf"(?P<hour>\d{{1,2}}|{_HOUR})\s*(?::|\.)?\s*(?P<minute>\d{{2}})?\s*(?:baje|bje|बजे|बजी|மணிக்கு|மணி|টায়|वाजता)", re.I)
NUM_MINUTES_RE = re.compile(r"(\d{1,3})\s*(?:minute|min|मिनट|நிமிஷ)", re.I)
HALF_HOUR_RE = re.compile(r"(aadha|adha|aadhe|आधा|அரை)\s*(ghanta|ghante|घंटा|घंटे|மணி)", re.I)
HOUR_DELAY_RE = re.compile(r"\b(ek|do|ek\s+ghanta|दो|एक)\s*(ghanta|ghante|घंटा|घंटे)\b", re.I)
PM_WORDS = ("shaam", "sham", "dopahar", "raat", "evening", "afternoon", "night",
            "शाम", "दोपहर", "रात", "मாலை", "இரவு")
AM_WORDS = ("subah", "savere", "morning", "सुबह", "सवेरे", "காலை")


@dataclass(frozen=True)
class Commitment:
    kind: str
    reason: str
    anchor: str = ""  # "HH:MM" when they named a time

    @property
    def is_commitment(self) -> bool:
        return self.kind == CONFIRMED


def _has(text: str, markers: tuple[str, ...]) -> str:
    for marker in markers:
        if marker in text:
            return marker
    return ""


def time_anchor(text: str, *, default_meridiem: str = "am") -> str:
    """The clock time they actually said, or "" if they did not name one."""
    lowered = text.lower()
    match = CLOCK_RE.search(lowered)
    if not match:
        return ""
    raw_hour = match.group("hour")
    hour = int(raw_hour) if raw_hour.isdigit() else HOUR_WORDS.get(raw_hour, -1)
    if hour < 0:
        return ""
    minute = int(match.group("minute") or 0)
    if any(word in lowered for word in ("saadhe", "sadhe", "साढ़े", "साढे")):
        minute = 30
    elif any(word in lowered for word in ("sawa", "सवा")):
        minute = 15
    elif any(word in lowered for word in ("paune", "पौने")):
        hour, minute = (hour - 1) % 12 or 12, 45

    if any(word in lowered for word in PM_WORDS):
        if hour < 12:
            hour += 12
    elif any(word in lowered for word in AM_WORDS):
        hour = hour % 12
    elif default_meridiem == "pm" and hour < 12:
        hour += 12
    elif hour == 12 and default_meridiem == "am":
        hour = 0
    if not 0 <= hour <= 23:
        return ""
    return f"{hour:02d}:{minute:02d}"


def classify(text: str, *, default_meridiem: str = "am") -> Commitment:
    """Read one utterance the way the market reads it."""
    lowered = (text or "").lower().strip()
    if not lowered:
        return Commitment(TENTATIVE, "nothing_said")

    declined = _has(lowered, DECLINE_MARKERS)
    if declined:
        return Commitment(DECLINED, f"decline:{declined}")

    hedged = _has(lowered, HEDGE_MARKERS)
    if hedged:
        return Commitment(TENTATIVE, f"hedge:{hedged}", time_anchor(lowered, default_meridiem=default_meridiem))

    anchor = time_anchor(lowered, default_meridiem=default_meridiem)
    confirmed = _has(lowered, CONFIRM_MARKERS)
    if confirmed:
        # A yes with a clock time is the only kind that survives the morning.
        if anchor:
            return Commitment(CONFIRMED, f"commit:{confirmed}", anchor)
        return Commitment(TENTATIVE, "yes_without_a_time", "")

    if _has(lowered, WEAK_YES):
        return Commitment(TENTATIVE, "weak_yes", anchor)
    return Commitment(TENTATIVE, "unclear", anchor)


def press_line(name: str, anchor: str, language: str) -> str:
    """The gentle push for a clock time, in their language."""
    if anchor:
        target = anchor
    else:
        target = "9:00"
    if language.startswith("hi"):
        return f"दीदी, तो {target} बजे पक्का समझें ना? मुझे घर वालों को बताना है।"
    if language.startswith("ta"):
        return f"அக்கா, {target} மணிக்கு நிச்சயம் வருவீங்களா? வீட்டுக்கு சொல்லணும்."
    if language.startswith("bn"):
        return f"দিদি, তাহলে {target} টায় পাকা, তাই না? বাড়িতে জানাতে হবে।"
    return f"So {target} is confirmed then? I need to tell the house."


def drift_eta(text: str, now: datetime) -> tuple[str | None, bool]:
    """A late message, turned into either a real time or a request for one.

    Returns (eta_iso or None, needs_press). "bas paanch minute" is not an
    answer, it is a hope, so it comes back as needs_press with no eta.
    """
    lowered = (text or "").lower()
    anchor = time_anchor(lowered, default_meridiem="am")
    if anchor:
        hour, minute = (int(part) for part in anchor.split(":"))
        eta = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if eta < now - timedelta(hours=6):
            eta += timedelta(days=1)
        return eta.isoformat(), False

    half = HALF_HOUR_RE.search(lowered)
    if half:
        return (now + timedelta(minutes=30)).isoformat(), False

    minutes = NUM_MINUTES_RE.search(lowered)
    if minutes:
        value = int(minutes.group(1))
        # A five minute promise from a worker two lanes away is not a plan.
        if value <= 10:
            return None, True
        return (now + timedelta(minutes=value)).isoformat(), False

    hour_delay = HOUR_DELAY_RE.search(lowered)
    if hour_delay:
        value = 2 if hour_delay.group(1).strip() in {"do", "दो"} else 1
        return (now + timedelta(hours=value)).isoformat(), False

    if any(word in lowered for word in ("nikal rahi", "nikal chuki", "on the way",
                                        "aa rahi hoon", "aa rahi hu", "निकल", "ரயிலில்")):
        return None, True
    return None, False


def worker_utterances(turns: list[dict]) -> list[str]:
    """Everything the other side said, in order."""
    speakers = {"worker", "centre", "other"}
    return [str(turn.get("text") or "") for turn in (turns or []) if turn.get("speaker") in speakers]


def assess(turns: list[dict] | list[str], *, default_meridiem: str = "am") -> Commitment:
    """Read a whole call, not one line of it.

    A commitment is assembled across turns: "haan bhej sakte hain" in one breath,
    the clock time in the next, the name after that. Reading only the last line
    turns that into a hedge, which is how a real booking gets dropped. What still
    wins is the later signal: a hedge or a no after a yes is not a yes.
    """
    lines = turns if turns and isinstance(turns[0], str) else worker_utterances(turns)  # type: ignore[arg-type]
    yes_at = hedge_at = decline_at = None
    anchor = ""

    for index, line in enumerate(lines):
        lowered = str(line or "").lower()
        if _has(lowered, DECLINE_MARKERS):
            decline_at = index
        if _has(lowered, HEDGE_MARKERS):
            hedge_at = index
        if _has(lowered, CONFIRM_MARKERS) or _has(lowered, WEAK_YES):
            yes_at = index
        found = time_anchor(lowered, default_meridiem=default_meridiem)
        if found:
            anchor = found

    if decline_at is not None and (yes_at is None or decline_at > yes_at):
        return Commitment(DECLINED, "declined_late_in_the_call", anchor)
    if yes_at is None:
        return Commitment(TENTATIVE, "no_commitment", anchor)
    if hedge_at is not None and hedge_at > yes_at:
        return Commitment(TENTATIVE, "hedged_after_yes", anchor)
    if anchor:
        return Commitment(CONFIRMED, "yes_with_a_time", anchor)
    return Commitment(TENTATIVE, "yes_without_a_time", "")

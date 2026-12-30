"""The social-state layer: what a sentence actually commits her to.

A model trained on western corporate politeness hears "haan, dekhti hoon" and
answers "confirmed", because in that world words are taken at face value. In an
indian household's morning the words are a social act, not a contract: a haan is
politeness, "kal kisi ko bhej denge" is a centre that has not rung anyone, and
silence is not a timeout error, it is the answer.

So the speech act is mapped to a hard state *before* any model is asked anything,
and the state decides what happens next. The model reads; this file rules.

    polite hedge        -> soft_hedge       never confirmed, fallback stays warm
    proxy promise       -> proxy_unverified must extract the worker's own number
    silence at 07:00    -> silent_drop      treated exactly like "nahi aaungi"
    "bas 5 minute"      -> time_compression +25-40 min, and ask for a landmark
"""

from __future__ import annotations

import re
from dataclasses import dataclass

FIRM = "firm"
SOFT_HEDGE = "soft_hedge"
PROXY = "proxy_unverified"
DECLINE = "declined"
TIME_COMPRESSION = "time_compression"
SILENCE = "silent_drop"
UNKNOWN = "unknown"

BOOKABLE = {FIRM}
KEEP_CHASING = {SOFT_HEDGE, PROXY, UNKNOWN, TIME_COMPRESSION}

DECLINE_MARKERS = (
    "nahi aa", "nahi aaungi", "nahi aaunga", "nahi aa paungi", "nahi ho payega",
    "chutti", "chhutti", "aaj band", "band hai", "gaon ja", "gaon jana",
    "can't come", "cannot come", "not coming", "won't come", "no one available",
    "kisi ko nahi bhej", "koi nahi hai", "नहीं आ", "नहीं भेज", "छुट्टी", "गाँव जा",
    "வர முடியாது", "আসতে পারব না", "येणार नाही",
)

HEDGE_MARKERS = (
    "dekhti hoon", "dekhti hu", "dekh ke batati", "dekh leti", "dekhte hain",
    "karta hoon", "karti hoon", "kar deti hoon", "try karti", "try karta",
    "koshish", "batati hoon", "bata dungi", "subah batati", "baad mein bata",
    "ho sakta hai", "shayad", "pata nahi", "malum nahi", "confirm nahi",
    "pakka nahi", "soch ke", "dekhna padega", "maybe", "i'll try",
    "let me check", "will let you know", "not sure",
    "देखती हूँ", "देखती हूं", "देख लेती", "करती हूँ", "कोशिश", "बताती हूँ",
    "शायद", "पता नहीं", "पक्का नहीं", "பார்க்கிறேன்", "சொல்கிறேன்", "দেখি",
    "জানিয়ে দেব", "बघते", "सांगते",
)

# The centre's promise, which is a promise to go and ask somebody else.
PROXY_MARKERS = (
    "kisi ko bhej denge", "kisi ko bhejenge", "kisi ko bhej dena", "koi bhej denge",
    "aapko koi bhej", "hum bhej denge", "bhej denge", "bhej dena", "bhejenge",
    "arrange kar denge", "dekh ke batayenge", "check karke batayenge",
    "abhi nahi hai", "abhi koi nahi", "kal kisi ko", "centre se baat",
    "we will send someone", "we'll send", "will arrange",
    "किसी को भेज देंगे", "भेज देंगे", "इंतज़ाम कर देंगे", "देख के बताएंगे",
)

# "I'm almost there", said from a bus stop three lanes away.
TIME_COMPRESSION_MARKERS = (
    "bas paanch minute", "bas 5 minute", "paanch minute", "5 minute", "5 min",
    "panch minute", "nikal rahi hoon", "nikal gayi hoon", "nikal chuki",
    "raste mein hoon", "aa rahi hoon", "pahunch rahi hoon", "bas pahunchi",
    "thodi der mein", "on the way", "almost there", "just 5 minutes",
    "पाँच मिनट", "पांच मिनट", "निकल रही हूँ", "रास्ते में", "आ रही हूँ",
)

FIRM_MARKERS = (
    "aa jaungi", "aa jaunga", "aa jayengi", "aa jayenge", "aaungi", "aaunga",
    "pahunch jaungi", "pahunch jaunga", "aa jayengi", "aa rahi hoon",
    "आ जाऊँगी", "आ जाऊंगी", "आएँगी", "पहुँच जाऊँगी",
)

LANDMARK_QUESTION = "abhi aap kahan tak pahunchi hain? koi pehchaan bata dijiye, main didi ko bata deta hoon"


@dataclass
class SocialRead:
    """One sentence, read as a social act, with the rule it triggers."""

    state: str
    evidence: str = ""
    next_action: str = ""
    buffer_minutes: int = 0
    ask: str = ""

    @property
    def bookable(self) -> bool:
        return self.state in BOOKABLE

    @property
    def keeps_chasing(self) -> bool:
        return self.state in KEEP_CHASING


# markers added after measuring against climate/data/social-states.jsonl: the
# transliterated and the two southern scripts that the first pass missed
TIME_COMPRESSION_MARKERS = TIME_COMPRESSION_MARKERS + (
    "வந்துட்டேன்", "நிமிஷம்", "நிமிடம்", "পাঁচ মিনিট", "মিনিট", "ricsha", "riksha",
)
HEDGE_MARKERS = HEDGE_MARKERS + ("baghte", "sangte", "sangu", "baghto", "बघते")

CLOCK_PATTERNS = (
    r"\b\d{1,2}(?::\d{2})?\s*(?:baje|bje|am|pm)\b",
    r"(?:ek|do|teen|char|chaar|paanch|panch|chhe|che|chhah|saat|aath|nau|das|gyarah|barah)\s*(?:baje|bje)",
    r"[\u0966-\u096f]{1,2}\s*\u092c\u091c\u0947",
    r"\u0bae\u0ba3\u0bbf\u0b95\u0bcd\u0b95\u0bc1",
    r"\u099f\u09be\u09b0|\u099f\u09be\b|\u09a8\u09be\u0997\u09be\u09a6",
    r"\u0935\u093e\u091c\u0924\u093e|\u0935\u093e\u091c\u0932\u0947",
    r"\u09b8\u09be\u0922\u09bc\u0947",
)


def _clock(text: str) -> str:
    for pattern in CLOCK_PATTERNS:
        found = re.search(pattern, text)
        if found:
            return found.group(0)
    return ""


def _hit(text: str, markers: tuple[str, ...]) -> str:
    for marker in markers:
        if marker in text:
            return marker
    return ""


def classify(text: str, *, from_centre: bool = False, context: str = "booking") -> SocialRead:
    """Read one utterance. Deterministic, so it can decide a booking.

    context="booking" is the sourcing call, where the question is whether a shift
    is on. context="arrival" is the check-in after the start time, where the
    question is where she physically is, and time compression is the thing to
    catch.
    """
    clean = (text or "").strip().lower()
    clean = re.sub(r"\s+", " ", clean)

    if not clean:
        return SocialRead(
            state=SILENCE,
            next_action="re_dispatch",
            ask="",
        )

    # a centre that has not rung anybody outranks the rest of its sentence
    if from_centre:
        proxy = _hit(clean, PROXY_MARKERS)
        if proxy:
            return SocialRead(
                state=PROXY,
                evidence=proxy,
                next_action="extract_direct_number",
                ask="",
            )

    decline = _hit(clean, DECLINE_MARKERS)
    if decline:
        return SocialRead(state=DECLINE, evidence=decline, next_action="re_dispatch")

    # "bas paanch minute" is compression whether she is being asked about tomorrow
    # or about this morning; the arrival check is what adds the buffer and the ask
    compressed = _hit(clean, TIME_COMPRESSION_MARKERS)
    if compressed:
        arrival = context == "arrival"
        return SocialRead(
            state=TIME_COMPRESSION,
            evidence=compressed,
            next_action="buffer_and_ask_landmark" if arrival else "ask_clock_time",
            buffer_minutes=buffer_eta(30) if arrival else 0,
            ask=LANDMARK_QUESTION if arrival else "",
        )

    hedge = _hit(clean, HEDGE_MARKERS)
    if hedge:
        return SocialRead(state=SOFT_HEDGE, evidence=hedge, next_action="keep_chasing")

    # the only bookable state is a clock time that survived her round: a warm
    # "haan aa jaungi" with no time on it commits her to nothing
    clock = _clock(clean)
    if clock:
        return SocialRead(state=FIRM, evidence=clock, next_action="book")
    firm = _hit(clean, FIRM_MARKERS)
    if firm:
        return SocialRead(state=FIRM, evidence=firm, next_action="require_clock_time")

    return SocialRead(state=UNKNOWN, next_action="ask_clock_time")


def buffer_eta(minutes: int = 30) -> int:
    """The honest reading of 'bas paanch minute': 25 to 40, never five."""
    return max(25, min(40, minutes))

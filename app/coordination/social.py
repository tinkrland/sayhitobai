"""The social-state layer: what a sentence actually commits her to.

A model trained on western corporate politeness hears "haan, dekhti hoon" and
answers "confirmed", because in that world words are taken at face value. In an
indian household's morning the words are a social act, not a contract: a haan is
politeness, "kal kisi ko bhej denge" is a centre that has not rung anyone, and
silence is not a timeout error, it is the answer.

So the speech act is mapped to a hard state *before* any model is asked anything,
and the state decides what happens next. The model reads; this file rules.

  commitment     hard_commit (a clock time), soft_hedge, deferred_answer,
                 conditional_escape
  centres        proxy_unverified, callback_stall, roster_uncertainty
  time           time_compression, real_landmark
  substitution   unverified_badli, allowed_chutti, gaon_leave
  scope          scope_pushback
  absence        declined, silent_drop, unknown

The same five states wear different clothes in Hindi, Punjabi, Bengali, Malayalam
and Marathi: "vekhdi aan ji, dassangi" is the same hedge as "dekhchi didi, bole
debo" and "nokkatte chechi, parayam". The markers are grouped by state, in the
scripts people actually type.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import re
from dataclasses import dataclass

# ---------------------------------------------------------------- the states
FIRM = "hard_commit"
SOFT_HEDGE = "soft_hedge"
DEFERRED = "deferred_answer"
CONDITIONAL = "conditional_escape"
PROXY = "proxy_unverified"
CALLBACK_STALL = "callback_stall"
ROSTER_UNCERTAIN = "roster_uncertainty"
TIME_COMPRESSION = "time_compression"
LANDMARK = "real_landmark"
BADLI = "unverified_badli"
CHUTTI = "allowed_chutti"
GAON = "gaon_leave"
EMERGENCY = "emergency_leave"
SCOPE = "scope_pushback"
DECLINE = "declined"
SILENCE = "silent_drop"
UNKNOWN = "unknown"

STATES = (
    FIRM, SOFT_HEDGE, DEFERRED, CONDITIONAL, PROXY, CALLBACK_STALL, ROSTER_UNCERTAIN,
    TIME_COMPRESSION, LANDMARK, BADLI, CHUTTI, GAON, SCOPE, DECLINE, SILENCE, UNKNOWN,
)

# What a booking may be made on. Everything else keeps the ladder warm.
BOOKABLE = {FIRM}

KEEP_CHASING = {
    SOFT_HEDGE, DEFERRED, CONDITIONAL, PROXY, CALLBACK_STALL, ROSTER_UNCERTAIN,
    TIME_COMPRESSION, SCOPE, EMERGENCY, UNKNOWN,
}

# The names the model used, kept as aliases so the dataset and older tests read
# the same way.
ALIASES = {
    "firm": FIRM, "hard_commit": FIRM, "confirmed": FIRM,
    "hedge": SOFT_HEDGE, "polite_hedge": SOFT_HEDGE, "soft_hedge": SOFT_HEDGE,
    "deferred": DEFERRED, "deferred_answer": DEFERRED,
    "conditional": CONDITIONAL, "conditional_escape": CONDITIONAL,
    "proxy": PROXY, "proxy_unverified": PROXY, "proxy_promise": PROXY,
    "callback_stall": CALLBACK_STALL,
    "roster_uncertainty": ROSTER_UNCERTAIN, "roster_uncertain": ROSTER_UNCERTAIN,
    "time_compression": TIME_COMPRESSION, "compression": TIME_COMPRESSION,
    "landmark": LANDMARK, "real_landmark": LANDMARK, "arriving_now": LANDMARK,
    "badli": BADLI, "unverified_badli": BADLI,
    "chutti": CHUTTI, "allowed_chutti": CHUTTI, "single_day_leave": CHUTTI,
    "gaon": GAON, "gaon_leave": GAON, "protected_gaon_leave": GAON,
    "emergency": EMERGENCY, "emergency_leave": EMERGENCY,
    "scope": SCOPE, "scope_pushback": SCOPE,
    "decline": DECLINE, "declined": DECLINE,
    "silence": SILENCE, "silent_drop": SILENCE,
    "unknown": UNKNOWN,
}

# ---------------------------------------------------------------- the surfaces
DECLINE_MARKERS = (
    "nahi aa", "nahi aaungi", "nahi aaunga", "nahi aa paungi", "nahi ho payega",
    "aaj band", "band hai", "cant do", "can't do", "cannot do", "not possible",
    "spare us", "refused to help", "can't come", "cannot come", "not coming",
    "won't come", "no one available", "kisi ko nahi bhej", "koi nahi hai",
    "aaj nahi aa sakti",
    "नहीं आ", "नहीं भेज", "बंद है", "வர முடியாது", "আসতে পারব না",
    "যেতে পারব না", "येणार नाही", "വരാൻ പറ്റില്ല", "വരില്ല",
)

# A single day off, told to you as a fact rather than asked for.
CHUTTI_MARKERS = (
    "aaj chutti", "aaj chhutti", "chutti chahiye", "chhutti chahiye",
    "tabiyat theek nahi", "tabiyat kharab", "bimar hoon", "beemar hoon",
    "shorir kharap", "sorir kharap", "आज छुट्टी", "तबीयत ठीक नहीं", "तबीयत खराब", "बीमार हूँ",
    "আজ ছুটি", "শরীর খারাপ", "আজ যেতে পারব না",
    "आज सुट्टी", "प्रकृति ठीक नाही",
    "ഇന്ന് അവധി", "സുഖമില്ല",
)

# The village trip: a multi-day absence where she expects her place held.
GAON_DURATION = (
    "das din", "10 din", "paanch din", "ek hafte", "agle hafte", "do hafte",
    "mahina", "shoptaher", "pathu divasam", "दस दिन", "अगले हफ्ते", "दहा दिवस",
    "দশ দিন", "এক সপ্তাহ", "പത്ത് ദിവസം",
)
GAON_MARKERS = (
    "gaon ja", "gaon jana", "gaav ja", "desh ja", "desher bari", "ghar ja rahi",
    "naattilekku", "naattil pok", "village ja", "native ja",
    "गाँव जा", "गांव जा", "दस दिन", "अगले हफ्ते", "घर जा रही",
    "দেশের বাড়ি", "গ্রামে যাচ্ছি", "দশ দিন",
    "गावाला जा", "गावी जा", "दहा दिवस",
    "നാട്ടിലേക്ക്", "നാട്ടിൽ പോക", "പത്ത് ദിവസം",
)

# An emergency visit is the opposite of a gaon trip. "Gaon" is the village she goes
# home to on a normal, seasonal trip: dates, no reason needed, slot held. A visit
# forced by a death, an illness or a wedding is an emergency, and the whole point of
# it is the reason, which is recorded as a claim and never verified or argued.
REASON_MARKERS = (
    "someone is sick", "somebody died", "some function", "function hai",
    "shaadi hai", "shaadi ho", "death ho", "kisi ka death", "mil is ill",
    "hospital", "bimar hai", "tabiyat kharab hai", "mrityu", "biye",
    "kisi ki tabiyat", "accident ho", "papa ki tabiyat", "maa ki tabiyat",
    "किसी की तबीयत", "किसी की मौत", "शादी है", "अस्पताल",
    "কারও অসুস্থ", "মৃত্যু", "বিয়ে",
    "ആരോ അസുഖ", "മരണം", "കല്യാണം",
    "कोणीतरी आजारी", "मृत्यू", "लग्न",
)

# Somebody else is being sent, and she is not on the phone to vouch for her.
BADLI_MARKERS = (
    "meri behen", "meri bahan", "behen ko bhej", "bahan ko bhej", "badli",
    "mere badle", "rekha ko bhej", "usko bhej rahi", "kisi aur ko bhej rahi",
    "dusri ko bhej", "someone else is coming", "my sister will come",
    "bodole", "bodol", "मेरी बहन", "बहन को भेज", "बदली", "मेरे बदले", "दूसरी को भेज",
    "আমার বোন", "বদলে", "আরেকজন",
    "माझी बहीण", "दुसरीला पाठव",
    "എന്റെ ചേച്ചി", "പകരം", "മറ്റൊരാളെ",
)

HEDGE_MARKERS = (
    "dekhti hoon", "dekhti hu", "dekh ke batati", "dekh leti", "dekhte hain",
    "karta hoon", "karti hoon", "kar deti hoon", "try karti", "try karta",
    "koshish", "batati hoon", "bata dungi", "baad mein bata",
    "ho sakta hai", "shayad", "pata nahi", "malum nahi", "confirm nahi",
    "pakka nahi", "soch ke", "dekhna padega", "random reasons", "excuses", "maybe", "i'll try",
    "let me check", "will let you know", "not sure",
    "देखती हूँ", "देखती हूं", "देख लेती", "करती हूँ", "कोशिश", "शायद",
    "पता नहीं", "पक्का नहीं", "பார்க்கிறேன்", "சொல்கிறேன்",
    "দেখি", "দেখছি", "জানিয়ে দেব", "বলে দেব",
    "बघते", "बघते आहे", "सांगते", "baghte", "baghto", "sangte", "sangu", "sangto",
    "നോക്കട്ടെ", "നോക്കാം", "പറയാം",
    "vekhdi aan", "vekhdi haan", "dassangi", "dasangi",
)

# "I will tell you in the morning" is a promise to decide later, not to call.
DEFERRED_MARKERS = (
    "subah batati", "subah bataungi", "kal batati", "raat ko phone karti",
    "shaam ko batati", "savere dassdi", "savere dasangi",
    "shokale janabo", "shokale bole debo", "sakali sangte", "udya sangte",
    "ravile parayam", "naale parayam", "pinne parayam",
    "सुबह बताती", "सुबह बता दूँगी", "कल बताती", "शाम को बताती",
    "সকালে জানাব", "সকালে বলে দেব", "सकाळी सांगते", "उद्या सांगते",
    "രാവിലെ പറയാം", "നാളെ പറയാം",
)

# The condition that lets her off the hook without saying no.
CONDITIONAL_MARKERS = (
    "agar barish", "barish ruki", "agar free", "free hui toh", "agar time mila",
    "dusre ghar se", "doosre ghar se", "agar tabiyat", "agar ho paya",
    "barish thamle", "brishti thamle", "onyo bari", "je meenh",
    "paus thamblya", "dusrya gharatun", "mazha ninnal", "mattoru veettil",
    "if it stops raining", "if i finish", "if i get free",
    "अगर बारिश", "बारिश रुकी", "दूसरे घर से", "अगर फ्री",
    "বৃষ্টি থামলে", "অন্য বাড়ি", "पाऊस थांबल्या", "दुसऱ्या घरातून",
    "മഴ മാറിയാൽ", "മറ്റൊരു വീട്ടിൽ നിന്ന്",
)

PROXY_MARKERS = (
    "kisi ko bhej denge", "kisi ko bhejenge", "kisi ko bhej dena", "koi bhej denge",
    "aapko koi bhej", "hum bhej denge", "bhej denge", "bhejenge",
    "arrange kar denge", "dekh ke batayenge", "check karke batayenge",
    "abhi nahi hai", "abhi koi nahi", "kal kisi ko", "centre se baat",
    "we will send someone", "we'll send", "will arrange",
    "kise nu bhej devange", "pathiye debo", "ekjon ke pathiye", "ayakkam",
    "konala tari pathavto", "pathavto",
    "किसी को भेज देंगे", "भेज देंगे", "इंतज़ाम कर देंगे", "देख के बताएंगे",
    "পাঠিয়ে দেব", "পাঠাব", "पाठवतो", "कोणाला तरी पाठव",
    "അയക്കാം", "ഒരാളെ അയക്കാം",
)

# "call back in fifteen minutes" is a timer, not an answer.
CALLBACK_STALL_MARKERS = (
    "15 minute mein", "15 min mein", "pandrah minute", "line pe raho",
    "abhi dekh ke batata", "abhi check karke", "thodi der mein batata",
    "call back", "call me back", "abhi busy",
    "15 minute ch", "15 minitat", "15 minute pore", "10 minute pore",
    "15 मिनट में", "अभी देख के बताता", "लाइन पे रहो",
    "১৫ মিনিট", "এখন দেখে জানাচ্ছি", "१५ मिनिटात", "आत्ता बघून सांगतो",
    "15 മിനിറ്റ്", "നോക്കി പറയാം",
)

# The roster is not made yet: the centre decides at 6:30-7:30 who is free.
ROSTER_MARKERS = (
    "bahut kam", "kam ho gayi", "kam hai staff", "staff kam", "shortage", "no staff",
    "subah pata chalega", "subah 7 baje pata", "roster dekhe", "roster dekh ke",
    "kaun free hai pata nahi", "saat baje pata", "morning pata chalega",
    "shokale roster", "shokale dekhe bolbo", "sakali mahiti hoil",
    "सुबह पता चलेगा", "सुबह सात बजे पता", "रोस्टर देख",
    "সকালে রোস্টার", "সকালে দেখে বলব", "सकाळी कळेल",
    "രാവിലെ അറിയാം", "രാവിലെ നോക്കാം",
)

TIME_COMPRESSION_MARKERS = (
    "bas paanch minute", "bas 5 minute", "paanch minute",
    "panch minute", "nikal rahi hoon", "nikal gayi hoon", "nikal chuki",
    "raste mein hoon", "aa rahi hoon", "pahunch rahi hoon", "bas pahunchi",
    "thodi der mein", "on the way", "almost there", "just 5 minutes",
    "nikli hoyi", "nikal chuki aan", "ei toh beriye", "beriye gechi",
    "nighalech", "ippo irangiyitte", "irangiyitte",
    "पाँच मिनट", "पांच मिनट", "निकल रही हूँ", "रास्ते में", "आ रही हूँ",
    "বেরিয়ে গেছি", "নিকলেছি", "মিনিট", "রিক্সা", "রিকশা", "निघाले", "निघाले आहे", "வந்துட்டேன்",
    "ഇറങ്ങിയിട്ടുണ്ട്", "വഴിയിൽ", "അഞ്ച് മിനിറ്റ്",
)

# Physically at the gate is the only arrival signal that stops the chasing.
LANDMARK_MARKERS = (
    "gate pe hoon", "gate pe hu", "gate par hoon", "lift mein hoon", "lift me hu",
    "gate te khadi", "gate-er shamne", "gate-il ethi", "gate-var aale",
    "main road crossing", "building ke bahar", "niche khadi hoon", "at the gate",
    "गेट पे हूँ", "गेट पर हूँ", "लिफ्ट में हूँ", "गेटवर", "गेटजवळ",
    "গেটে আছি", "লিফটে", "ഗേറ്റിൽ", "ലിഫ്റ്റിൽ",
)

# Boundaries arrive as questions, not refusals.
SCOPE_MARKERS = (
    "dusre ghar pahunchna", "doosre ghar pahunchna", "11 baje nikalna",
    "gyarah baje nikalna", "jaldi nikalna hai",
    "bazar se kuch laana", "market se kuch laana", "sirf khana banana",
    "khana wahin milega", "khaana wahin milega", "dopahar ko aaram",
    "dopahar mein aaram", "aaram milega", "lunch milega", "chai milegi",
    "extra kaam", "bartan bhi dhone", "shopping nahi", "shudhu ranna", "shudhu khana",
    "दूसरे घर पहुँचना", "11 बजे निकलना", "बाज़ार से कुछ लाना", "सिर्फ खाना बनाना",
    "खाना वहीं मिलेगा", "दोपहर को आराम", "आराम मिलेगा", "एक्स्ट्रा काम",
    "অন্য বাড়ি পৌঁছাতে", "বাজার থেকে কিছু", "শুধু রান্না", "দুপুরে একটু বিশ্রাম",
    "दुसऱ्या घरात पोहोचायचं", "फक्त स्वयंपाक", "दुपारी थोडी विश्रांती",
    "മറ്റൊരു വീട്ടിൽ എത്തണം", "വെറും പാചകം", "ഉച്ചയ്ക്ക് വിശ്രമം",
)

FIRM_MARKERS = (
    "aa jaungi", "aa jaunga", "aa jayengi", "aa jayenge", "aaungi", "aaunga",
    "pahunch jaungi", "pahunch jaunga", "aa javangi", "aa javange",
    "ashbo", "chole ashbo", "varam", "urappayittum varam", "nakki yete",
    "आ जाऊँगी", "आ जाऊंगी", "आएँगी", "पहुँच जाऊँगी",
)

LANDMARK_QUESTION = (
    "abhi aap kahan tak pahunchi hain? koi pehchaan bata dijiye, "
    "gate ke paas hain ya abhi dusre ghar pe?"
)
ANCHOR_PROBE = "toh {clock} baje pakka samjhein na? main usi hisaab se bata deta hoon"
BADLI_PROBE = "theek hai, unka naam aur number de dijiye, main unse baat kar leta hoon"

CLOCK_PATTERNS = (
    r"\b\d{1,2}(?::\d{2})?\s*(?:baje|bje|vaje|vajta|am|pm)\b",
    r"(?:ek|do|teen|char|chaar|paanch|panch|chhe|che|saat|aath|nau|das|gyarah|barah)\s*(?:baje|bje|vaje)",
    r"[०-९]{1,2}\s*(?:बजे|वाजता)",
    r"\b\d{1,2}(?::\d{2})?\s*(?:manikku|manik)\b",
    r"(?:ഒന്ന്|രണ്ട്|മൂന്ന്|നാല്|അഞ്ച്|ആറ്|ഏഴ്|എട്ട്|ഒമ്പത്|പത്ത്)\s*മണി",
    r"\d{1,2}\s*(?:টায়|টার)",
    r"(?:এক|দুই|তিন|চার|পাঁচ|ছয়|সাত|আট|নয়|দশ)টা",
    r"(?:एक|दो|तीन|चार|पांच|पाँच|छह|सात|आठ|नौ|दस|ग्यारह|बारह)\s*(?:बजे|वाजता)",
    r"(?:ஒன்று|இரண்டு|மூன்று|நான்கு|ஐந்து|ஆறு|ஏழு|எட்டு|ஒன்பது|பத்து)\s*மணி",
    r"साढ़े\s*(?:सात|आठ|नौ|छह|पाँच)",
)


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


def _hit(text: str, markers: tuple[str, ...]) -> str:
    for marker in markers:
        if marker and marker in text:
            return marker
    return ""


def _clock(text: str) -> str:
    for pattern in CLOCK_PATTERNS:
        found = re.search(pattern, text)
        if found:
            return found.group(0).strip()
    return ""


def buffer_eta(minutes: int = 30) -> int:
    """A "five minute" claim becomes a real number, never the claimed one.

    The band is 25 to 45 minutes because that is what "bas paanch minute" turns
    out to be when she is finishing the flat two lanes away.
    """
    return max(25, min(45, int(minutes or 30)))


def classify(text: str, *, from_centre: bool = False, context: str = "booking") -> SocialRead:
    """Read one utterance. Deterministic, so it can decide a booking.

    Order matters, and it is the order of the culture: an arrival landmark beats
    an ETA, a village trip beats a single day off, a badli beats the promise that
    sent her, and a condition beats a hedge because it names its own excuse.
    """
    clean = re.sub(r"\s+", " ", (text or "").strip().lower())

    if not clean:
        return SocialRead(state=SILENCE, next_action="re_dispatch")

    landmark = _hit(clean, LANDMARK_MARKERS)
    if landmark and context == "arrival":
        return SocialRead(state=LANDMARK, evidence=landmark, next_action="arriving_now")

    if from_centre:
        proxy = _hit(clean, PROXY_MARKERS)
        if proxy:
            return SocialRead(state=PROXY, evidence=proxy,
                              next_action="extract_direct_number", ask=BADLI_PROBE)
        stall = _hit(clean, CALLBACK_STALL_MARKERS)
        if stall:
            return SocialRead(state=CALLBACK_STALL, evidence=stall, next_action="chase_in_15")
        roster = _hit(clean, ROSTER_MARKERS)
        if roster:
            return SocialRead(state=ROSTER_UNCERTAIN, evidence=roster,
                              next_action="dispatch_at_0645")

    badli = _hit(clean, BADLI_MARKERS)
    if badli:
        return SocialRead(state=BADLI, evidence=badli,
                          next_action="capture_substitute_phone", ask=BADLI_PROBE)

    decline = _hit(clean, DECLINE_MARKERS)
    if decline:
        return SocialRead(state=DECLINE, evidence=decline, next_action="re_dispatch")

    reason = _hit(clean, REASON_MARKERS)
    if reason:
        # A reason-bearing absence is an emergency, not a holiday at home. Record
        # the reason, then ask kab tak: the reason is a claim, the dates are the fact.
        return SocialRead(state=EMERGENCY, evidence=reason, next_action="record_reason_and_dates")

    gaon = _hit(clean, GAON_MARKERS)
    if gaon and _hit(clean, GAON_DURATION):
        return SocialRead(state=GAON, evidence=gaon, next_action="protect_slot")

    chutti = _hit(clean, CHUTTI_MARKERS)
    if chutti:
        return SocialRead(state=CHUTTI, evidence=chutti, next_action="cross_slot_dependency")

    conditional = _hit(clean, CONDITIONAL_MARKERS)
    if conditional:
        return SocialRead(state=CONDITIONAL, evidence=conditional, next_action="prewarm_backup")

    deferred = _hit(clean, DEFERRED_MARKERS)
    if deferred:
        return SocialRead(state=DEFERRED, evidence=deferred, next_action="ring_them_at_0630")

    compressed = _hit(clean, TIME_COMPRESSION_MARKERS) or (
        "5 minute" if re.search(r"\b5\s*(?:min\b|minute)", clean) else ""
    )
    if compressed:
        return SocialRead(
            state=TIME_COMPRESSION, evidence=compressed,
            next_action="buffer_and_ask_landmark",
            buffer_minutes=buffer_eta(30), ask=LANDMARK_QUESTION,
        )

    scope = _hit(clean, SCOPE_MARKERS)
    if scope:
        return SocialRead(state=SCOPE, evidence=scope, next_action="write_scope_boundary")

    hedge = _hit(clean, HEDGE_MARKERS)
    if hedge:
        return SocialRead(state=SOFT_HEDGE, evidence=hedge,
                          next_action="probe_once_for_anchor", ask=ANCHOR_PROBE)

    clock = _clock(clean)
    if clock:
        firm = _hit(clean, FIRM_MARKERS)
        return SocialRead(state=FIRM, evidence=f"{clock}{' + ' + firm if firm else ''}",
                          next_action="provisional_lease")

    return SocialRead(state=UNKNOWN, next_action="probe_once_for_anchor", ask=ANCHOR_PROBE)

# ---------------------------------------------------------------- the five families
# climate/02-linguistic-grounding.md groups the intents into five families. The
# code carries the same grouping, so a dataset row, a state and a family are the
# same vocabulary rather than three near-misses.
COMMITMENT_SPECTRUM = "commitment_spectrum"
CENTRE_DEFLECTION = "centre_deflection"
ARRIVAL_DRIFT = "time_compression"
SUBSTITUTION_LEAVE = "substitution_leave"
SCOPE_BOUNDARY = "scope_pushback"

FAMILIES = {
    COMMITMENT_SPECTRUM: (FIRM, SOFT_HEDGE, DEFERRED, CONDITIONAL, DECLINE, SILENCE, UNKNOWN),
    CENTRE_DEFLECTION: (PROXY, CALLBACK_STALL, ROSTER_UNCERTAIN),
    ARRIVAL_DRIFT: (TIME_COMPRESSION, LANDMARK),
    SUBSTITUTION_LEAVE: (BADLI, CHUTTI, GAON, EMERGENCY),
    SCOPE_BOUNDARY: (SCOPE,),
}

# the taxonomy's own name for each state, so a label from an invented dataset maps
INTENT_CLASS = {
    FIRM: "hard_commit", SOFT_HEDGE: "polite_hedge", DEFERRED: "deferred_answer",
    CONDITIONAL: "conditional_escape", PROXY: "proxy_promise",
    CALLBACK_STALL: "callback_stall", ROSTER_UNCERTAIN: "roster_uncertainty",
    TIME_COMPRESSION: "time_compression", LANDMARK: "real_landmark",
    BADLI: "unverified_badli", CHUTTI: "allowed_chutti", GAON: "gaon_leave",
    EMERGENCY: "emergency_leave",
    SCOPE: "scope_pushback", DECLINE: "declined", SILENCE: "silence", UNKNOWN: "unknown",
}


def family_of(state: str) -> str:
    """Which of the five families a state belongs to."""
    for family, states in FAMILIES.items():
        if state in states:
            return family
    return ""


# ------------------------------------------------------------ when to chase again
STALL_MINUTES = 15          # "15 minute mein check karke batata hoon"
ROSTER_CLOCK = "06:45"      # "subah saat baje pata chalega kaun free hai"


def chase_delay(state: str, now: datetime, zone: str = "Asia/Kolkata") -> datetime | None:
    """When to ring again after a non-answer, or None if this is not a chase.

    A centre that says "call back in 15 minutes" has not failed; it has given a
    time. A centre that says "subah saat baje pata chalega" has not failed either;
    it has told us when the roster is decided, which is 06:45, when the workers are
    working out their round and morning dispatch is still live. Neither may be
    written down as a no, and neither may be waited on passively.
    """
    if state == CALLBACK_STALL:
        return now + timedelta(minutes=STALL_MINUTES)
    if state == ROSTER_UNCERTAIN:
        local = now.astimezone(ZoneInfo(zone))
        hour, minute = (int(part) for part in ROSTER_CLOCK.split(":"))
        target = local.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if target <= local:
            target += timedelta(days=1)
        return target.astimezone(UTC)
    return None

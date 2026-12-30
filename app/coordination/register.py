"""How the agent sounds local, and what it must never sound like.

Workers hang up on a telemarketer in the first four seconds. The tell is not
accent, it is register: textbook vocabulary ("kripya", "dhanyavaad", "aapka
swagat hai"), the word "sir/madam", a full sentence where a half one belongs, and
a greeting that introduces a company instead of a person.

So the register is data, per language, and the opening line is built from it
rather than composed by a model. The parent is referred to the way the household
refers to her, never as "the beneficiary" or "the client".
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Register:
    prefix: str
    worker_female: str
    worker_male: str
    parent_ref: str
    hello: str
    opener: str          # {hello} {name} {address}, ...
    banned: tuple[str, ...]


# The banned list is the call-centre smell test. If a line contains one of these,
# it was written by a company, not by a neighbour.
BANNED = (
    "kripya", "dhanyavaad", "aapka swagat", "suchit kiya", "sir/madam", "madam ji",
    "kindly", "we are calling regarding", "your query", "your request has been",
    "ticket", "reference number", "as per our records",
    "कृपया", "धन्यवाद", "सूचित किया जाता है", "महोदय",
    "দয়া করে", "ধন্যবাদান্তে", "অনুরোধক্রমে",
    "कृपया", "आपल्या विनंतीनुसार",
    "ദയവായി", "ബഹുമാനപ്പെട്ട",
)

REGISTERS = {
    "hi": Register(
        prefix="hi", worker_female="didi", worker_male="bhaiya",
        parent_ref="aunty ji", hello="नमस्ते",
        opener="{hello} {name} {address}, bas ek second — aaj {clock} baje {parent} ke ghar, kitne baje pahunch paayengi?",
        banned=BANNED,
    ),
    "pa": Register(
        prefix="pa", worker_female="bhenji", worker_male="veere",
        parent_ref="aunty ji", hello="ਸਤਿ ਸ੍ਰੀ ਅਕਾਲ",
        opener="{hello} {name} {address}, bas chhoti ji gal — aaj {clock} vaje {parent} de ghar, kinne vaje pahunchoge?",
        banned=BANNED,
    ),
    "bn": Register(
        prefix="bn", worker_female="didi", worker_male="dada",
        parent_ref="mashimoni", hello="নমস্কার",
        opener="{hello} {name} {address}, ektu janar chhilo — aaj shokale {clock}-tay {parent}-er bari, koyta nagad pouchoben?",
        banned=BANNED,
    ),
    "ml": Register(
        prefix="ml", worker_female="chechi", worker_male="chetta",
        parent_ref="ammavan", hello="നമസ്കാരം",
        opener="{hello} {name} {address}, oru cheriya karyam — aaj {clock} manikku {parent}-nte veettil, ethra manikku ethum?",
        banned=BANNED,
    ),
    "mr": Register(
        prefix="mr", worker_female="tai", worker_male="dada",
        parent_ref="kaku", hello="नमस्कार",
        opener="{hello} {name} {address}, ek chhota vicharaycha hota — aaj {clock} vajta {parent} yanche ghari, kiti vajta pohchal?",
        banned=BANNED,
    ),
}

DEFAULT = REGISTERS["hi"]


def register_for(locale: str) -> Register:
    """The register for a locale, falling back to Hindi rather than to English."""
    prefix = (locale or "").split("-")[0].lower()
    return REGISTERS.get(prefix, DEFAULT)


def address(reg: Register, *, female: bool = True) -> str:
    return reg.worker_female if female else reg.worker_male


def opening_for(locale: str, name: str = "", *, clock: str = "", female: bool = True) -> str:
    """The first line of a worker call, built from the register, not composed."""
    reg = register_for(locale)
    return reg.opener.format(
        hello=reg.hello,
        name=(name or "").strip(),
        address=address(reg, female=female),
        clock=clock or "aaj",
        parent=reg.parent_ref,
    ).replace("  ", " ").strip()


def sounds_like_a_call_centre(text: str) -> list[str]:
    """The banned words present in a line. Empty means it sounds like a person."""
    lowered = (text or "").lower()
    return [word for word in BANNED if word.lower() in lowered]


# --------------------------------------------------------------------- the favour
# A one-day spillover is not a transaction. When the bartan person is off and the
# cook is already inside the house, the vessels she cooks in get washed by her
# because she is a neighbour, not because a line item was added. So the ask is
# short, optional, and never mentions money: an offer to her, not a charge to the
# household. The post-meal eating plates are explicitly not hers.
FAVOUR = {
    "hi": ("{name}, ek chhoti si baat — aaj bartan wali nahi aa rahi. khana banate "
           "waqt jo bartan aap use kar rahi hain, wahi dho lena. khane ke baad wali "
           "plate main kar dunga, aapki fikar nahi."),
    "pa": ("{name}, ik chhoti gal — aj bartan wali nahi aa rahi. roti banate waqt jo "
           "bartan use karo, ohi dho lena. khane de baad wali plate main kar lunga."),
    "bn": ("{name}, ektu chhoto kotha — aj bartan-er didi aschhe na. ranna korar somoy "
           "je bartan use korben, shegulo dhuye nin. khaowar porer plate ami kore nibo."),
    "ml": ("{name}, oru cheriya karyam — innu pathram thodukkaar varunnilla. "
           "samaykkunna pathrangal kazhuki vekkiyal mathi; kazhikkazhinjulla plate njan nokkam."),
    "mr": ("{name}, ek chhoti gosht — aaj bartan wali yet nahi. jevha je bhande vaparta "
           "te dhuvun ghya. jevnanantar chi plate mi gheil."),
    "ta": ("{name}, oru chinna vishayam — innaikku paathirakaari varala. samaikkum "
           "paathirangalai kalavu vittal podhum. saappittu mudinja plate naan paarthukkolren."),
}

# Money is offline and hers. A line that mentions it has left the register.
MONEY = ("rupee", "rupaye", "paisa", "paise", "rate", "commission", "invoice",
         "payment", "payout", "bill", "fees", "fee ", "₹")

WH_WORDS = ("kya", "kab", "kitne", "kitna", "kaise", "kahan", "kaun", "kaunse",
            "koyta", "koy", "kinne", "kadon", "ethra", "evide", "entha", "eppo",
            "kon", "kiti", "kuthe", "kadhi", "kasa", "kenna", "evvalavu")


def favour_ask(locale: str, name: str = "") -> str:
    """The neighbourly version of the bartan spillover ask."""
    line = FAVOUR.get((locale or "hi")[:2], FAVOUR["hi"])
    return line.format(name=name or REGISTERS.get((locale or "hi")[:2], REGISTERS["hi"]).worker_female)


def asks_yes_no(text: str) -> bool:
    """True when a line invites a haan, which in this market costs nothing.

    A question with no wh-word is a yes/no question: "aa jaayengi?", "kar denge?",
    "theek hai?". Those get answered politely and mean nothing, so the agent never
    asks them.
    """
    if "?" not in text:
        return False
    lowered = text.lower()
    return not any(word in lowered for word in WH_WORDS)


def audit_line(text: str) -> list[str]:
    """Everything wrong with one outbound line, in one list.

    Register is a rule here, not a prompt instruction: a caller can refuse to send
    a line that smells like a call centre, a yes/no ask, or money.
    """
    problems = [f"call-centre word: {word}" for word in BANNED if word in text.lower()]
    problems += [f"money: {word}" for word in MONEY if word in text.lower()]
    if asks_yes_no(text):
        problems.append("yes/no question")
    return problems

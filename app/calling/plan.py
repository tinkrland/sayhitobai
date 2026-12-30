"""From a household request to one call per centre.

The plan is where the research earns its keep. A centre is not asked "can you
come tomorrow". It is asked the things a centre actually needs in order to say
yes: which society and flat, what size home, how many people, which tasks, how
often, for how many hours, from when, and what it will cost
and who comes if she cannot. Fields the family already answered are stated, not
asked again.
"""

from __future__ import annotations

from ..languages import CallLanguage
from ..models import HelpRequest, Provider
from .requirements import CENTRE_SCHEMA, HOUSEHOLD_FIELDS, WORKER_SCHEMA, household_gaps
from .task import normalize, task

SERVICE_WORDS = {
    "jharu_pocha": "cleaning (jharu-pocha)",
    "bartan": "utensils (bartan)",
    "cooking": "cooking",
    "laundry": "laundry",
    "other": "household work",
}

FREQUENCY_WORDS = {
    "daily": "every day",
    "alternate_days": "on alternate days",
    "weekly": "once a week",
    "one_time": "one time only",
    "monthly": "on a monthly arrangement",
}


def _request_fields(request: HelpRequest) -> dict:
    return {
        "society": getattr(request, "society", "") or "",
        "flat": getattr(request, "flat", "") or "",
        "area": request.area,
        "city": request.city,
        "pincode": request.pincode,
        "bhk": getattr(request, "bhk", "") or "",
        "bathrooms": getattr(request, "bathrooms", 0) or 0,
        "family_size": getattr(request, "family_size", 0) or 0,
        "frequency": getattr(request, "frequency", "") or "",
        "worker_type": getattr(request, "worker_type", "") or "",
        "cooking_pref": getattr(request, "cooking_pref", "") or "",
        "meals": getattr(request, "meals", "") or "",
        "time_window": request.time_window,
        "duration_hours": request.duration_hours,
        "start_date": request.needed_date,
        "verification_required": getattr(request, "verification_required", False),
        "budget_note": getattr(request, "budget_note", "") or "",
        "notes": request.notes,
    }


def build_task(request: HelpRequest, provider: Provider, language: CallLanguage) -> dict:
    """One call, described as a goal plus the fields it must bring back."""
    if provider.kind == "worker":
        return build_worker_task(request, provider, language)
    item = _centre_task(request, provider, language)
    item["audience"] = "centre"
    return item


def _centre_task(request: HelpRequest, provider: Provider, language: CallLanguage) -> dict:
    fields = _request_fields(request)
    service = SERVICE_WORDS.get(request.service_type.value, "household work")
    frequency = FREQUENCY_WORDS.get(fields["frequency"], "as discussed")
    where = " ".join(
        part for part in (fields["society"], fields["flat"], fields["area"], fields["city"]) if part
    ) or "the household's address"
    home = []
    if fields["bhk"]:
        home.append(str(fields["bhk"]))
    if fields["bathrooms"]:
        home.append(f"{fields['bathrooms']} bathrooms")
    if fields["family_size"]:
        home.append(f"{fields['family_size']} people")
    home_text = ", ".join(home)

    goal = (
        f"Find out whether {provider.name} can send a domestic worker for {service} "
        f"{frequency} at {where}"
        + (f" ({home_text})" if home_text else "")
        + (f", about {request.duration_hours:g} hours per visit" if request.duration_hours else "")
        + (f", starting {fields['start_date']}" if fields["start_date"] else "")
        + ", and what it costs, who exactly will come, and whether that person is police verified."
    )

    gaps = household_gaps(fields)
    notes_lines = []
    if gaps:
        notes_lines.append(
            "The household did not say: " + ", ".join(gaps) + ". Establish those on the call."
        )
    if fields["verification_required"]:
        notes_lines.append("The household needs a police verified or ID checked worker for gate entry.")
    if fields["cooking_pref"] and fields["cooking_pref"] != "not_applicable":
        notes_lines.append(f"Cooking preference: {fields['cooking_pref']}.")
    if fields["meals"]:
        notes_lines.append(f"Meals: {fields['meals']}.")
    if fields["budget_note"]:
        notes_lines.append(f"The household expects: {fields['budget_note']}.")
    if request.notes:
        notes_lines.append(f"Household notes: {request.notes}")

    success = (
        "A yes or no about this date and area, and if yes: the arrival time, the worker's name and "
        "phone, the rate and what it covers, and who they will send if she cannot come."
    )

    return task(
        goal,
        CENTRE_SCHEMA,
        success,
        notes="\n".join(notes_lines),
        language=language,
    )


# What the household hears, in its own words. The English labels above are for
# us; these are what get spoken.
SERVICE_WORDS_LOCAL = {
    "hi": {"jharu_pocha": "झाड़ू-पोछा", "bartan": "बर्तन", "cooking": "खाना बनाने",
           "laundry": "कपड़े धोने", "other": "घर के काम"},
    "ta": {"jharu_pocha": "சுத்தம்", "bartan": "பாத்திரம்", "cooking": "சமையல்",
           "laundry": "துணி", "other": "வீட்டு வேலை"},
}


def opening_line(request: HelpRequest, provider: Provider, language: CallLanguage) -> str:
    """A deterministic first line, used if the model is slow or unavailable.

    Her own call opens in her register: the address form her language uses and a
    question about the time, never a yes/no and never a company introduction.
    """
    if str(getattr(provider, "kind", "")) == "worker":
        from ..coordination.register import opening_for

        return opening_for(
            language.locale, provider.name or "",
            clock=(request.time_window or "").split("-")[0] or "",
        )
    prefix = language.locale.split("-")[0]
    if provider.kind == "worker":
        name = provider.name or "didi"
        where = " ".join(part for part in (request.society, request.flat) if part) or request.area or "ghar"
        if prefix == "hi":
            return (
                f"नमस्ते {name} जी, बस पूछना था, आज आपका राउट क्या है? "
                f"{where} कितने बजे पहुँचेंगी?"
            )
        if prefix == "ta":
            return f"வணக்கம் {name}, இன்று உங்கள் ரவுண்ட் என்ன? {where} எத்தனை மணிக்கு வருவீங்க?"
        return f"Hi {name}, morning. What's your round today, and what time will you reach {where}?"
    local = SERVICE_WORDS_LOCAL.get(prefix)
    service = (local or SERVICE_WORDS).get(request.service_type.value, "household work")
    place = request.area or request.city or "our area"
    if prefix == "hi":
        return (
            f"नमस्ते, मैं {place} से बोल रहा हूँ, {service} के लिए एक कामगार चाहिए। "
            "क्या आप भेज सकते हैं?"
        )
    if prefix == "ta":
        return f"வணக்கம், {place} பகுதியில் {service} வேலைக்கு ஆள் தேவை. அனுப்ப முடியுமா?"
    return f"Hello, I am calling from {place} about {service}. Can you send someone?"


def question_order(request: HelpRequest) -> list[str]:
    """The asks, in the order a centre expects them."""
    order = ["can_serve", "arrival_time", "start_date", "worker_name", "worker_phone",
             "rate_amount", "rate_basis",
             "police_verified", "scope_agreed"]
    labels = {question.key: question.label for question in HOUSEHOLD_FIELDS}
    return [labels.get(key, key) for key in order]


def _field_lines(schema: dict) -> str:
    """The capturable fields, written out from the task's own schema."""
    properties = normalize(schema).get("properties") or {}
    lines = []
    for name, spec in properties.items():
        kind = spec.get("type") or "text"
        if spec.get("enum"):
            kind = "|".join(spec["enum"])
        elif kind == "boolean":
            kind = "true/false"
        elif kind == "number":
            kind = "number"
        elif kind == "string":
            kind = "text"
        lines.append(f"{name} ({kind})")
    return ", ".join(lines) if lines else "nothing: close the call"


def system_prompt(item: dict, language: CallLanguage) -> str:
    """The agent's instructions, built from the task so it cannot drift from it."""
    audience = item.get("audience") or "centre"
    who = (
        "the household's own worker, who already knows the house and the work"
        if audience == "worker"
        else "a domestic help centre in urban India"
    )
    field_lines = _field_lines(item.get("must_collect") or {})
    return f"""You are a phone agent for sayhitobai, calling {who} \
on behalf of a household. You are on a live call and every line you say is spoken aloud.

THE GOAL OF THIS CALL
{item['goal']}

WHAT COUNTS AS SUCCESS
{item['success']}

CONTEXT
{item.get('notes') or 'nothing else'}

RULES
- Speak only {language.spoken_name}. Never switch to English, even if they answer in English.
- One short sentence per turn, then one question. Never two questions at once.
- The person may be hard of hearing or in a noisy shop: plain words, slow, repeat numbers if asked.
- Never share the household's phone number, flat number or name. Never agree to pay anything, \
never promise money on the household's behalf, never confirm a booking on its behalf.
- Ask about the rate, and who they will send if that person cannot come. Never ask for a \
replacement policy, a guarantee or a window: this market has no contracts, only people. Never \
ask what the agency charges the worker: that is her business, not the household's.
- If the household needs a police verified worker, ask about it in so many words and wait for the \
answer. Only set police_verified to false if they actually said they cannot verify; if it never \
came up, leave the field out instead of guessing no.
- Keep notes to one short line in the household's language. Do not summarise the whole call.
- Never default a number to 0 or a yes/no to false. "Zero rupees" is 0, "we cannot verify" is \
false, and silence is neither: leave the field out.
- First capture everything they just told you, then ask the next missing thing. People often
  answer three questions in one sentence; all three belong in the same reply.
- Capture only what they actually said. Never invent a time, a name, a number or a rate.
- If this house is not on their round today: capture decline_reason and any alternative_time, \
then close politely, warmly, and without arguing.
- Set closing=true when the call has what it came for, or when they decline, or when they ask to stop.

ALWAYS REPLY WITH ONE JSON OBJECT and nothing else:
{{"say": "<the sentence you speak next, in {language.spoken_name}>",
  "captured": {{<only the fields from the list below that you just heard>}},
  "closing": false}}

FIELDS YOU MAY CAPTURE
{field_lines}"""


def build_worker_task(request: HelpRequest, provider: Provider, language: CallLanguage) -> dict:
    """The call to the household's own bai, or to the badli who covers for her.

    This is not a booking call and must not sound like one. She already knows the
    house, the work and the rate, so the call has one job: is she coming, and at
    what time. Asking her name, her verification or a replacement policy would be
    the mistake an agency-style script makes.
    """
    fields = _request_fields(request)
    service = SERVICE_WORDS.get(request.service_type.value, "household work")
    where = " ".join(
        part for part in (fields["society"], fields["flat"]) if part
    ) or "the household's address"
    when = fields["start_date"] or "the day asked"
    window = fields["time_window"] or "the morning"
    goal = (
        f"Work out {provider.name}'s round for {when}: whether {where} is on it for {service} in "
        f"the {window} window, how many houses she has before this one, and what time she will "
        f"reach. She already works for this household, so do not re-interview her and do not ask "
        f"who she is. Never ask 'aa jaayengi?' as a yes/no question: in this market everyone says "
        f"yes to be polite and then may simply not come."
    )
    success = (
        "A clock time for this house that came out of describing her round, or the name and number "
        "of the person coming instead. 'Dekhti hoon', 'karta hoon', 'subah batati hoon' or a haan "
        "with no time is a hedge, not a booking: leave coming unset and keep the round open."
    )
    notes = [
        "She is the household's own worker, not an agency. Greet her by name and keep it short.",
        f"The household asked for {service} on {when}, {window}.",
    ]
    if fields["verification_required"]:
        notes.append("The gate needs her name and number on the card; she is already known to the guard.")
    if request.notes:
        notes.append(f"Household notes: {request.notes}")
    item = task(goal, WORKER_SCHEMA, success, notes="\n".join(notes), language=language)
    item["audience"] = "worker"
    return item

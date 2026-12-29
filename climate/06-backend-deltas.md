# 06 · backend deltas

what the corrected plot changes in this repo. the engine stays; what grows is the front of it (a spoken request) and the back of it (a card and a calendar).

## the flow, end to end

```
voice note (indic) -> need -> provider ladder -> calls -> confirmed -> card + calendar
```

1. **intake.** the household sends a voice note or a message in her language. sarvam turns it into a need: service, day, window, duration, rate, house rules. one clarifying question at most.
2. **provider ladder.** saved numbers first, then the centres, then nearby providers, ordered by trust and last-confirmed date.
3. **calls.** placed from the household's number, goal-oriented, one goal per provider: a name, a time and a rate.
4. **follow-up.** the ladder already in `app/coordination`: retry, cascade, drift, arrival check.
5. **confirmation.** one card to the household in her language, plus the same appointment in her calendar.

## what already exists and does not change

* `app/calling`: the goal, `must_collect` schema, success condition, the whole-call commitment read, centre requirements, the rail abstraction with no dialer;
* `app/coordination`: commitment filtering, verification of the actual person, pulse/retry/cascade, drift, arrival check, ranked fallback, the parent card;
* `app/docket`: rhythm, leave and coverage in trust order, the dependency matrix, the reciprocity ledger;
* `app/care`: v2 aya shifts with anchors and rest terms.

## what is new

| table | holds | solves |
| --- | --- | --- |
| `requests` | the raw voice note, the parsed need, the one clarifying question, who asked | p1 |
| `providers` | saved numbers, centres, nearby; kind, trust level, last confirmed, replacement window | p3, p4 |
| `attempts` | every call: who, when, what was said, what was promised | p3, p5 |
| `confirmations` | worker name, arrival, rate, work, gate details, card sent at | p5, p10 |
| `calendar_events` | provider event id, ics uid, household calendar | p15 |
| `disputes` | rate, scope, damage, who said what | p12 |
| `notify_policy` | who gets the card, who gets decisions, quiet hours, escalation rules | p16 |
| `numbers` | dedicated hosted number per consumer, forwarding reference, status, cdr feed | p9 |
| `household_setup` | configurer, trusted workers, centres, languages, parent contact | p1, p4 |

## changes to what exists

* **`app/calling`**: add a `request` intake step in front of the goal, so a need can be built from a voice note rather than from a structured booking.
* **`app/coordination/notify.py`**: the card gains a gate block (already there), a rate line, and an optional voice note in the household's language. nothing about amounts she did not agree to.
* **`app/coordination/shifts.py`**: after confirmation, write the appointment to the calendar; keep the pulse/retry/cascade untouched.
* **caller id and callbacks**: one **turnkey voip number per household, in the household's name** (heyphony), portable if they leave. outbound calls are placed from it, so the bai sees the same number every morning. inbound calls to it are forwarded to the end user, so a callback lands on her phone and her personal number never reaches us: we store the hosted number and the forwarding reference, not the raw number. the cdr tells us a callback happened even when we cannot hear it.
* **`app/languages.py`**: household language for the card, worker language for the call, already implemented with the borrowed-voice note.

## new routes

```
POST /v1/requests                 a voice note or text, in any indic language
GET  /v1/requests/{id}            the parsed need and what is still unknown
POST /v1/providers                add a saved number, a centre or a nearby provider
POST /v1/households/{id}/setup     configure once: trusted workers, centres, languages, contacts, notify policy
POST /v1/households/{id}/number    provision the dedicated hosted number and set call forwarding
POST /v1/shifts/{id}/calendar     write the appointment to the household calendar
GET  /v1/households/{id}/attempts the call ladder, honestly
```

## phases

1. **request intake.** voice note to need, one clarifying question, nothing else.
2. **provider graph.** saved numbers, centres, nearby, with trust levels.
3. **the ladder on real numbers.** calls from the household's number, retry and cascade already built.
4. **card plus calendar.** the appointment lands where she looks.
5. **disputes and rates.** agreed rate on the card, extras priced first.
6. **festival mode.** surge expectations and coverage in trust order.

## unchanged

verification of the actual person, the whole-call commitment read, the pulse and cascade, the dependency matrix, the reciprocity ledger, the care anchors, one clean card. the engine was never the problem; the front and back of it were missing.

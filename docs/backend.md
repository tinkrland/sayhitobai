# sayhitobai backend

> The user is the household in India. See [`climate/`](../climate/README.md) for
> the spoken request, the coordination loop, the supply it draws on, the Indian
> calendar, and the backend deltas that follow.

Domestic help coordination for desi households. A household says what it needs,
in its own language. The service calls the local centres around them, gets a firm
yes with a name and a time, and sends one WhatsApp message with who is coming,
when, for how long, what it costs and what it covers.

Built for the household that will not track a thread, open an app or follow up
every day. They say it once, and they get told when it is arranged.

## What is and is not ours

| piece | who | why |
| --- | --- | --- |
| household speech, understanding, translation | Sarvam AI | Indic languages end to end |
| goal, schema, the conversation, the answer | us | this is the product |
| the call itself (dial, audio) | a rail | not this service's job |
| telling the household | Photon (WhatsApp) | one message, repliable |

CALL-E's open source code was checked before any of this was written. What is
public is a skill, SDKs, docs, plugins and an in-process double
(`awesome-phone-call-agents/apps/python/firstbell/calle_double`), whose own
docstring says it "never dials anyone". There is no dialer in the open source.
So the shape is borrowed and the calling is ours: `app/calling/` is the part the
hosted services do for you.

The task contract in `app/calling/task.py` is adapted from
`callheavy/src/task.py` in tinkrland/heyphony, which had already worked out that a
call is a goal, a `must_collect` schema, a success condition and a language. The
envelope vocabulary (`result_status`, `call_outcome`) is CALL-E's, credited and
produced locally.

## The loop

```
voice note / text -> Sarvam STT -> Sarvam LLM -> request row (society, flat, BHK,
                                                  bathrooms, family, frequency...)
        |
        rank centres by area, service, history
        |
        for each: goal + schema -> rail -> envelope -> schema validated locally
        |
   bookable? -> booking -> cancel the others -> translate -> Photon -> WhatsApp
        |
   no answer / not bookable -> follow-up round, then widen the pool
```

States: `received -> structured -> searching -> confirmed | unfilled`, plus
`cancelled`. An attempt is `queued -> calling -> confirmed | declined | no_answer |
failed | cancelled`.

## What a centre actually needs

Researched from how agencies and placement centres in metros work:

* a centre routes by walking distance, so it wants the society or tower and the
  flat, not just the city;
* pricing moves with area, BHK, number of family members, hours and whether it is
  daily or monthly (Bangalore part time runs 2,500 to 5,000 a month for one slot,
  live in 15,000 to 25,000);
* a centre promises a replacement inside a window. What the agency charges the bai, and
  what her arrangement with it says, is her business: we are the consumer side and do not
  model commission or pay
  inside a window, so the window is the field worth asking;
* gated societies ask for ID and police verification before a gate pass, so
  "police verified" is a real question with a real answer;
* cooking is staffed and priced by veg or non veg and by meals;
* a trial visit and a notice period are normal, and asking up front is what stops
  the daily "is she coming today" call.

That is encoded in `app/calling/requirements.py`: 18 household fields, a 17 field
centre schema, and `BOOKABLE_REQUIRED`, the three things that make a yes real
(`can_serve`, `arrival_time`, `worker_name`). Fields the family did not answer are
not blockers at intake; they become questions on the call.

## Decisions worth knowing

**A yes is not a booking.** `CentreAnswer.bookable` needs a person and a time. A
centre that says yes without either is followed up, never booked.

**Only `can_serve` is required in the schema.** Requiring an arrival time would
make a valid decline fail validation. Completeness is enforced by the booking
gate, not by the schema.

**Unknown is not zero.** "No replacement window" is 0, "we cannot verify" is false, and
silence is neither. The extraction prompt says so explicitly, because a model will
otherwise happily report a free agency and an unverified worker.

**The answer is assembled from the transcript.** Turn by turn capture keeps the
call responsive, but a model that spends a turn asking a follow-up forgets what it
was just told. `finalize()` re-reads the whole transcript before the schema check.

**Dates are computed, not generated.** The model reports what it heard ("kal") and
the calendar arithmetic happens in code.

**A rail that is not configured refuses.** `NullRail` returns
`provider_unavailable`. A silent no is how a coordination service quietly stops
coordinating.

**The household hears something either way.** Confirmed gets the arrangement;
nothing found gets an honest message and a request for another day.

## Layout

```
app/
  calling/
    task.py          goal + schema + validator + envelope (adapted from callheavy)
    requirements.py  what centres need, and the booking gate
    plan.py          request -> task, spoken opening, agent prompt
    agent.py         the goal oriented call: slots, turns, finalize
    rail.py          SimulatedRail, HttpRail, NullRail
  services/
    sarvam.py        STT, extraction, translation, TTS
    photon.py        WhatsApp message + inbound replies + intent
  orchestration/engine.py   intake, dispatch, confirm, follow-ups
  main.py            FastAPI routes
integrations/photon/bridge.mjs   Photon send bridge (dry mode without credentials)
tests/test_calling.py    contract, plan, agent, photon
tests/test_flow.py       five end-to-end scenarios
scripts/smoke_calling.py live Sarvam check of intake + one agent turn
```

## Configuration

```bash
cp .env.example .env
export SARVAM_API_KEY=...            # already in the sandbox env
export SAYHITOBAI_RAIL_URL=...       # where calls are actually placed
export SAYHITOBAI_PHOTON_BRIDGE=http://127.0.0.1:8788
node integrations/photon/bridge.mjs  # dry mode until Photon credentials exist
uvicorn app.main:app --port 8000
```

With no rail URL the service runs `SimulatedRail`, so the whole flow works on a
fresh checkout. With no Photon credentials the bridge writes messages to
`photon-outbox.jsonl`, so the WhatsApp step is verifiable before an account exists.

## The morning: the failure cases

A booking is not a shift showing up at the door. `app/coordination/` owns the gap,
and every rule in it comes from a failure the product spec names.

| failure | what the code does | where |
| --- | --- | --- |
| the polite "haan" | `assess` reads the whole call, needs a clock time, and a hedge or a no after a yes wins. No time, no booking: the attempt stays `tentative` and the other centres are left warm | `commitment.py`, `engine.py` |
| the agency hand-off illusion | after a yes the specific worker is called and must know the address, the time and the scope before the shift is `confirmed` | `shifts.verify_worker` |
| silent ghosting | pulse at 06:30 on the worker's schedule, retry 06:45, cascade 07:00 | `shifts.pulse`, `tick` |
| the unannounced badli | a substitute's name and number are captured, that person is called, and both the parent and the child are told the person changed | `shifts._adopt_substitute` |
| "bas nikal rahi hoon" | a vague delay is refused and a clock time is asked for; a real one updates `eta_at` and the parent's card | `commitment.drift_eta`, `shifts.apply_delay` |
| the gate bottleneck | every parent card carries the worker's full name, number and the agency reference | `notify.parent_card` |
| the multi-house domino | a ranked bench per household: regular, then known substitutes, then up to three agencies. A 07:00 dropout cascades without a human | `shifts.bench`, `shifts.cascade` |
| the elderly parent gap | the parent gets one message, inside their wake window, only when someone is locked in. Failed calls and re-routing are silent to them. The child gets replacements and escalations | `notify.py`, `shifts._deliver` |
| a silent no-show | arrival check 15 minutes after start, plus a gentle check-in to the parent; a "nahi" from them cascades again | `shifts.arrival_check`, `/v1/webhooks/photon` |

Two rules make this safe to run on a timer:

**One clean message.** Before a new parent card is written, any parent message
still waiting to go out is cancelled (`repo.supersede_shift_messages`). If the
bench runs out, the held card is withdrawn rather than delivered, so nobody wakes
up to "kaam set hai" for a shift that no longer exists.

**A late tick catches up.** `_advance` runs every overdue step in order, so a
scheduler that wakes at 07:01 still does the 06:30 pulse, the 06:45 retry and the
07:00 cascade in one pass. Each step clears its own timestamp, which is what makes
repeated ticks idempotent.

## The docket: rhythm, dependencies, reciprocity

A household is not a series of appointments, it is a rhythm, and the rest of the
prose is about what happens when one instrument drops out.

**The docket** (`app/docket/planner.py`) is the rhythm written once: bartan every
morning, cooking twice a day, an aya on Mon/Wed/Fri, a heavy pocha on Wednesday,
no Sunday. `materialise` turns it into shifts two days ahead, idempotently, and
skips a start time that has already passed. Each morning is still re-verified,
because a habit is not a promise.

**Dependencies** (`coverage_rules`) are the thing western apps have no concept
of. When the bartan bai is away, the cook's scope changes in the way the house
already agreed: `scope_add: cooking vessels dhona`, `scope_remove: post-meal
plates`. The cook is called before the morning, told in one sentence, and her
card is re-issued with the new boundaries.

**Coverage** is asked in order of trust, not of price: someone already in the
building today, then another worker from the docket, then a known substitute, and
only then an agency. A stranger for one morning is normal; for a week it is a
loyalty problem, so `agency_fallback: ask` sends the decision to the adult child
and calls nobody outside the house until they answer.

**The ledger** (`coverages`) replaces the surcharge. A courtesy day is recorded as
`paid: false, amount: 0, owed_back_to: <the person who covered>`, and
`favours_owed_to` is what the next gap is filled from first. Money changes hands
with an agency, never with the neighbour.

**The card** carries the scope boundaries (`Andar:` / `Nahi:`) and travels with a
vCard of the worker, so the parent can read the name at the intercom or save the
number without typing it. The card is only sent when the message is actually
delivered, never while it is held for the wake window.

## bai and aya: two shapes of work, two sets of rules

bai chores bend, aya shifts do not. The difference is in the data, not in a
setting somewhere.

| | bai shift | aya shift |
| --- | --- | --- |
| length | 1 to 2.5 hours | 6 to 12 hours, end clock required |
| unit | an output: bartan, jharu, pocha, a meal | a window with routines inside it |
| timing | flexible, as long as dependencies line up | hard anchors: bed, tea, meds, mobility, meals |
| chase | 06:30 pulse, 06:45 retry, 07:00 cascade | 06:00 pulse, 06:25 retry, 06:45 cascade, so a replacement can still arrive |
| arrival | checked 15 minutes in | checked 10 minutes in, then every routine is checked |
| terms | scope includes and excludes | plus lunch at the house, the post-lunch rest, or continuous awake watch |

**bai dependency ordering** (`docket.after_service`): cooking is written after
bartan, and when bartan runs late the planner moves cooking instead of letting
two people collide in one kitchen. The move is recorded as an event with
`moved_from`, so nobody has to guess why the time changed.

**aya anchors** (`anchors`) are the medical routines, each with a clock. `tick`
checks them during the shift: the aya is asked whether the 10:00 medicine and
nebulizer happened, and a "no" reaches the adult child immediately, once per
routine. This is the part that a chore app cannot do at all.

**aya terms** cannot be assumed. `problems_for` refuses a care docket that has no
end clock, no anchors, a length outside 6 to 12 hours, an anchor outside the
shift, or no answer on lunch and rest. Where the household says nothing, the
region answers: Bengal, Odisha and Assam default to lunch at the house plus one
hour of post-lunch rest at 14:00, and the response says which default was applied.
Every card then writes the terms out in full, so a regular aya and a last-minute
replacement read exactly the same lines.

## Routes

`POST /v1/requests`, `POST /v1/requests/voice`, `GET /v1/requests/{id}`,
`GET /v1/requests/{id}/call-plan` (the goal and the fields, no call),
`POST /v1/requests/{id}/dispatch`, `POST /v1/requests/{id}/cancel`,
`POST /v1/requests/{id}/voice-note` (read it back aloud),
`POST /v1/webhooks/photon` (household replies: cancel, reschedule, ack),
`GET|POST /v1/providers`, `POST /v1/admin/followups/tick`, `GET /v1/outbox`,
`GET /v1/languages`, `GET /health`.

The household surface (the number it keeps, who is told what, the calendar, a
disagreement):

```
POST   /v1/households/{id}/number        turnkey number in the household's name
GET    /v1/households/{id}/number        the number and the last calls on it
POST   /v1/numbers/{id}/forward          where a callback lands
POST   /v1/numbers/{id}/transfer         the household leaves and keeps the number
POST   /v1/webhooks/heyphony/cdr         call detail records, including missed callbacks
GET    /v1/households/{id}/notify-policy who gets the card, who gets decisions
PATCH  /v1/households/{id}/notify-policy
POST   /v1/requests/{id}/calendar        the appointment, as an ics
GET    /v1/households/{id}/calendar.ics
POST   /v1/households/{id}/disputes      rate, scope, damage, no-show
GET    /v1/households/{id}/disputes
POST   /v1/disputes/{id}/resolve
```

Two rules these encode: the card goes to the person in the house and the person
who configured it hears only about decisions (no coverage, a changed rate, a
replacement to approve, a missed routine); and a missed forwarded callback is
recorded from the cdr rather than read as silence, because we never hear its
content.

Households and the morning:

`POST /v1/households` (household, parent and child contacts, saved workers and
substitutes in one call), `GET /v1/households/{id}`, `POST /v1/shifts` (creates the
shift and verifies the worker immediately), `GET /v1/shifts/{id}` (with events and
messages), `POST /v1/shifts/{id}/pulse`, `POST /v1/shifts/{id}/delay`,
`POST /v1/admin/tick` (the docket, any leave, then the morning, in one call).

The rhythm and the network:

`POST|GET /v1/households/{id}/dockets` (the recurring rhythm, with heavy days),
`POST|GET /v1/households/{id}/coverage-rules` (the dependency matrix),
`POST /v1/households/{id}/leaves` (records a leave and applies it immediately:
cover, shift the dependents, tell the right people), `GET /v1/households/{id}/week`
(the coming week with leave and gaps marked), `GET /v1/households/{id}/today`,
`GET /v1/households/{id}/ledger` (coverages and favours owed),
`GET /v1/households/{id}/care` (the aya shifts with their anchors and terms).

A care docket is refused with `422` and a list of `problems` until its clock,
anchors and rest terms are settled.

## Verified

* `tests/test_care.py`: six scenarios: an aya shift that cannot be created until
  its clock, anchors and rest terms are settled; regional rest defaults for
  Bengal, Odisha and Assam; care chased two hours ahead and checked ten minutes
  in; a missed 10:00 medicine reaching the child once; the card writing out the
  window, routines and rest; and cooking reordered around a late bartan

* `tests/test_docket.py`: six scenarios: a week materialised from the rhythm with
  Wednesday heavier and Sunday empty and a second run creating nothing; a bartan
  leave that shifts the cook's scope to cooking vessels only; courtesy coverage
  recorded as a debt with zero rupees; a five day village trip that asks the child
  before any agency is called, and books one when the child has allowed it; one
  held card with a contact attachment that arrives only when the window opens; and
  the week view showing leave and gaps

* `tests/test_coordination.py`: nine scenarios, all offline: the polite haan, vague
  delays, worker lock-in with the parent card held to the wake window, an agency
  promise that never reached the worker, 06:30 and 06:45 silence ending in a 07:00
  cascade, a bench that runs out and escalates to the child while the parent hears
  nothing, a substitute verified rather than trusted, a real eta replacing a vague
  one, and an arrival check that catches a silent no-show

* `tests/test_calling.py`: unsupported schemas refused, validator catches type,
  enum, required and invented fields, envelope states, the plan carries the
  researched fields, the booking gate, the agent loop, a transcript-only rail, and
  Photon intent parsing
* `tests/test_flow.py`: five scenarios, all offline: confirm (with a rate,
  replacement and verification in the message), everyone declines, no answer then
  follow-up, partial yes, and a Tamil household getting a Tamil confirmation
* live Sarvam: a casual Hindi message extracts society, flat, 2BHK, 2 bathrooms,
  4 people, daily, police verification required; the agent answers a real centre
  in Hindi, asks about verification, and the finished transcript assembles into a
  bookable result
* Photon bridge: dry mode sends and appends to the outbox file

## Not built yet

* the rail itself: heyphony's `callheavy` (baresip + our own client) is the branch
  this plugs into, and `HttpRail` is already the seam for it
* Photon credentials, so messages are dry run today
* a centre directory worth calling, and the price data to rank on
* an inbound path for a centre calling back

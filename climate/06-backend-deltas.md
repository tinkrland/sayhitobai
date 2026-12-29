# 06 · backend deltas

What the fourteen problems turn into, in this repo. Nothing here is built yet; this
is the plan that follows from `05-problems.md`.

## Market profile, not a fork

One engine, a `market` setting per household: `in` (today), `uk`, `us`, `de`, `fr`.
The profile decides the compliance gate, the card's house-rules block, the
cancellation policy, the currency, the default cadence and the default language
pair. The coordination core does not branch.

## New tables

| table | holds | solves |
| --- | --- | --- |
| `worker_credentials` | id doc, right to work, background check, insurance, each with issued/expiry/consent | P3 |
| `compliance_events` | what was checked, when, by which route, and the result | P3, audit |
| `access_grants` | key / lockbox / smart lock / alarm / concierge, holder, issued, revoked | P2 |
| `access_log` | entry and exit, by whom, which grant, how verified | P2, P5 |
| `incidents` | damage, injury, complaint, photos, timestamps, claim state | P4, P14 |
| `checklists` | per-room, per-market, per-climate items | P13, climate |
| `weather_events` | storm/snow/heat, area, window, affected shifts | P8 |
| `ratings` | household to worker, worker to household, private notes | P7 |
| `payments` | invoice, tip, cancellation fee, refund, provider reference | P12 |

## Changes to what exists

* **Docket** (`app/docket/planner.py`): add `frequency` (`daily`, `weekly`,
  `fortnightly`, `monthly`, `seasonal` with `season_start`/`season_end`) and a
  `market` aware start rule. `materialise` already idempotent, so this is a
  widening, not a rewrite.
* **Chase schedule** (`app/coordination/shifts.py`): a weekly job does not need a
  06:30 pulse. Add a `confirm_at` policy per frequency: day-before evening plus a
  two-hour reminder, and keep the 06:30 pulse for `daily` and for care.
* **Card** (`app/coordination/notify.py`): a house-rules block and a per-room
  checklist section; the care card stays as it is, but only for households whose
  market and profile allow it.
* **Languages** (`app/languages.py`): two per shift. `household_language` and
  `worker_language` replace the single `call_language`. Sarvam stays for Indic;
  add a second STT/TTS provider for the worker side.
* **Bench** (`app/coordination/shifts.py`): filter by compliance readiness and by
  distance, not only by priority.
* **Coverage** (`app/docket/coverage.py`): the reciprocity ledger becomes opt-in
  (`household.reciprocity: bool`, default false for western profiles), and courtesy
  coverage without pay is refused for an employed worker, because it is unpaid
  work.

## New routes

```
POST /v1/workers/{id}/credentials        submit a document, with consent record
GET  /v1/workers/{id}/compliance         ready / expiring / blocked, and why
POST /v1/households/{id}/access           issue a grant, with a method and a window
POST /v1/access/{grant_id}/revoke        revoke, and log who did it
POST /v1/shifts/{id}/incident            damage, injury or complaint, with photos
POST /v1/shifts/{id}/checkout            end of shift, with the checklist result
POST /v1/admin/weather                   register a weather event and reschedule
GET  /v1/households/{id}/payments        invoices, tips, fees, refunds
```

## Phases

1. **Profile + docket frequency.** Smallest change that makes a western household
   bookable at all: weekly cadence, day-before confirmation.
2. **Compliance gate.** Credentials, expiry, and the bench filter. Without this we
   cannot honestly offer a worker in the UK or US.
3. **Access and identity at the door.** Grants, codes, entry log, arrival proof.
4. **Worker-side language.** The second voice stack, so the call works in the
   worker's language.
5. **Weather events and payments.** Storm mode, cancellation policy, invoices.
6. **Care compliance.** Only if we sell v2 to western households: care plans,
   consent, registration, regulator-ready incident reporting.

## What we keep unchanged

Verification of the actual person, the whole-call commitment read, the ranked
bench and the cascade, one clean message per household, the dependency matrix, the
evidence trail on every call. None of that is Indian; it is just correct.

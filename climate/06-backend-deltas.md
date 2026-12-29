# 06 · backend deltas

what the split turns into in this repo. nothing here is built yet.

## the one structural change

a household is no longer one contact group with one language. it is:

* a **payer** (role `child`, meaning the adult child, 20s to 40s, abroad): currency, timezone, quiet hours, decision window, subscription, english or hinglish;
* a **beneficiary** (role `parent`, india): language, wake window, consent record, zero-ui, never billed;
* **workers**, unchanged.

`contacts` already carries role, language and timezone. the additions are small: `currency`, `quiet_start`, `quiet_end`, `decision_window`, `billed`.

## new tables

| table | holds | solves |
| --- | --- | --- |
| `consent_records` | data principal, purpose, language, method, timestamp, withdrawn_at | p2, p13 |
| `evidence` | arrival proof, voice note, before and after photos, call summary, retention date | p3 |
| `subscriptions` | plan, currency, provider ids, status, renewal, cancellation | p4, p5 |
| `invoices` | payer, period, amount, currency, tax treatment, provider reference | p4 |
| `payouts` | worker or agency, inr, method, reference, state, week | p4, p11 |
| `summaries` | weekly, per household, per payer language, sent_at | p14 |
| `festival_calendar` | festival, window, expected surge | p9 |

## changes to what exists

* **notify** (`app/coordination/notify.py`): add `payer_summary` (weekly, english), `evidence_note` (arrival with photo or voice note), and a hard rule that no amount ever appears in a beneficiary message.
* **tick** (`app/coordination/shifts.py`): a weekly summary job per household, and payer-facing decisions released into the payer's decision window, not ours.
* **card** (`notify.parent_card`): unchanged in language and tone; gains a consent line on the first ever message, and the gate block already there becomes mandatory per society.
* **coverage** (`app/docket/coverage.py`): unchanged, but courtesy coverage is refused for a paid worker; the ledger stays opt-in.
* **care** (`app/care/policy.py`): a care plan attachment written by the family, and a rule that anchor checks never instruct a medicine, only confirm it.
* **languages** (`app/languages.py`): language per contact rather than per household, transliteration for payer-facing text, and a recorded note when the call side borrows a supported voice because it has none for the household's language. Sarvam covers the indian languages end to end; no second voice provider is needed.

## new routes

```
POST /v1/households/{id}/consent         record the parent's consent, in her language
POST /v1/households/{id}/subscription    plan, currency, provider reference
GET  /v1/households/{id}/summary         the weekly summary for the payer
POST /v1/shifts/{id}/evidence            arrival proof, voice note, photos
GET  /v1/households/{id}/payouts         what we owe and what we paid, in INR
POST /v1/admin/festivals                 the surge calendar
```

## phases

1. **payer and beneficiary.** the contact split, two clocks, the rule that the parent is never billed. mostly widening what exists.
2. **consent on the first call.** dpdp, in the parent's language, withdrawable.
3. **evidence and the weekly summary.** the retention engine.
4. **billing and payouts.** subscription in usd or gbp, payout ledger in inr, float.
5. **festival and monsoon modes.** surge pricing, rebooking instead of failure.
6. **care for the diaspora parent.** care plan, liability rules, escalation.

## unchanged

verification of the actual person, the whole-call commitment read, the pulse and cascade, the dependency matrix, the reciprocity ledger, the care anchors, one clean card to the parent. the engine was never the western problem.

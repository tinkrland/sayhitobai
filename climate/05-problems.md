# 05 · problems

Fourteen new problems. Each one names why the Indian answer does not transfer, and
what we build instead.

### P1 · Cadence is weekly, not daily
India: every morning is re-verified. West: a missed week means a dirty house for a
fortnight, and the "morning pulse" is the wrong instrument.
**Build:** docket frequency (weekly, fortnightly, monthly, seasonal with a start and
end), and a day-before confirmation plus a two-hour reminder instead of a 06:30
pulse.

### P2 · The door has no guard
India: the watchman checks a name against a number. West: nobody is at the door.
**Build:** an access grant object (key, lockbox, smart lock, alarm code, concierge)
with issuance, use, revocation and an entry log; a one-time code where the hardware
allows; a photo-and-OTP identity check at the door as the fallback.

### P3 · Employment classification
India: cash, informal, no paperwork. West: employee vs contractor decides payroll,
tax, insurance and liability.
**Build:** a compliance gate before a worker is offered: identity, right to work
with expiry, background check with consent, insurance evidence, market-specific
extras. Expired document means off the bench, with an operator warning.

### P4 · Liability and damage
India: the relationship absorbs breakage. West: it is a claim.
**Build:** incident reports with photos and timestamps, a claim trail, and a policy
per market (who is insured, what the excess is).

### P5 · Identity at the door
India: gate + family recognition. West: a stranger with a key.
**Build:** verified worker profile with photo, a code the household can check, and
an arrival proof that is not just "she says she is there".

### P6 · Language is reversed
India: household Indic, worker Indic. West: household English, worker Polish or
Portuguese.
**Build:** two languages per shift, chosen per side; worker-side voice in their own
language, household-side card in theirs. Sarvam stays for the Indian and diaspora
side, not as the only stack.

### P7 · Trust is a rating, not a relationship
India: nine years, a favour owed. West: a rating, a repeat preference, and a
platform guarantee.
**Build:** keep "your cleaner" (preferred worker, not "a cleaner"), add ratings and
a repeat-booking preference, and retire the reciprocity ledger to an opt-in for
households that actually run that way.

### P8 · Weather cancels work
India: rain delays, nothing else. West: snow, ice, storms, heat, smoke.
**Build:** a weather event that can move many shifts at once, one message per
household, and a force-majeure branch in the cancellation policy.

### P9 · Elder care is regulated
India: an aya, no regulator. West: personal care is a regulated activity, with
registration, barred-list checks, care plans and medication rules.
**Build:** do not sell v2 to non-diaspora western households until there is a care
compliance layer: care plan, consent, staff registration, incident reporting. And
never let the system instruct a medicine: prompt, do not administer.

### P10 · Privacy and cameras
India: cameras are normal and unremarked. West: recording consent, GDPR/CCPA,
data minimisation, retention limits, and a worker who may refuse to be filmed.
**Build:** a camera-and-consent field on the household, a retention policy on
photos, and a worker-side preference that is respected, not overridden.

### P11 · Travel time and density
India: the bai walks the same three buildings. West: she drives 40 minutes for 90
minutes of work.
**Build:** geography-aware scheduling: cluster by postcode, price travel
explicitly, and prefer a nearby worker over a better-rated distant one.

### P12 · Money is a flow
India: cash at the end of the month. West: card on file, invoice, tip, cancellation
fee, deposit, refund.
**Build:** payments as a real flow with a policy engine, not a field on a booking.

### P13 · The scope is written, not implied
India: "bartan" is understood. West: what "clean" means is the complaint.
**Build:** per-room checklists, before-and-after photos on the first clean, and a
confirmation card that states house rules (shoes, pets, products, bathroom,
kitchen, cameras).

### P14 · Lone working and duty of care
India: someone is usually home. West: the worker is alone in a sealed house.
**Build:** a check-out at the end of the shift, a panic path that reaches a human,
and an incident log. This is also the evidence that we took duty of care seriously.

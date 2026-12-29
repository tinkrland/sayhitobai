# 07 · open questions

Decisions that change the architecture, and that only the founder can make. Each
one has a default I would pick, so work can continue either way.

1. **Which western market first?**
   Default: **UK**. English paperwork, one regulator culture, a large Indian
   diaspora, and right-to-work duties that are explicit enough to build against.
   The US is bigger but state-by-state on workers' comp and home-care licensing.

2. **What are we: marketplace, agency, or software?**
   Default: **marketplace with a compliance gate**, because it keeps us out of
   payroll until the volume justifies an agency entity. If we take the care
   vertical seriously, an agency (or a partnership with a registered provider) is
   unavoidable.

3. **Do we sell v2 (care) in the west at all?**
   Default: **not to non-diaspora households** until the care compliance layer
   exists. Diaspora households with a long-shift aya are the exception, and even
   there, medication prompting needs a written care plan.

4. **Do we keep the daily docket?**
   Default: **yes**, for diaspora households and for India. It becomes one
   frequency among five.

5. **Worker-side language stack?**
   Default: **Sarvam for Indic, one general multilingual STT/TTS for the rest**,
   chosen per worker. The call layer already abstracts this behind the rail.

6. **Who holds the keys?**
   Default: **the household**, via one-time codes wherever the hardware allows,
   with a lockbox as fallback and a full entry log. We never hold a physical key.

7. **Payments provider and currency?**
   Default: **Stripe**, one account per market, invoices generated from the shift
   record.

8. **Insurance posture?**
   Default: **require it from the worker or the agency, verify the certificate,
   and never imply cover we do not have.** Public liability plus a damage policy
   per market.

9. **Cameras?**
   Default: **household opt-in, worker consent recorded, no recording by us, and
   retention limits on any photo we store.**

10. **Does the reciprocity ledger survive?**
    Default: **opt-in only.** It is a real feature for households that run that
    way, and a wage violation for households that do not.

Answer these and the delta list in `06-backend-deltas.md` becomes a build order
rather than a menu.

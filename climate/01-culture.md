# 01 · culture

## rhythm vs appointment

an indian household runs a docket: bartan at seven, jharu after, pocha on a schedule, cooking twice, an aya for a parent who should not be alone. several people, most days, in a house that is occupied all day.

the software the payer has seen before runs a calendar: one cleaner, one slot, a confirmation screen, job done. that model assumes the tap, the doorbell and the payment are the same person, and in our market they are three.

**consequence:** the docket is the right primitive and it already exists. the appointment model is what the payer abroad expects to see, and it is exactly what must not leak into the parent's experience.

## presence

three absences to design around:

* the **worker** is in the house, often alone with the parent;
* the **parent** is present but not managing anything, and did not choose us;
* the **payer** is absent, in another timezone, and cannot see any of it.

in india, trust is community trust: the same bai for nine years, her sister in the next tower, the watchman who knows which flat she belongs to. police verification is the local document of that trust, and the society or rwa may demand it before she is allowed past the gate.

**consequence:** the gate block on the card is not decoration, it is how the worker gets in. and the payer's absence is why proof has to be manufactured (see `05-problems.md`, p3).

## relationship and money

cash, monthly, no contract, the rate renegotiated once a year, a diwali bonus that is expected rather than optional, sometimes an advance when a worker's child is sick. nobody signs anything; the relationship is the contract.

**consequence:** the adult child paying by card in dollars is a new layer, and it must not change the worker's terms. the worker is paid the way workers are paid here, and the paperwork exists for the payer without being imposed on the house.

## elder care

an aya, 6-hour, 8-hour or 12-hour shifts, at home, because the alternative is a facility that costs more and feels like abandonment. the shift is anchored to the parent's physical clock (out of bed, tea, timed medicines before or after food, nebulizer, mobility walk), and it carries local norms no western template has: lunch at the house, and the one hour post-lunch rest common in bengal, odisha and assam.

**consequence:** v2 is the product the diaspora actually wants and the one with liability. it stays, with a family-written care plan and the prompt-not-administer rule.

## the languages of one house, all indian

every party in this market speaks an indian language, and often a different one:

* the **parent** speaks hindi, bengali, punjabi, tamil, telugu, kannada, malayalam, marathi, gujarati or odia, and reads only her own script;
* the **worker** speaks hers, which may not be the household's: a bengali aya in a hindi household in noida, a bihari cook whose hindi is not the family's, a tamil bai in a telugu flat;
* the **child** speaks english or hinglish, and reads a latin-script message more comfortably than devanagari.

sarvam covers all of it: one vendor for speech in, text out, translation and transliteration across the indian languages plus indian english. there is no european language anywhere in the chain, and no second voice stack to buy.

so the problem is routing, not coverage:

* which indian language the call is in, decided per contact, not per household;
* what happens when the parent and the worker differ, and who gets translated;
* code-mixing, because "kal 8 baje aa jaungi" is how people actually talk, and a literal english transcript of it is useless to everyone;
* the one real gap: the call side speaks hindi, tamil, bengali, urdu and indian english. a punjabi or malayalam household borrows the nearest supported call voice, the card stays in the right script, and the mismatch is recorded per shift rather than hidden.

**consequence:** language is a property of a contact; transliteration is a first-class output for the payer; and the supported list lives in `app/languages.py`, where it can be checked, rather than in an assumption.

## the house's rules

shoes off at the door, a separate bathroom sometimes, separate utensils sometimes, pure veg, no non-veg cooking in the kitchen, the worker eats last or not at all. caste and community still shape who is allowed in which kitchen, and we neither encode that nor pretend it away: the household writes the rules in their own words, and the worker is told before she arrives.

**consequence:** the scope text is household-authored, and the card carries it verbatim.

# sayhitobai

sayhitobai is domestic help coordination infrastructure that handles the messy, recurring phone-call loop of getting reliable household help (jharu-pocha, bartan, cooking, aya, elder care) to actually show up at the door.

instead of giving families another directory of phone numbers to dial themselves, sayhitobai talks directly to saved workers, substitutes, and local service centres in indic languages (using sarvam.ai) making the 6:30 am confirmation calls, chasing down callbacks, verifying last-minute replacements, and sending a single clear confirmation message once someone is actually locked in.

---

## who sayhitobai is built for

* **adult children living away (nri or out-of-city kids)**
  * **the problem:** managing domestic help for aging parents from another timezone or city means either waking up at odd hours to make follow-up calls, or finding out too late that the maid or aya never showed up.
  * **how it works for them:** the adult child configures the household once. adding trusted workers, local agencies, preferred languages, and their parent's contact details. sayhitobai runs the entire coordination and morning re-confirmation loop in the background, handles replacements if someone cancels, and routes the final clean confirmation directly to the parent's phone while keeping the child informed only when needed.

* **elderly parents & senior households (direct users)**
  * **the problem:** constantly calling multiple agencies, repeating instructions, dealing with unanswered calls, and keeping track of who is coming when is exhausting and frustrating on a daily basis.
  * **how it works for them:** seniors can simply speak or message what they need in their own comfortable language (hindi, marathi, tamil, bengali, etc.)—or receive zero-effort updates set up by their kids. they never get spammed with failed calls or back-and-forth chatter; they only receive one simple, readable message (and optional voice note) in their language with the worker's name, arrival time, and agreed work once everything is settled.

* **busy multi-generational & working households**
  * **the problem:** juggling daily cooks, cleaners, and caregivers alongside work schedules turns minor worker delays or badli swaps into morning chaos.
  * **how it works for them:** sayhitobai acts as a quiet household coordinator that absorbs schedule drift, verifies substitutes directly so security gates and routines stay smooth, and keeps a clear written record of every arrangement.

---

## desi domestic help is structurally different from western blue-collar / home services

* **daily recurring micro-shifts vs. episodic appointments**
  * western home services (taskrabbit, handy, care.com) are built around discrete, scheduled appointments booked days in advance with formal calendar invites.
  * desi urban domestic help is daily or multi-times-a-day recurring infrastructure (morning jharu-pocha, noon cooking, evening bartan, full-day aya) - a living daily routine where every single morning is re-negotiated in real time.

* **oral, relationship-driven coordination vs. app/sms-first workflows**
  * western gig workers live inside apps, sms notifications, and digital calendars; automated text reminders actually work.
  * desi domestic workers operate almost entirely through short, informal voice calls in regional languages and dialects—texts go unread, apps aren't installed, and trust lives in a 15-second human-sounding phone check-in.

* **informal social networks vs. formal company dispatch**
  * in the west, if a cleaner cancels, a centralized platform algorithm or W-2 company dispatches another vetted employee from a dashboard.
  * in india, replacement happens through informal peer webs where a worker sending their sister, neighbor, or a loose local agency where names, numbers, and availability change verbally on the fly and must be chased down by phone.

* **high-frequency last-minute liquidity vs. strict cancellation policies**
  * western services rely on financial penalties, cancellation fees, and ratings to enforce reliability days ahead of time.
  * in india, financial penalties don't get someone to your door at 8 am; reliability comes from working the 6:30 am morning liquidity window when workers and agencies are actively deciding their route for the day.

* **multi-generational, cross-timezone households vs. single-buyer households**
  * western home service apps assume the person booking and paying on the app is the same person opening the door.
  * in urban india (and especially nri families), the decision-maker/payer lives in another city or timezone while an elderly parent is on-site, requiring split communication where the system absorbs all the messy re-routing silently and only delivers a clean, safe answer to the parent.

---

## silent failure cases of desi urban domestic help coordination (the unsaid rules)

* **the polite "haan" (the non-binding yes)**
  * saying "haan didi aa jaungi" on the phone does not mean a locked commitment; it often means "i'll try if nothing better or closer comes up."
  * hesitation markers like "dekhti hoon", "karta hoon", or "subah batati hoon" are soft nos that look like yeses to literal systems.

* **the agency hand-off illusion**
  * when an agency says "we will send someone tomorrow," they often haven't actually spoken to the worker yet.
  * until you talk directly to the person physically walking through the door, the slot is still empty.

* **the silent ghosting (no-call cancellation)**
  * workers rarely call to say they aren't coming out of fear of scolding, negotiation, or awkwardness.
  * instead, they simply stop picking up the phone, leaving the house waiting until an hour past the shift.

* **the unannounced badli (substitute swap)**
  * a worker sends their sister, neighbor, or friend without informing the house, assuming "kaam ho jayega" is all that matters.
  * the substitute often doesn't know the specific routine, where things are kept, or the exact flat/wing details.

* **the 6:30 am morning roulette**
  * workers decide their actual route and which houses they are skipping between 5:30 am and 6:30 am.
  * if you don't check in during that exact morning window ("aaj aa rahi ho na?"), someone else's follow-up call claims their morning hours.

* **the "bas nikal rahi hoon" time drift**
  * "on the way" often means "i am finishing another house two lanes over and will be there 45 to 60 minutes late."
  * consecutive delays cascade across morning cooking, cleaning, and elder care routines without any explicit update.

* **the gate & security bottleneck**
  * in gated societies (mygate, nobrokerhood, adda), a confirmed replacement still fails if the guard doesn't have the new person's exact name and phone number, or if an elderly parent doesn't recognize the name on the intercom call.

* **the multi-house domino effect**
  * a worker covers 4 to 6 houses in a tight loop; if one house asks for extra bartan or delays letting them in, every subsequent house gets silently dropped or compressed without warning.

* **the village / festival / rain vanishing act**
  * sudden hometown trips, local festivals, or heavy monsoon rain wipe out availability overnight with zero advance notice—making single-contact reliance guaranteed to fail.

* **the elderly parent communication gap**
  * elderly parents often won't call their kids abroad to complain that the maid didn't show up because they don't want to worry them, silently struggling through chores alone until hours later.

---

## the attempt
we've seen how ai has mastered busywork calls in the recent months, but, only in the world where words mean things. sayhitobai is built for the unique desi landscape and the world where words and "yes" don't mean anything. it abstracts away the daily running around of keeping up with your existing workers, substitutes, and local agencies—handling the 6:30 am "aaj aa rahi ho na?" check-ins, chasing callbacks, and re-verifying every time an aya or maid changes. instead of you spending mornings managing polite non-commitments across languages, sayhitobai absorbs the entire follow-up loop in the background and delivers one clean confirmation once someone is actually locked in.

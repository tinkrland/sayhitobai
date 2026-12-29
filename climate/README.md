# an overview

## 1. the western prior art trap
almost every home-services product built over the last fifteen years (taskrabbit, handy, care.com, urbanclap's standardized catalog model) borrows from the same western software playbook: treat domestic labor like an e-commerce SKU or a calendar invite. 

in that model, the hard problem is discovery and booking. once a user taps "book," selects a 10:00 am slot, and gets a confirmation screen, the software considers its job finished. if something goes wrong, a cancellation fee, a star rating, or a centralized dispatch algorithm steps in.

that entire architecture quietly assumes a world where words are binding contracts, calendars are single sources of truth, and the person tapping the screen is the same person opening the front door. in an urban indian household, almost none of those assumptions hold up.

---

## 2. where words and "yes" don't mean anything
ai voice agents have largely mastered busywork calls where words are literal, like booking a dentist appointment, checking store hours, or confirming a delivery window. in those worlds, "yes" means yes.

in desi domestic help, "yes" is social lubrication, not a locked commitment.
* **"haan didi aa jaungi"** often means *"i'll try to make it if nothing closer, higher-paying, or more urgent comes up."*
* **"dekhti hoon"**, **"karta hoon"**, or **"subah batati hoon"** sound cooperative to a literal listener, when in reality they are polite ways of keeping an option open without committing.
* **silence is the real cancellation.** workers rarely call ahead to say they aren't coming out of awkwardness or fear of pushback. they simply stop picking up the phone, leaving the house waiting until an hour past the shift.
* **the agency hand-off illusion.** when a local centre says *"kal kisi ko bhej denge"* (we'll send someone tomorrow), they frequently haven't spoken to the worker yet. until you speak directly to the person physically walking through the door, the slot is still empty.

---

## 3. daily choreography vs. isolated appointments
western home apps treat chores as isolated, episodic appointments. an indian household runs on interlocking daily and weekly choreography where every single morning is re-negotiated in real time.

* **the 6:30 am morning roulette:** workers wake up between 5:30 and 6:30 am and decide their actual route for the day during that window. yesterday's promise decays overnight; reliability only comes from a casual, warm 6:30 am *"hey aaj aa rahi ho na?"* check-in while morning dispatch is still fluid.
* **the cross-worker dependency matrix:** chores in an indian kitchen rely on each other. if the bartan bai takes an allowed leave without sending a badli, the cooking bai needs to be told beforehand to wash the vessels she uses while cooking (not the post-meal eating plates, just what is needed to cook). western booking tools have zero concept of one person's absence shifting the scope of another person on the same house's stabilized docket.
* **community reciprocity over transactional surcharges:** in western gig apps, every extra task triggers an instant price add-on. inside an indian kitchen, workers operate on mutual goodwill. a cook will usually wash her own cooking pots for a day without asking for extra money because she knows the bartan bai will cover for her when she takes a leave or runs late.
* **allegiances and village (gaon) trips:** when a regular cook goes to her village for a week or two, bringing in a random outside replacement can create insecurity over losing the kitchen or loyalty clashes. real coordination protects the regular worker's primary spot while leaning on the trusted person already inside the house's circle first.

---

## 4. aging in place vs. institutional elder care
in the west, multi-hour daily care is either financially out of reach or funnels seniors into assisted living and retirement facilities. in india, families rely on home attendants (ayas) working 6-hour, 8-hour, or 12-hour shifts so aging parents can stay comfortably in their own homes.

these shifts aren't flexible cleaning windows but rather they are anchored to an elderly parent's physical clock: getting out of bed, morning tea, timed medications before or after food, and nebulizer or mobility routines. they also carry deeply local norms that no western template accounts for—such as shared lunch at the house and the one-hour post-lunch rest (bhaat-ghum) common across bengal, odisha, and assam, which must be clearly understood upfront so there is zero awkwardness between the family and a regular or substitute aya.

---

## 5. the split household and zero-ui memory
western platforms assume one user: the buyer on the app is the person at home. in urban india, and especially for nri or out-of-city adult children, the person managing and paying lives in another city or timezone while an elderly mom or grandma is at home.

elderly parents don't want a high-tech app, a dashboard, or a flood of status notifications. hiring someone to do chores has become a chore in itself, and the whole point of abstracting that away is leaving the parent with nothing to manage: no waking up early to make anxious confirmation calls, no trying to remember which centre asked for a callback, and no opening the door to an unannounced stranger. all the chasing disappears into the background, and all that surfaces is one calm whatsapp message with the contact card attached once someone is actually coming.

# the gist

the place is india, and the engine is right because it was built for it: verification of the actual person, the whole-call commitment read, the 6:30 am chase, the ranked bench, one calm whatsapp message. none of that is western and none of it changes.

what changes is that the customer is usually not in the house. the payer is an nri or out-of-city adult child in another timezone, the beneficiary is a parent in noida or kochi who did not ask for us, and the worker is a bai who has never met either of them together. that split is the real problem space, and it is not a western problem at all:

* **three parties, one house.** who decides, who pays, who is present, whose clock, whose language.
* **money across a border.** usd in, inr out, subscription up, weekly payouts down, a float in between.
* **proof instead of presence.** the adult child cannot see the house, so arrival proof, a voice note in the parent's language, and a weekly summary become the product.
* **the parent as a data principal.** under dpdp she consents for herself, and her no outranks her child's card.
* **the indian calendar.** diwali deep cleans, monsoon no-shows, village trips, society gates.

this folder is the problem space, written down before it becomes code. each file ends with what it changes in the backend, and `06-backend-deltas.md` collects those into one plan.

| file | what it covers |
| --- | --- |
| `people.md` | the parent (60+, in india) and the adult child (20s to 40s, abroad), and the fact that we never serve children |
| `01-culture.md` | rhythm vs appointment, presence, trust, money, elder care, the languages of one house |
| `02-weather.md` | the indian seasons: monsoon, summer, fog, the festival calendar, village trips |
| `03-labour-law.md` | there is no employment paperwork here: police verification, a reference, dpdp consent from the parent, care liability, and the one foreign rule (the bill) |
| `04-market.md` | indian supply, agencies, the society gate, and how a diaspora child actually finds us |
| `05-problems.md` | fifteen problems the split creates, each with what we build |
| `06-backend-deltas.md` | payer vs beneficiary, consent, evidence, billing, payouts, weekly summary, phases |
| `07-open-questions.md` | the decisions only the founder can make, with a default each |

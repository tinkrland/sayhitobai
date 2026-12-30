# the goal

standard llms are heavily rlhf-trained on western corporate politeness where words are taken at face value, "yes" means a binding contract, silence is treated as a timeout error rather than a social signal, and every interaction is transactional. when you drop that brain into an indian household's morning routine, it completely fails because it doesn't know the social grammar of the room. my aim was to turn that cultural fluency into deterministic routines (rather than hoping the llm randomly guesses right on a phone call). think of it as grounded the llm, making it assimilate essentially.

## research 

the real research task is building a cultural translation & social-state layer between messy human norms and rigid state transitions, done by
- **decoding implicit social signals into deterministic states:** instead of asking an llm "did she confirm?" (where an untrained model sees "haan dekhti hoon" or "centre ne bola hai" and outputs confirmed), you map specific cultural speech acts directly to hard state rules: <br>
	- polite hedging ("dekhti hoon", "try karti hoon", "subah batati hoon") → deterministic state: soft_hedge (never confirmed; keeps fallback chasing active).
	- proxy promises ("kal kisi ko bhej denge" from a centre) → deterministic state: proxy_unverified (automatically triggers a mandatory sub-routine to extract the worker's direct number and call her).
	- awkwardness-driven silence (unanswered 6:30 am + 6:45 am calls) → deterministic state: silent_drop at 7:00 am (treated identically to an explicit "nahi aaungi", immediately triggering morning dispatch recovery).
	- time compression ("bas 5 minute mein pahunch rahi hoon") → deterministic buffer rule: maps to +25–40 mins reality check and politely asks for a landmark anchor ("abhi aap kahan tak pahunchi hain?").
	
- **encoding unwritten household & regional norms as first-class logic:** most edge cases aren't random. they follow deeply predictable cultural conventions that just haven't been written down as software rules yet:

	- reciprocity over transactions: knowing that a 1-day bartan-to-cook spillover is asked as a neighborly favor ("aaj bartan didi chutti pe hain, toh khana banane wale bartan aap sambhal lengi na?") without mentioning money, whereas a 10-day gaon (village) trip requires protecting the regular person's territory while arranging temporary coverage.
	- regional daily rhythms: knowing that an 8-hour aya shift in kolkata, bhubaneswar, or guwahati naturally carries expectations around lunch at the house and the post-lunch bhaat-ghum (rest hour) and surfacing that cleanly so neither party feels awkward.
	- respectful register & tone: knowing when to address someone as didi, bhaiya, or ji, keeping calls brief and warm rather than sounding like a call-center script, and never putting an elderly parent on the spot.

it's the deep anthropological + behavioral work of mapping how indian households actually negotiate, hedge, reciprocate, and recover and compiling those unwritten social rules into deterministic agent routines that's the moat over another twilio wrapper. yk what they say. when in rome, do as romans do. when in india, a confirmation is not a confirmation till they are physically at your doorstep 🤷🏻‍♀️.

---

## where this lives in the code

* `app/coordination/social.py` - the deterministic mapping: hedge, proxy, silence,
  time compression, firm. Phrase lists, no model.
* `app/coordination/commitment.py` - the whole-call read, which cannot be talked into
  a booking by a centre's promise.
* `app/coordination/tasks.py` - the 06:30 pulse works her round out loud instead of
  asking a yes/no question.
* `app/orchestration/engine.py` - a centre's promise is `pending_verification` until
  the person it named has said a time herself.

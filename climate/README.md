# climate/

the research folder, and the argument it makes.

## the thesis (climate/00-thesis.md)

standard models are trained on western corporate politeness: words mean what they say,
"yes" is binding, silence is a timeout error. dropped into an indian household's morning
it fails, because it does not know the social grammar of the room. so cultural intuition
is not left to the model. it is written down as deterministic state machine logic, and
the model is demoted to a sensory and language skin: it hears, it speaks, it translates.
it does not decide what a sentence committed anybody to.

**rules over models.** deterministic logic handles the routine steps; the model steps in
only where reasoning is genuinely needed. most agent builders go the other way and give
the model more autonomy. for high-context, non-western social environments that is
backwards: the less cultural autonomy the raw model gets, and the more local social
reality is encoded as rules, the more human and reliable the thing feels.

## what is in here

| file | what it covers |
| --- | --- |
| `00-thesis.md` | the argument, in the owner's words: states, not vibes |
| `01-culture.md` | three kinds of household, the spoken request, who is told what |
| `02-weather.md` | the indian calendar: festival surges, monsoon, gaon trips |
| `03-labour-law.md` | there is no employment paperwork here: police verification, a reference, care liability |
| `04-market.md` | saved numbers, centres, nearby providers, the gate |
| `05-problems.md` | sixteen problems the loop creates, each with what we build |
| `06-backend-deltas.md` | request intake, the provider ladder, the card and the calendar |
| `07-open-questions.md` | the decisions only the founder can make, with a default each |
| `data/social-states.jsonl` | invented, labelled utterances used to measure the classifier |
| `../research/india-domestic-help.md` | the fieldwork with its sources |

## how the rules are grounded

the state machine is not a prompt. each state is a phrase list plus an action, and each
one is measured against `data/social-states.jsonl`: an invented dataset of real-shaped
utterances in hindi, hinglish, tamil, bengali and marathi, labelled by social state.
`tests/test_social_dataset.py` runs the classifier over it and fails when a state drops
below its threshold, so a rule that stops matching real speech is a red test, not a
quiet regression.


---

# the gist

the user is the household. not a marketplace browser, not a dashboard: the person who needs help says what they need, out loud, in her own language, and sayhitobai does the rest of the morning for her. elderly people especially, because they lean on several workers at once and cannot spend their morning chasing all of them.

that is a different product from every home-services app the west has built, and this folder is the problem space it creates:

* **the request is spoken and vague.** "kal subah bartan" is a complete instruction to a household and an incomplete one to software.
* **"haan" is not a commitment.** that is the whole reason the loop exists.
* **the follow-up is the product.** a callback promised, an agency that has not called anyone yet, a worker who says "dekhti hoon".
* **confirmation is a name and a time**, never "someone is coming".
* **the household's own number** places the calls, so they look familiar and the household is never spammed.
* **the card is one message** in her language, with the worker, the time and the work, and the appointment lands in a calendar.

this folder is the problem space, written down before it becomes code. each file ends with what it changes in the backend, and `06-backend-deltas.md` collects those into one plan.

| file | what it covers |
| --- | --- |
| `01-culture.md` | who asks and how: the three kinds of household, who is told what, the spoken request, why the loop exists, what "done" means |
| `02-weather.md` | the indian calendar: festival surges, monsoon no-shows, village trips |
| `03-labour-law.md` | there is no employment paperwork here: police verification, a reference, care liability, cash |
| `04-market.md` | saved numbers, service centres, nearby providers, the society gate |
| `05-problems.md` | sixteen problems the loop creates, each with what we build |
| `06-backend-deltas.md` | request intake, the provider graph, the call ladder, the card and the calendar |
| `07-open-questions.md` | the decisions only the founder can make, with a default each |

the fieldwork behind these files, with sources, lives at
[`research/india-domestic-help.md`](../research/india-domestic-help.md): what a bai,
an aya, a badli and an agency actually are, what placement agencies charge, what
diwali costs, and where the platform models break.

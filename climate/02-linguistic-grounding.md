# 02 · linguistic grounding

the five languages are not a coverage decision, they are the map of where the work
is: hindi for delhi ncr, punjabi for chandigarh and ludhiana, bengali for kolkata,
malayalam for kochi, trivandrum and the gulf-nri elder-care households, marathi for
mumbai and pune. each carries its own register, its own honorifics, and its own way
of saying no without saying it.

## register: sound like the street, not like a call centre

| language | her address | the parent | opening cadence |
| --- | --- | --- | --- |
| hindi | didi / bhaiya | aunty ji, mata ji | "namaste sunita didi, bas ek second — aaj 9 baje aunty ji ke ghar, kitne baje pahunch paayengi?" |
| punjabi | bhenji / veere | aunty ji, bebe ji | "sat sri akal sunita bhenji, bas chhoti ji gal — aaj 9 vaje aunty ji de ghar, kinne vaje pahunchoge?" |
| bengali | didi / dada | mashimoni, kakima | "nomoshkar sunita didi, ektu janar chhilo — aaj shokale 9-tay mashimoni-er bari, koyta nagad pouchoben?" |
| malayalam | chechi / chetta | amma, achan | "namaskaram sunita chechi, oru cheriya karyam — aaj 9 manikku ammavan-nte veettil, ethra manikku ethum?" |
| marathi | tai / mavshi / dada | aaji, kaku | "namaskar sunita tai, ek chhota vicharaycha hota — aaj 9 vajta kaku yanche ghari, kiti vajta pohchal?" |

the opener never ends in "na?" and never introduces a company. textbook vocabulary
("kripya", "dhanyavaad", "suchit kiya jaata hai", "sir/madam", "reference number")
is a banned list in code, because that is the exact smell that gets a worker to hang
up in four seconds. `app/coordination/register.py`, tested by `tests/test_register.py`.

## the sixteen states, and what each one does

| state | surface (one of five languages) | what it really is | action |
| --- | --- | --- | --- |
| `hard_commit` | "haan didi, 9 baje pakka aa jaungi" | a clock time, volunteered | provisional lease; still subject to the 06:30 pulse |
| `soft_hedge` | "dekhti hoon" / "vekhdi aan ji, dassangi" / "nokkatte chechi" | a soft no, keeping options open | never booked; probe once for an anchor; keep sourcing |
| `deferred_answer` | "subah batati hoon" / "ravile parayam" / "shokale janabo" | will not call you back | ring them at 06:30; never wait for a callback |
| `conditional_escape` | "agar barish ruki toh" / "mazha ninnal varam" | names its own excuse | high drift risk; pre-warm the backup node |
| `proxy_unverified` | "kal kisi ko bhej denge" / "naale oraale ayakkam" | the centre has not rung anyone | extract the worker's name and number, then call her |
| `callback_stall` | "15 minute mein check karke batata hoon" | a timer, not an answer | chase in 15 minutes |
| `roster_uncertainty` | "subah 7 baje pata chalega kaun free hai" | the roster is made at dawn | dispatch call at 06:45, when their morning opens |
| `time_compression` | "bas 5 minute" / "ei toh beriye gechi" | 25 to 45 minutes away | buffer the ETA and ask for a landmark |
| `real_landmark` | "gate pe hoon" / "gate-il ethi" | actually at the door | arriving now; stop chasing |
| `unverified_badli` | "meri behen ko bhej rahi hoon" / "amar bodole rekha jabe" | a substitute nobody has vouched for | capture her number on the same call, verify her directly |
| `allowed_chutti` | "aaj chutti chahiye, tabiyat theek nahi" | one day off, no replacement | cross-slot dependency: ask the cook about the vessels |
| `emergency_leave` | a death, an illness, a wedding: an absence that has a reason. the reason is recorded as a claim, never verified or argued, and the dates are still asked for | `record_reason_and_dates` |
| `gaon_leave` | "agle hafte gaon ja rahi hoon das din" | a village trip; her place is held | protect the slot; look inside the house first |
| `scope_pushback` | "11 baje dusre ghar pahunchna hai" / "khana wahin milega na" | a boundary asked as a question | write the scope into the card before it becomes an argument |
| `declined` | "nahi aa paungi, aaj band hai" | a real no | re-dispatch |
| `silent_drop` | no answer, dead line | the answer | re-dispatch at 07:00 |
| `unknown` | anything else | not yet a signal | probe once for a clock time |

`app/coordination/social.py`. the order of the checks is the order of the culture:
an arrival landmark beats an ETA, a badli beats the no she came with, a village trip
beats a sick day, and a condition beats a hedge because it names its own excuse.

## what measuring the rules changed

`climate/data/social-states.jsonl` (82 utterances, five languages, bai/aya/centre
speakers) and `scripts/measure_social.py` are the referee. the rules were wrong in
ways reading could not catch:

* **a clock decides firm, not "aa jaungi".** "haan aa jaungi" with no time was being
  booked. firm now needs a real clock in any of the five scripts.
* **a village trip needs a duration.** "gaon ja rahi hoon" without "das din" is
  today's no, not a protected slot.
* **a badli outranks the no.** "nahi aa paungi, meri behen ko bhej rahi hoon" is a
  substitution, not an absence.
* **a sick day is not a plain no.** "tabiyat theek nahi" asks for the dependency
  check, not a re-dispatch.
* **"15 minute" is not "5 minute".** bare digit markers matched inside longer ones;
  the digits are bounded now.
* **a centre's "koi nahi hai" is a proxy**, not a decline: they are still looking.

run `python3 scripts/measure_social.py` after touching a marker list. a state below
its floor fails the build.

## in code

the five families are not only prose. `app/coordination/social.py` carries
`FAMILIES` (family to member states) and `INTENT_CLASS` (state to the taxonomy's own
name), so a row invented by adaption, a state in the state machine and a heading in
this document are the same vocabulary. `tests/test_taxonomy.py` fails if a state
belongs to no family, to two families, or if a family goes empty.

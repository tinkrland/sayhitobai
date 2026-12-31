# leave, and why a slot is territory

Fieldwork on the one thing a scheduling system gets wrong first: the difference
between a worker who is absent and a worker who has lost her place. Sources are
Reddit threads and press, gathered with Firecrawl and Tavily on 2026-12-31. Quotes
are as written by the household, so the spelling is theirs.

## 1. What "leave" actually means

Three different absences get called leave by households, and they are not the same
event:

* **The ordinary chutti.** A fixed allowance, usually a few days a month.
  > "3 days per month is the allowed leave. More than 3 leaves is deducted from
  > salary" — r/hyderabad, [1s0ifjk](https://reddit.com/r/hyderabad/comments/1s0ifjk/the_house_helpmaid_who_works_at_my_home_is_always)

  Note what the household does with the excess: it deducts. That is the household's
  own money arithmetic, offline, and not ours to model. What matters to us is that
  three days a month is treated as normal, so a single missing morning is not
  misconduct and must not trigger a replacement.
* **The gaon trip.** Now frequent and cheap where bus travel is free for women.
  > "She would go to her village every two to three months and she goes out to…
  > when she goes to her village she will stay for 5 days minimum and it'll mostly
  > goes up to 10 days" — r/AskIndianWomen, [1puxfz6](https://reddit.com/r/AskIndianWomen/comments/1puxfz6/the_maid_at_our_house_is_very_rude_what_should_i)
  > "Before these free buses, she barely went once or twice a year. Now it's like a
  > monthly…" — r/hyderabad, [1uvz8pq](https://reddit.com/r/hyderabad/comments/1uvz8pq/the_maid_who_works_at_my_home_has_completely_lost)

  So a ten-day absence is a routine event with a seasonal shape, not an exception.
  The stated reason is almost always a family one: illness, a death, a function.
* **The long absence that ends the arrangement.**
  > "maid went to her village and never came back (she says her mil is seriously ill
  > and her husband has asked her to take care of her till she is alive)" — r/Frugal_Ind, [1wjl4p4](https://reddit.com/r/Frugal_Ind/comments/1wjl4p4/prontourbancompany_locally_hired_maid)

## 2. The real risk is the unfilled gap, not the absence

The clearest account of what our product must prevent, from a Bengaluru household
whose maid left for her daughter's wedding:

> "They could not find anyone for just those days, so they had to hire a full time
> maid… The old maid came back asking to be hired back. They couldn't let the new…"
> — r/Bengaluru, [1ttixrw](https://reddit.com/r/Bengaluru/comments/1ttixrw/its_actually_easier_finding_a_maid_in_blore_and)

Read it as a state machine: the absence was survivable, the *gap* was not. Two weeks
of no cover forced a permanent hire, and the returning worker's slot was gone. That
is the failure mode. A worker who is away for fifteen days is not a vacancy; a
household that cannot fill fifteen days will make one.

This is why leave is the moment our system has to work hardest, and why the only
correct output during a gaon trip is a *covering arrangement that expires*, with the
regular's slot explicitly held.

## 3. Who covers, and for how long

The badli is the institution, and it is a market, not a favour:

> "replace their cook temporarily. This month long stint was one of around 20 wild
> card assignments Mukhia landed this summer while many of his counterparts were
> away on their annual leave." — TOI, [Badli bais take over Mumbai households](https://timesofindia.indiatimes.com/city/mumbai/badli-bais-take-over-mumbai-households/articleshow/47612878.cms)

Two facts follow. Cover is routinely *month-long*, and a badli runs many assignments
in a season, so she is a professional stranger to this house: verify her directly,
expect her to re-confirm daily, and do not treat her arrival as the arrangement
settling. The generation counter exists for exactly this.

## 4. What the household does in the gap

Not nothing, and not a replacement hire: they absorb it.

> "On days she didn't show up, I did everything myself. Coming back to dirty floors
> and piled up utensils after work was frustrating, but I never deducted her salary."
> — r/AmItheKameena, [1q7b26y](https://reddit.com/r/AmItheKameena/comments/1q7b26y/aitk_for_firing_maid_whose_husband_had_a_brain)

The vessels pile up first. That is the concrete argument for the one-day spillover
ask to the cook: the pressure in the house is on bartan, the person already inside
the house is the cheapest answer, and the ask is a favour because nothing about it is
billable. `register.favour_ask()` is the phrasing; this thread is why it exists.

## 5. Notice, and the truthfulness problem

There is no written contract to appeal to, which both sides know:

> "Most families in India hire a maid on a verbal understanding. It works fine until
> it doesn't — a dispute over leave, an argument about…" — [labourwala.in](https://labourwala.in/blogs/maid-agreement-format-india-2026-free-download)

And the announced return date is unreliable by default:

> "She will never come at the time she says." — r/AskIndianWomen, [1puxfz6](https://reddit.com/r/AskIndianWomen/comments/1puxfz6/the_maid_at_our_house_is_very_rude_what_should_i)

So a leave date is a `soft_hedge`, never a booking. The system's job is to hold the
slot and re-ask on the day she said she would be back, not to believe the date.

## 6. Rules this grounds

| rule | what it does | where |
|---|---|---|
| slot protection | a worker on leave keeps her slot for the whole absence; cover is created with an expiry, and the returning worker is not displaced by it | `protected_during_leave` (to build) |
| chutti is normal | one missing morning inside the monthly allowance never starts a replacement | cascade gate on `at_risk` |
| gaon trip is routine | absences of 5-17 days are planned for, not escalated | `gaon_leave` state |
| cover expires | a badli's arrangement is dated, and the regular's return is the default end | generation bump + `_adopt_substitute` |
| re-ask on the stated day | the return date is chased, not trusted | chase on `gaon_leave` |
| spillover is a favour | the cook is asked, plates excluded, no money | `register.favour_ask()` |
| an emergency is not a holiday | a death, an illness, a wedding is `emergency_leave`, with the reason recorded as a claim and the dates still asked for | `EMERGENCY` in `social.py` |

## 7. What this fieldwork does not establish

* **Regional variation is thin here.** Everything above is Delhi/Mumbai/Bengaluru/
  Hyderabad. The Kolkata/Bhubaneswar/Guwahati aya norms (lunch at the house, the
  bhaat-ghum rest hour) are in `01-culture.md` from earlier reading and were not
  re-tested in this pass. Do not treat them as equally evidenced.
* **Nothing on how a household decides to hold a slot versus replace.** We know the
  gap forces a hire; we do not know how many days of cover a household tolerates
  before giving up. That number sets how hard we work on day three.
* **Nothing on what a badli costs the regular.** Whether the regular pays the badli,
  or the household does, is the worker's arrangement and stays offline. We model the
  absence, never the split.

## 8. Corpus rows added from this pass

`fieldwork-states.jsonl` gains the leave-reason utterances as reported speech
(`someone is sick`, `somebody died`, `some function is there`), and
`fieldwork-outcomes.jsonl` gains the absence and slot-loss outcomes, including the
Bengaluru replacement. `measure_social.py` scores only the utterance file, so the
outcomes stay evidence rather than test data.

## 9. Correction: gaon is the village, not the emergency

An earlier pass read "someone is sick", "somebody died", "some function is there" as
a way of saying *gaon trip*. That is wrong, and the owner corrected it. **Gaon means
the village**: the normal, seasonal trip home, where the dates are the whole question
and no reason is owed to anyone. An **emergency** visit is a different event that
happens to point at the same village, and its defining feature is the reason.

So the rule is not "a reason is a duration". It is:

* `gaon_leave` — village, routine. No reason needed. Asks *kab tak*, protects the
  slot, expects her back on the day she named, and re-asks that day rather than
  trusting it.
* `emergency_leave` — a death, an illness, a wedding. The reason is the point of the
  message: record it as a claim, never verify it, never argue with it, and *then* ask
  for dates. Collapsing this into the routine trip would make the system treat a
  bereavement as a holiday, and treating a routine trip as an emergency would put a
  household into crisis mode every season.

Both keep the slot. Only one is expected to have a reason at all.

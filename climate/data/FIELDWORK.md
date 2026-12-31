# fieldwork rows, and why they are split in two

adaptionlabs was asked for this first and never finished a run, so the corpus was
gathered instead: tavily for the questions, firecrawl for the threads, and the
quotes come from what households actually wrote about their help. two files,
because only one of them can be scored.

* `fieldwork-states.jsonl` — utterances, including the emergency-leave reason lines
  (`someone is sick`), which are `emergency_leave` and not `gaon_leave`: gaon is the
  village trip, routine and reasonless; an emergency is the reason-bearing one. what she or the centre actually said, in
  their words, labelled with the state the sentence performs. scored by
  `scripts/measure_social.py` alongside the invented set.
* `fieldwork-outcomes.jsonl` — outcomes. "she stopped coming without informing",
  "he blocked me". these are not speech acts, so scoring a classifier on them
  would be a category error. they are the evidence behind the rules, and each row
  says which rule it justifies.

the first pass through the real quotes broke five things, which is the point of
using them: "she said i cant do" was unknown (declines are not only "nahi aa"),
"maid bahut kam ho gayi" was unknown (a centre with no staff is roster
uncertainty, not a promise), "please spare us this month" was unknown (a centre
declining work), "random reasons and excuses" was unknown (a hedge seen from the
other side), and "she will come in 5 min" only classified once the arrival
context was set. all five are now markers with a source.

sources are in the rows themselves: r/noida 1tglfs0, r/bangalore 1d5rrv7,
r/pune 1j48ppq, r/Bengaluru 1ttixrw, r/Kerala s83ce7, the TOI piece on badli bais
in mumbai, and a substack essay on domestic work.

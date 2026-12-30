# adaptionlabs

**abandoned.** the owner asked for this by hand with tavily and firecrawl instead, and the runs never produced a row: seven invented datasets, all still `running` an hour later, with `download` answering 422 until a run yields rows. the ids stay here so the work is not repeated blindly. what replaced it is `FIELDWORK.md` and the two fieldwork files beside this one.

# the invented dataset

the classifier in `app/coordination/social.py` is a rule set, so it can be scored. what
it is scored against should not be the same sentences the rules were written from.

## what was run

adaptionlabs invents datasets from a prompt (`POST /api/v1/datasets/invent` with
`name`, `rows` as a number, and `dataset_prompt`). two runs were started for this repo:

| dataset | id | rows | status |
| --- | --- | --- | --- |
| `sayhitobai_social_states` | `f0964ed5-b915-4f77-8a40-33fa628895c0` | 60 | running |
| `sayhitobai_probe` | `be7874e9-2886-449c-ab77-18ad8fa75d08` | 24 | running |

inferred taxonomy: `language` / `language.sociolinguistics`,
`language.multilingual_communication`. estimated 6 credits, 2096 available at the time.

the prompt, verbatim:

> Invent a labelled dataset of short phone utterances heard in urban Indian domestic-help
> coordination calls, for a deterministic social-state classifier. Each row is one
> utterance or one two-line exchange, in Hindi, Hinglish, Tamil, Bengali or Marathi
> (transliterated or native script), with the speaker being a part-time bai
> (cleaning/cooking), an aya (elder-care attendant), or a local service centre
> coordinator. Label each row with exactly one state: firm (a specific clock time she will
> arrive, volunteered while describing her round), soft_hedge (polite deferral: dekhti
> hoon, subah batati hoon, try karti hoon, dekh ke batati hoon), proxy_unverified (a centre
> promising to send somebody without naming or connecting the person: kal kisi ko bhej
> denge, koi bhej denge), time_compression (on-the-way talk with no real distance: bas
> paanch minute, nikal rahi hoon, raste mein hoon, almost there), decline (a clear no: nahi
> aa paungi, chutti hai, gaon ja rahi hoon), or silence (no answer, phone switched off,
> line dead, one ring and cut). Also record whether a clock time was actually given, and
> one short reason field. Keep utterances short and natural, the way people actually speak
> on the phone, including code-mixing, half sentences and background noise cues.

## what is in the repo now

`social-states.jsonl`: 48 rows, six states, eight each, hindi, hinglish, tamil, bengali and
marathi, transliterated and native script, speakers marked as bai, aya or centre. it is
the fixed target the rules are scored against today. every state reads at 100% against it,
and three rules were added because of it: transliterated marathi hedges, tamil and bengali
"five minutes" compression.

## swapping the invented set in

```sh
curl -H "Authorization: Bearer $ADAPTIONLABS_API_KEY" \
  "https://api.prod.adaptionlabs.ai/api/v1/datasets/<id>/download" > /tmp/invented.json
python3 scripts/from_adaption.py /tmp/invented.json   # maps columns, writes the jsonl
python3 scripts/measure_social.py                     # re-score, expect new misses
```

`scripts/from_adaption.py` does not exist yet: it is the one step left when the runs
finish, and its whole job is to rename the invented columns to `utterance`, `speaker`,
`state`. the download endpoint answers 422 until a run has produced rows, which is why
the local set is here first.

## the five families, one run each

the second pass asked adaption for one dataset per family of
`climate/02-linguistic-grounding.md`, so the invented rows are labelled by grounded
intent class rather than by whatever the model felt like writing:

| dataset | family | rows | id |
|---|---|---|---|
| `sayhitobai_commitment_spectrum` | hard_commit, polite_hedge, deferred_answer, conditional_escape | 30 | `79fcbc63-37db-467b-b6e2-25d44193fdbb` |
| `sayhitobai_centre_deflection` | proxy_promise, callback_stall, roster_uncertainty | 30 | `8133ec57-eb14-48a5-b06a-74e8e84bd045` |
| `sayhitobai_time_compression` | time_compression, real_landmark | 30 | `bb4efe8a-afa4-4797-a89b-1862bbcc3e20` |
| `sayhitobai_substitution_leave` | unverified_badli, allowed_chutti, gaon_leave | 30 | `67b92d86-a624-4998-a842-0f373451e94c` |
| `sayhitobai_scope_pushback` | time_ceiling, task_exclusion_probe, long_shift_cue | 30 | `81dbdb62-13e3-4cb9-88b5-28555ff0c8e9` |

plus one strict run, `sayhitobai_intent_labels` (`cf77ed78-346c-47c7-be6e-dd87f1191453`,
120 rows), whose prompt demands that `enhanced_completion` be exactly one of the
fifteen intent tokens and nothing else. that is the one worth waiting for: it is a
classification set, not a corpus of example calls.

the first attempt (`sayhitobai_probe`, 24 rows) came back as generic indian phone
calls with prose completions and maps to zero states. it is kept only as a reminder
that a vague `dataset_prompt` gets a vague dataset, which is the same lesson as the
rest of this repo.

## bringing it in

```
python3 scripts/from_adaption.py           # what has finished, and how many rows map
python3 scripts/from_adaption.py --merge   # write climate/data/adaption-<family>.jsonl
python3 scripts/measure_social.py          # score the rules against both sets
```

`from_adaption.py` reads adaption's CSV (`enhanced_prompt`, `enhanced_completion`),
takes the intent token out of the completion even when it arrives inside a sentence,
and maps it to one of the sixteen states with `social.INTENT_TO_STATE`. rows it
cannot label are skipped and counted, never guessed.

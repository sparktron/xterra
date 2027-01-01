# Holdout scoring sheet (Task 18)

Fixed on 2027-01-01, before any holdout text was read for answers and before any model saw it. It carries out the
"Evaluation and rollout" section of [PIPELINE-REVIEW-2026-12-15.md](PIPELINE-REVIEW-2026-12-15.md). Change a rule here only
before the holdout run, and say why in this file.

## Order of work

1. Write `data/task18-holdout/reference.json` from the 60 chunks' text alone. No model output may exist yet. The run refuses to
   start until every chunk has an answer, and stores the file's SHA-256.
2. Repeat the guarded run on the 30 development chunks, and score both guarded runs. Fix what they show now, not later.
3. Run the holdout **once**: `extraction_fresh_pilot.py --holdout`. It has one fixed directory, so a second run is refused.
4. Score it, read it by hand, report it. A holdout that led to a change is a development set from then on.

Steps 2 and 3 use the GPU and need the user's approval.

## The sample

`scripts/holdout_sample.json`: 60 chunks from 60 threads, 30 per generation, 5 per stratum per generation (guides,
diagnostics, values, conflicting replies, short answers, irrelevant controls). None of the 93 threads used by a pilot is in it.
`scripts/holdout.py` chose them by rule.

## The reference answer

Per chunk: whether it is relevant, its trouble codes, a line on what a reader must check, and its items. An item is one thing the
wiki should keep: the post that says it, every job it may be filed under (none means it must publish nowhere), the key
details as patterns, and the outcome if the text reports one.

- Accept every job a reader could reasonably look under, going by the titles in `config/topics.yaml`.
- List further right jobs for the chunk's minor content in the outer `jobs`, so an extra true record is not called wrong.
- `worked` needs the author to say the repair fixed the fault. A car that starts again, or a part that was merely fitted, is not enough.
- Count each distinct trouble code once per chunk.

## Counts

`scripts/score_stages.py` copies the run, does a real `xw export` and `xw qa` of the copy, and counts per generation:

| Count | Meaning |
|---|---|
| extracted | a record citing the item's post holds all its details |
| routed | such a record is filed under an accepted job |
| verified | the claims that pass the publication gate still hold the details |
| published | the exported page of an accepted job shows them |
| right job | records filed under an accepted job ÷ records filed under any job |
| unassigned | records filed under no job, always shown beside the ratio above |
| codes | stated in the chunk / in any record / as a code entry / on a page |

Each lost item is listed with the stage that lost it and the recorded reason. An item counts at a stage only if it passed the
ones before. Patterns are mechanical: read every item "lost at extracted" before calling it a model miss.

Report numerators and denominators by generation, with a 95% Wilson interval for each ratio. Report cost from the call log:
calls, GPU minutes and tokens per stage, and published items per GPU-hour. Report agreement as the share of hand-read
published claims on which the hand reading and the local verifier's verdict agree.

## Read by hand

`score.json` lists under `inspect`, for every chunk, everything that published beside its "must check" line. Read all of it
against the source. The outcome check only compares posts and status, so it can miss a wrong `worked` on a post that also holds
a right one.

## Decision

Any one of these stops promotion: a claim under the wrong author, an unsupported success, several reports claimed where there is
one, a safety value without its mark, a value for the wrong vehicle, a hidden disagreement, an irrelevant chunk that
published, a lost record without a reason, an empty job page, or a `qa` violation.

Targets: at least 95% right job, in each generation. Recall is reported beside it and has no agreed target. On the development set, at
least 10 of its codes at extraction (the review says 10/16; the text holds 15 distinct codes per chunk).

## Development baseline

Arms stored in December, scored on 2027-01-01 without running a model. 30 chunks, 84 items to publish and 2 to keep out, 15 codes.

| | candidate, 2nd gen | candidate, 1st gen | guarded, 2nd gen | guarded, 1st gen |
|---|---|---|---|---|
| extracted | 37/42 | 35/42 | 37/42 | 37/42 |
| routed | 24 | 30 | 22 | 32 |
| verified | 22 | 30 | 19 | 31 |
| published | 20 | 28 | 18 | 30 |
| right job | 58/74 | 44/57 | 27/42 | 63/72 |
| unassigned records | 7 | 3 | 7 | 4 |
| codes: stated / any record / entry / page | 5 / 5 / 0 / 4 | 10 / 10 / 10 / 10 | 5 / 4 / 0 / 4 | 10 / 9 / 5 / 9 |

Both layouts give the same counts and no `qa` violation. Both irrelevant chunks published nothing and both keep-out items stayed out.
No torque, capacity, pressure, dispute or factory match published, so these rules are untested here.

**Neither arm passes.** Right job is 102/131 (78%, interval 70–84%) for the candidate and 90/114 (79%, 71–85%) for the guarded arm.
Both publish 48 of 84 items (57%, 47–67%).

| Cost from the call log | calls | GPU minutes | tokens in / out | published items per GPU-hour |
|---|---|---|---|---|
| candidate: extract + verify | 40 + 282 | 18.5 + 19.4 | 437,414 / 88,031 | 76 |
| guarded: extract + verify (stopped once and resumed) | 40 + 252 | 25.5 + 28.1 | 403,784 / 92,237 | 54 |

- **Filing is the largest loss** (18 and 20 items). The commonest error puts catalytic converter and oxygen sensor codes under
  second-generation "EVAP system faults" (4 and 9 records), although an engine trouble code job exists.
- **The guarded arm publishes two unsupported successes.** One calls an intermittent no-start fixed because the car started after
  charging a battery that the attempts had drained. The other marks a discussion of seized alignment bolts as `worked`. The candidate
  has the first one. Its other two flagged outcomes are fair readings that the answer key lacks.
- **One correction is hidden.** In an overheating thread the radiator advice turned out wrong for that owner. The fix (a reversed
  fan) publishes on another page, and the page with the advice does not say so.
- Some wording claims more than its source: one reply's canister advice becomes "a standard solution".

**The answer key was changed after the scores were seen**, so these numbers lean in the model's favour. The first version gave
54/114 for the guarded arm and 85/131 for the candidate. What changed: records that hold no listed item are now judged against all of the chunk's jobs, five
chunks gained further right jobs, both U-joint items accept "CV axles and U-joints", and one missing `worked` was added. The holdout key may
not be changed this way.

## Limits

- One reader wrote the answers and knows the model's habits. A second reader has not checked them.
- One chunk per thread cannot test guides split over several chunks or a dispute between threads.
- The irrelevant controls are chunks the v1 model called irrelevant, and the strata come from mechanical signals.
- The development chunks were picked for difficulty. Do not extrapolate their rates.
- The guarded arm predates Task 16's prompt and retry changes. A second guarded run on today's code therefore measures those
  changes and run-to-run variation together.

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

## Second guarded run (2027-01-01)

Today's code on the same 30 chunks, scored with the same key and rules. 28 chunks gave 106 records, 2 were irrelevant. Every claim due
was judged: 11 records with no job were deferred, and 0 of 246 decoys were accepted. Both layouts give the same counts and no `qa` violation.

| | as run, 2nd gen | as run, 1st gen | without the job check, 2nd gen | without the job check, 1st gen |
|---|---|---|---|---|
| extracted | 38/42 | 34/42 | 38/42 | 34/42 |
| routed | 4 | 6 | 28 | 28 |
| verified | 4 | 6 | 26 | 26 |
| published | 4 | 6 | 21 | 24 |
| right job | 5/5 | 8/8 | 38/44 | 41/51 |
| unassigned records | 46 | 47 | 7 | 4 |
| codes: stated / any record / entry / page | 5 / 5 / 4 / 0 | 10 / 10 / 10 / 1 | 5 / 5 / 4 / 3 | 10 / 10 / 10 / 10 |

**The left half is the result. The right half is a diagnostic**: a throwaway copy of the run with the verifier's 95 `job` verdicts deleted,
so that it can be compared with December, whose arms never had that claim judged.

- **The job check rejects nearly everything.** Since Task 08 the verifier judges whether each record is about its job, and a rejection
  unfiles it. It rejected 82 of 95 filings, called 13 partial and supported none. By the answer key, 66 of the 82 rejected filings were
  right and 16 wrong, so it discards 66 of 79 right filings. The claim quotes our page title, which the author never wrote, and
  `prompts/verify.md` has no rule for it. As run, 10 of 84 items publish (12%, interval 7–21%), and 13/13 right jobs says
  little. Extraction v2 cannot be promoted or sent to the holdout until this is fixed. Dropping the check is not the fix: it
  also stopped all 16 wrong filings.
- **Without that check, filing is still short of 95%:** 79/95 (83%, 74–89%), against December's 79%. 45 of 84 items publish
  (54%, 43–64%), against 57%. The intervals overlap, so neither change is a shown gain or loss.
- **The trouble-code retry works here.** 14 of 15 codes became entries, up from 5. December's filing of catalyst and oxygen sensor codes
  under "EVAP system faults" does not recur. The 16 wrong filings now sit mainly under parts diagrams, electrical faults, specifications by year,
  heater core and bumpers.

| Cost | calls | GPU minutes | tokens in / out | published items per GPU-hour |
|---|---|---|---|---|
| extract + verify | 43 + 190 | 18.7 + 17.2 | 371,609 / 83,068 | 17 as run (75 without the job check) |

**Read by hand** against the source: all 13 records the run published (9 chunks). Of the diagnostic copy, chunks 1371, 1355, 1436,
1540, 1449, 1418, 2511 and 2022, part of 1651 and the extra records of 2440 were not read against the source, so its findings may be
incomplete:

- As run, one unsupported success: springs that gave about 1.5 inches of lift are marked `worked`, although nothing was being repaired.
- As run, the trouble code table gives "replace the canister" as the fix for one code. The source has only the owner's plan to fit one
  and a reply that it is no surprise.
- As run, a leaking-injector case does not say that it happened on a different model (an R50 Pathfinder).
- As run, a wheel spacer report cites 19 posts by 8 authors as one report with one `worked`, and leaves out their disagreement about
  front spacers.
- Only in the diagnostic copy, two more unsupported successes: the charged-battery start already seen in December, and loose gap guards
  marked `worked` for a method that joins one person's plan with another's advice. The scorer flags only the first.
- Only in the diagnostic copy, three wrong details: ball joint covers said to be replaced (the joints were), an extra fuse placed in
  the IPDM (the owner had forgotten where it was), and a bump stop gap of 0.5 inch given as a camber value. The hidden overheating
  correction seen in December recurs.

Agreement between the hand reading and the verifier's verdicts was not counted for this run.

## Job check fix (2027-01-01)

The `job` claim now asks whether the report belongs on the wiki page, `prompts/verify.md` has a rule for judging that, and a planted
decoy is never made from a page title. The 95 filings above were judged again on copies of the same run, twice, because the first
wording had two faults: it refused trouble code records that describe a repair, and it called a side topic `partial`, which rejects nothing.

| | before | first wording | second wording (kept) | no check |
|---|---|---|---|---|
| right filings kept | 13/77 | 71/77 | 69/77 | 77/77 |
| wrong filings rejected | 18/18 | 7/18 | 9/18 | 0/18 |
| kept records that are right | 13/13 | 71/82 (87%) | 69/78 (88%, 80–94%) | 77/95 (81%) |
| expected items published | 10/84 | 44/84 | 43/84 (51%, 41–62%) | 45/84 |

- **The check is usable again, and still misses the 95% target.** It halves the wrong filings for two lost items. 9 wrong filings stay:
  3 called `supported`, 6 `partial`. Rejecting `partial` as well would also drop 18 right filings, so it does not.
- **The two wordings are not shown to differ.** Two filings each way is within run-to-run variation. The second is kept for what it says.
  Trouble code records are still refused too often: 5 of its 8 wrong refusals.
- **These counts differ from the scorer's by two records.** The key accepts "Tires, wheels and fitment" for any record of chunk 1418 that
  holds no listed item, so two speaker swaps filed there scored as right. All 95 filings were read again by title and summary, not
  against the source, and only those two changed. The key is unchanged. By the scorer alone: 69/78 kept filings are right, from 79/95.
- The rule was written after seeing these filings, so the numbers lean in its favour.
- Cost: 190 calls and 4.9 to 5.0 GPU minutes per run. 0 of 190 new decoys were accepted in each, and `qa` found no violation in either layout.

## Filing at extraction (2027-01-01)

Extraction v2 now writes a record's summary before it picks the page, can only answer with a listed title or "none of these", and sees
for each title the aliases and a few `covers` subjects from `config/topics.yaml` (wheel alignment, lug nuts, stereo wiring, ABS and
others). Rule 6 of the prompt says what the reference and fault pages are for. v1's prompt, schema and fuzzy matching are unchanged.
One full run on the same 30 chunks, with the fixed job check:

| | before (fixed check) | now |
|---|---|---|
| records / filed by the model | 106 / 95 | 130 / 130 |
| right page, as the model filed it | 77/95 (81%, 72–88%) | 112/130 (86%, 79–91%) |
| the same without chunks 1418 and 1978, by key | 66/79 (84%) | 81/87 (93%, 86–97%) |
| right filings kept by the check | 69/77 | 81/112 |
| wrong filings rejected by the check | 9/18 | 13/18 |
| **kept records that are right** | 69/78 (88%, 80–94%) | **81/86 (94%, 87–97%)**: 36/38 second gen, 45/48 first gen |
| expected items published | 43/84 (51%) | 47/84 (56%, 45–66%) |
| items published if the check is removed | 45/84 | 60/84 (71%, 61–80%) |
| codes: entry / page, of 15 | 14 / 11 | 11 / 11 |

- **Filing improved, and the result is just under the 95% target.** Most intervals overlap the old ones, and the hints were chosen after
  seeing these chunks, so the gain is flattered. Only the holdout can confirm it.
- **The job check is now the largest loss.** It rejects 31 right filings, and 13 expected items with them. 16 of the 31 are on subjects
  only the new hints connect to the page (10 stereo, 2 alignment, 2 lug nut, 2 caliper), and 8 are trouble code records. The `job` claim
  shows the verifier the title alone, so it has never seen those hints. That this causes the rejections is likely, not tested.
- **The model never answers "none of these" now.** The 4 roof rattle records, rightly unfiled before, went to the door and window page;
  the check rejected all 4.
- **More records, partly repetition.** Chunk 1418 gave 19 records (5 before) and 1978 gave 24 (11), including one pair and one triple of
  near-copies. Two copies of the pair publish.
- **Counted by hand from titles and summaries.** Three records of chunk 1978 differ from the scorer: a headlight repair under lighting
  counts as right, and two records (injector sourcing, misfire codes) under the fuel pump as wrong. The scorer alone gives 113/130 and 80/86.
- **Published outcomes read against the cited posts** (17 records, all marked `worked`; long posts were read in part,
  except where the ending decided the outcome). Two claims of success are unsupported: the charged-battery start seen in every run, and new plugs and wires "for
  reliability" on a truck that later failed a smog test for P0300 (published twice). One wrong detail: a fuel tank said to be replaced was
  cleaned. The other published records were not read against the source.
- Cost: 45 + 260 calls, 24.5 + 23.7 GPU minutes (about 36 expected; there are more records). 0 of 324 decoys accepted, no `qa` violation in
  either layout.

## Page scope shown to the verifier (2027-01-02)

The `job` claim now reaches the verifier with the page's aliases and `covers` subjects beside its title, and `prompts/verify.md` says each
of them counts as named by the title. The scope is added as the claim is sent and is not stored. Only the 130 `job` claims of the run above
were judged again, on a copy; the records and every other verdict are the same.

| | title alone | with the scope |
|---|---|---|
| right filings kept | 81/112 | 103/112 |
| wrong filings rejected | 13/18 | 9/18 |
| **kept records that are right** | 81/86 (94%, 87–97%) | **103/112 (92%, 85–96%)**: 53/55 second gen, 50/57 first gen |
| the same without chunks 1418 and 1978 | 65/67 (97%) | 75/77 (97%, 91–99%) |
| expected items published | 47/84 (56%) | 60/84 (71%, 61–80%) |
| codes: entry / page, of 15 | 11 / 11 | 11 / 13 |

- **The missing scope was the main cause of the lost filings.** 25 of the 31 right filings rejected before are kept, and 3 kept before are
  now rejected. 60 items is what the run publishes with the check removed, so the check no longer costs an expected item.
- **It also lets more wrong filings through, and the result is still short of 95%.** 4 wrong filings rejected before are now kept: two
  about injectors under the fuel pump, two about a headliner under the trim guide. 6 of the 9 kept wrong records come from chunk 1978 alone.
- 9 right filings are still rejected, 4 of them trouble code records.
- **The 7 newly published outcomes were read against their cited posts.** 6 are supported. One is not: lights that seized and were
  returned are marked `worked`, which was true of the lights bought instead. With the two claims found above, three unsupported
  successes publish. The other newly published records were not read against the source.
- The hints were chosen after seeing these chunks, so the numbers lean in their favour. More tuning here would only flatter them further.
- Reviewers see the title without the scope.
- Cost: 260 calls and 7.1 GPU minutes. 0 of 260 new decoys were accepted, and `qa` found no violation in either layout.

## Limits

- One reader wrote the answers and knows the model's habits. A second reader has not checked them.
- One chunk per thread cannot test guides split over several chunks or a dispute between threads.
- The irrelevant controls are chunks the v1 model called irrelevant, and the strata come from mechanical signals.
- The development chunks were picked for difficulty. Do not extrapolate their rates.
- The guarded arm predates Task 16's prompt and retry changes. A second guarded run on today's code therefore measures those
  changes and run-to-run variation together.
- The December arms were never judged on the `job` claim, so their counts are not what today's code would publish.

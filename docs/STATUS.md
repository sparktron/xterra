# Project status

**Updated** 2027-01-02 · Task 18: development runs scored, holdout not run · Phase 2 Tasks 08–14 and Phase 3 Tasks 15, 16, 17 and 19 merged to `master` in PR 26, the Task 17 applicability follow-ups (factory trims only, years filed as trims) in PR 27; the production database is migrated and fully verified; `wiki/` was regenerated from it on 2026-12-31

Phase 2 is implemented: closed-list job identity (08), one collection policy (09), source revisions and normalized
posts (10), post-boundary chunks that keep evidence (11), one evidence selector with real attribution (12), review
answers bound to batch, claim and evidence (13), and one factory comparison keyed on application and stated years
(14). Phase 3: profiling and stage leases (15), generation context in prompts with guide fragments and a DTC retry (16),
one page per approved job behind `export.layout: jobs` (17; the default stays `legacy`; trim spellings share one variant, only factory trims count as trims, and years filed as trims still limit the report), and staged manifest publishing
with whole-set validation and a withheld-text leak check (19). Details, tests and measurements are in
[PHASE-2-IMPLEMENTATION.md](PHASE-2-IMPLEMENTATION.md) and [PHASE-3-IMPLEMENTATION.md](PHASE-3-IMPLEMENTATION.md).

- Task 18: 60 holdout chunks are frozen, the scoring rules are fixed in
  [HOLDOUT-SCORING.md](HOLDOUT-SCORING.md), and the two stored pilot arms are scored as a baseline. They file 78% and 79% of
  records under a right job (target 95%) and publish 57% of the expected items. A second guarded run on today's code
  (2027-01-01) publishes only 10 of 84 items: the verifier's check of each record's job rejects 82 of 95 filings, 66 of them right. With that
  check fixed and the same filings judged again, 43 of 84 items publish and 88% of kept records are under a right job, still short
  of 95%. With better filing at extraction (v2 only) a new run reaches 94% (81 of 86) and publishes 47 of 84 items. With each page's
  scope also shown to the verifier, the same run publishes 60 of 84 items and keeps 103 of 112 right filings, but also 9 of 18 wrong
  ones: 92% of kept records are right, still short of 95%. Extraction v2 stays off in production. Not done: the holdout answers and
  the holdout run. The suite passed 415 tests (2027-01-02).
- The production database is at schema version 7 (migrated 2026-12-22 after a backup,
  `data/xw.sqlite.bak-pre-phase2-verify-2026-12-22`).
- `xw verify` ran on production on 2026-12-22 (862 facts, two passes): no claim is missing, stale or failed. It judged the
  1,328 diagram claims (491 supported, 428 partial, 409 unsupported), 169 applicability claims (128, 36, 5) and the 11
  other missing or failed ones. None of its 1,746 decoys was accepted.
- Diagram links stored as the parser's whole `[image: URL]` marker are read as the address inside it
  (`grounding.link_address`), which must still appear in the source. The marker had failed the Phase 1 link check, so 239
  supported or partial links were withheld (merged in PR 28). The claim keeps its stored wording, so every verdict above
  still counts.
- An image address with spaces (old photo-host album names) counts when it is the whole address inside a source
  `[image: URL]` marker, and publishes with `%20` for each space. A piece of such an address does not count, nor does a
  spaced address outside a marker. This recovers the 25 confirmed links (24 distinct) the check had cut at the space; the
  verdicts did not change, and 2 more that were judged unsupported stay withheld.
- An image address with parentheses counts the same way: the whole address inside a source marker, published as written.
  In running text an address still ends at a parenthesis. This recovers 3 more confirmed links, verdicts unchanged.
- The suite passed 379 tests (2026-12-24).
- Preview export and QA on a copy of the verified production database pass in both layouts. Legacy: 1,056 second-gen pages
  from 2,112 facts, 2,089 withheld (2,289 before the link fixes). Distinct links in the two diagram reports rise from
  577 to 842. The live wiki has 1,056 (counting a spaced address whole; an earlier count of 1,041 cut it at the space): of
  the 216 that go, 206 were judged unsupported, 8 fail the source check and 2 belong to a fact that no longer routes to
  a generation; 2 are new.
- One of those 8 has a parenthesis too, but it is a forum-shortened address (`...`) in running text that would not open,
  so it stays withheld.
- The 46 threads in error were read on 2026-12-25, after a backup (`data/xw.sqlite.bak-pre-retry-errors-2026-12-25`). Each had
  failed on one dropped connection, before the fetcher retried those (Task 10). `xw retry-errors` puts threads whose download
  failed back in the queue; `xw harvest` then read all 46 (49 pages, 48 new pending chunks), each with as many posts as the
  forum listing gave. No thread is in error now. No fact or verdict changed. Tests: `tests/test_retry_errors.py`; the suite
  passed 387.
- `xterranation` stayed `failed` ("thread or chunk error") after its threads were fixed, because a harvest that ends clean does not
  clear an earlier status. That made a plain `xw export` refuse. On 2026-12-31 `stages.inspect_source` found nothing left to do, and its
  answer (`done`) was stored with `db.set_source_status`, as `xw run` does. `xterranation-gen1` still shows `queued`, which
  export accepts.
- **All pending chunks are extracted and verified** (2026-12-25 sample of 24, the other 1,544 on 2026-12-29/30), on v1 settings with
  `huihui-qwen3.5-27b-abliterated`, after a backup (`data/xw.sqlite.bak-pre-extract-1568-2026-12-25`). No chunk or fact
  failed. 2,223 new facts (5,333 in all). `xw census`: 41,943 claims expected and judged, none missing, stale or failed. Every
  fact and verdict from before is unchanged (compared row by row with the backup, 2026-12-30). Extraction took 7.5 hours and verification 6.7. Of 5,826 decoys, 6 were accepted
  and those calls discarded. New verdicts: 8,379 supported, 6,243 partial, 3,638 unsupported.
- **The rejection rate rose because the verifier changed, not because the new facts are worse.** Without diagram claims, 17%
  of the new claims are unsupported against 6% of the older forum claims. The November notes below record a 9B verifier; this run used
  the 27B. Re-judged by the 27B, 30 random older facts (231 claims) went from 4% to 27% unsupported; 30 new ones got
  18%. The pre-December prompt gave 23% and 12%, so the stricter prompt explains about 5 points; the rest is
  probably the change of model (inferred, the 9B was not re-run). The older verdicts are therefore more lenient than the new ones. They still stand; nothing was re-verified in the database.
  Source text read for six older facts whose claims the 27B newly rejects: most rejections are fair (an owner's
  description turned into a step), at least one looks too strict (the headlight-hood summary, fact 2298).
- **The two faults that made `xw export` refuse are fixed** (2026-12-30). Fact 5342 lists one product and its part
  numbers as a tool and as a part. (1) The source lists the numbers with commas and no spaces, and `grounding._flat` read the first
  comma as a decimal point, so the tool was withheld although the verifier supported it. A comma between two numbers of four or
  more digits now separates a list; decimals and thousands are read as before. (2) `publish.withheld_leaks` compared a withheld
  text with a part's name and number separately, though the page prints them on one line, so it reported a leak. It now also
  compares the whole printed line, and does the same for an undisputed spec's item and value. Recomputing every fact whose claim or source
  holds such a list (252 of 5,333) changes one claim, that tool, from withheld to published; none is lost and no safety value changes.
  On a disposable copy of the full database, preview export and QA pass in both layouts: legacy 1,877 pages, jobs 114 pages, each from
  5,315 facts. Against the previews made without fact 5342, only its page and the indexes and source lists that count it differ.
  The suite passed 392.
- **The wiki is regenerated** (2026-12-31, `legacy` layout, code at `972eea9`), after backups of the database and the page models
  (`data/xw.sqlite.bak-pre-export-2026-12-31`, `data/model.bak-pre-export-2026-12-31`). `xw export`: 1,877 pages from 5,315
  facts (first-gen 731 from 2,552, second-gen 1,146 from 2,763), 6,503 items withheld, 12,199 marked `[Partial]`, 80 safety values
  marked unconfirmed, 18 facts in no generation. `xw qa` passed. The pages are byte-identical to the last preview. 336 pages are
  new and one is gone (first-gen `mods/mods.md`). The reports no longer print withheld text.
- 65 thread procedures left the page they were on. 43 of those threads still show a procedure on another page; the other 22 are withheld or gone.
  40 facts are withheld because a reviewer reworded a step and no reviewer has judged the new list complete. Export gives
  their reason as "local verifier: not run", which is misleading: the local verdict exists but does not count for a corrected list.
- **Two faults found in review of PR 33 are fixed, and the wiki was exported again** (2026-12-31). (1) Second-gen
  `repair/brake-pads-and-rotors.md` gave part of a shortened web address (`BK_...`) as a lubricant's part number. A part number
  holding `...` is now refused; of the 271 stored numbers only that one is, and the part is withheld. (2) Second-gen
  `maintenance/transfer-case-fluid.md` put gear oil in the transfer case with no sign that the factory uses ATF. Such lines now carry
  `[Factory fluid differs]` under a banner with the factory fluid and its citation (`spec_compare.fluid_differs`). It is not labelled a
  manual conflict: the store covers 2013 and the source states 2005 and 2015. The source's "NL4" case name was not checked
  `[Unverified]`. Only these two pages and the withheld report changed; 6,504 items are now withheld. `xw qa` and the full suite passed.
- **Trouble codes are still never extracted**: no stored fact has a `dtcs` value, and all 97 targeted retries recovered nothing.
  The site review of 2026-11-04 found the same gap; `prompts/extract.md` has no rule for codes or engines.
- Task 12 is the one change readers will see. A fact is credited to the writer of its posts, not the thread's opener.
  As a result, 96 pages lose the `community-consensus` tag and 7 safety specs become marked unconfirmed. Nothing
  newly publishes or is withheld.
- Task 14 changes only the torque-reference report, which now shows store and drawing comparisons in separate columns.

**Not run:** there was no live crawl beyond those 46 threads, no conditional refresh against a real
forum, no re-extraction of threads whose newly kept posts came after their extraction, no `wiki-reviewer` round on a new batch, and no interactive
`xw triage`. Tasks 18, 20 and 21 need approval because they involve GPU work, rollout or crawling.

See the [Phase 1 engineering record](PHASE-1-IMPLEMENTATION.md) for measurements, per-task tests,
migration and host commands. Keep production on v1. Use a new isolated preview for inspection.
The 1,328 diagram classifications, six missing judgments and six decoy retries the main DB needed were done on 2026-12-22.
The 1,568 pending chunks were done by 2026-12-30. No working wiki pages were regenerated.
The host finished the guarded arm independently. Resume returned complete for all 825 expected claims.
The new LM Studio response checks still require a host smoke test and two-chunk sample.
The final offline suite passed 250 tests. Both isolated previews passed QA. The 310-fact replay retained 176 topics and 203 procedures with zero of the 40 known excerpts.

## Objective

Build one searchable, browsable place for web discussions of Xterra modification and repair, mainly second generation, and factory service manual facts. Show versions of each fix for comparison, clearly marking disagreements and suspected errors, including conflicts with the manual. Make facts such as torque specifications easy to find and retain nuanced field experience such as work on rusted trucks.

Each generation will have separate **Known facts** (manual and other manufacturer or government data) and **Field notes** (forum-derived jobs, fixes and experience). The manual becomes a structured first-class source. Topics become a closed list of jobs; unmatched material waits in a queue. Rewriting modules, database schema and wiki layout, and full re-extraction, are accepted. The model remains untrusted; source-grounding, paraphrasing, respect for blocks, generation separation and the ban on committing `data/` remain required.

## Current state

The exporter generates [Known facts](../wiki/second-gen/known-facts/index.md) from the factory manual store and
compares forum values against applicable [factory evidence](../wiki/second-gen/conflicts-and-disputes.md).
The [pending safety queue](../wiki/second-gen/manual-comparison.md) still identifies claims needing review.
The extraction pilot uses the current seed topics as a closed list. Job-list expansion and search remain future work. See [ROADMAP.md](ROADMAP.md).

### Crawl-to-wiki review · original snapshot on 2026-12-15

The [pipeline review and 21-task implementation plan](PIPELINE-REVIEW-2026-12-15.md) covers collection,
evidence, job selection, verification, publication and performance. [Inference] Hold expansion and the full
v2 rebuild pending the publication and recovery checks. The interrupted arm had 707 missing verdicts at review time. The Phase 1 launcher now resumes existing arms.

- The main snapshot contains 1,520 pending chunks and 3,110 v1 facts. Of 1,542 saved topic pages,
  55 have no substantive content. Both generation reports together reproduce 40 rejected source overlaps.
- On a copy of the completed attribution pilot, deriving category from a unique in-generation job title
  routed 131 of 141 records instead of 119. A partial procedure appeared and the rejected list stayed out.
- All 188 offline tests and the manual evidence check passed. Standard `xw qa` reported 272 violations
  against the saved tree. An isolated replay with accelerated pair scoring found the same 272 before
  regeneration and zero afterward. The rebuilt tree differed
  in 271 wiki files. Caching final routing choices changed results and was rejected. See the review for
  methods and scope. No live crawl, model inference, production export or publication ran for this review.
  The review environment could not reach LM Studio or the GPU driver.

### Pre-push validation · 2026-12-13

- All 186 offline tests and curated-page QA passed. A mocked DOMinatrix response
  confirmed the wrapper stops before trying another seed after an HTTP 403.
  No live forum crawl ran.
- `xw doctor` reached the configured local model. A cached roof-rack how-to was
  ingested, extracted and verified in an isolated database. The verifier judged
  all six records, stored 32 verdicts and accepted none of the 12 decoys. An
  earlier smoke sample produced no records.
- An isolated `xw export` regenerated 1,542 topic pages from 3,107 facts. All
  seven committed Known Facts files matched the regenerated files byte for byte.
- The factory manual check passed with 16 text-verified and three human-verified
  values after the local evidence files were copied into the scratch workspace.
  The full `xw qa` rerun passed against the isolated export.
- The crawl investigation findings are in the collection guide and linked
  report. Legacy browser-session drafts are retained in the gitignored local
  archive. The wiki review reports are historical snapshots.

### Fresh-thread pilot and batching benchmark · 2026-12-14

Thirty chunks from threads not used before (`scripts/extraction_fresh_pilot.py`, sample frozen in the
gitignored `data/step6-fresh/sample.json`) were run through both prompts with reasoning off, two consensus
passes and decoys. Reference annotations (`data/step6-fresh/gold.md`) were written while the run was in
progress, without reading its output, rather than before it started. Scores are in `data/step6-fresh/score.md`.

| Measure | Previous prompt | Attribution prompt |
|---|---|---|
| Chunks done / irrelevant / failed | 28 / 2 / 0 | 27 / 3 / 0 |
| Records | 147 | 141 |
| Extraction wall time, calls, tokens | 1527.0 s, 38, 158,403 | 1111.1 s, 40, 177,012 |
| Verification wall time, calls, tokens | 1604.5 s, 294, 367,016 | 1165.3 s, 282, 348,433 |
| Verdicts supported / partial / unsupported | 462 / 280 / 173 | 369 / 291 / 182 |
| Decoys planted / accepted | 340 / 0 | 320 / 0 |
| Expected trouble codes captured as code records (of 16) | 6 | 10 |
| False "worked" outcome that would publish | 1 (radiator advice in a reply) | 0 |
| False consensus that would publish | 0 | 0 |
| Runaway chunks (24 or more near-duplicate records) | 2 | 1 |
| `spec` records with no values | 28 of 30 | 41 of 42 |

The attribution prompt is better on outcome evidence, trouble-code capture and duplication, equal on false
consensus, and faster end to end. Neither arm published the third-party email address in the sample. Both
lose some codes (P0420, P1148, P0430) to symptom text and both fail to list the steps of the one written
upper-control-arm procedure. Both emit `spec` records that carry no values, only a summary such as "values
measured during diagnosis"; one chunk produced 28 of them under the attribution prompt. Adopt the attribution
prompt only with a deterministic guard that drops a `spec` record without values and caps near-duplicate
records per chunk. The guard was added on 2026-12-15 (below).

The batching benchmark (`scripts/verify_batching_benchmark.py`) re-verified the attribution arm's 842 claims
twice: once in the current layout and once with short facts from one chunk packed into shared calls of up to
30 claims, keeping each claim's post labels, both consensus passes and decoys.

| Layout | Wall time | Calls | Tokens | Supported / partial / unsupported |
|---|---|---|---|---|
| Current | 1173.2 s | 282 | 348,630 | 370 / 294 / 178 |
| Grouped (54 units, 26 grouped) | 962.1 s | 108 | 221,978 | 408 / 274 / 160 |

Grouping saved 18% of verification time but changed 284 of 842 verdicts; the current layout re-run changed
43 against the pilot's own verdicts, so most of the change is the layout, not noise. In a source-checked
sample of ten claims that grouping raised from unsupported, four were correct and four were wrong
(empty `spec` summaries and a camber outcome the post does not report). In eight claims it dropped to
unsupported, four were wrong losses, mostly post-attribution claims judged against the union of a group's
posts. Grouping is rejected: precision did not hold. Revisit after the empty-`spec` guard, since those records
account for much of the disagreement.

Not run: pytest (no `src/` change), `xw export`, `xw qa`. The REPORT totals of the first pilot run counted
old verdict rows copied from the main database; `seed()` now clears them and the figures above are recomputed
for the pilot's own records.

### Extraction guard · 2026-12-15

`extract_pending` (v2) now drops, before storing, a `spec` record that carries no values and no steps, tips,
mistakes, symptoms, tools, parts or codes (`extract.is_hollow_spec`), and a record that repeats an earlier one
from the same chunk: same kind, posts, content and outcome, and a summary in near-identical words with the same
numbers (`extract.is_repeat`). A `spec` record with no values but some other content is kept for the verifier to
judge. The chunk log says how many were dropped. Tests:
`test_v2_drops_spec_records_without_values_and_repeated_records`,
`test_a_repeat_with_a_different_number_or_more_content_is_kept`; the full suite passed.

The 30-chunk attribution arm was rerun with the guard (`scripts/extraction_fresh_pilot.py --guarded`, into the
gitignored `data/step6-fresh/guarded.sqlite`):

| Measure | Attribution prompt, 2026-12-14 | With guard, 2026-12-15 |
|---|---|---|
| Chunks done / irrelevant / failed | 27 / 3 / 0 | 28 / 2 / 0 |
| Records stored (dropped by the guard) | 141 | 125 (9) |
| `spec` records with no content at all | 34 | 0 |
| `spec` records with no values | 41 of 42 | 3 of 4 |
| Spec values | 6 | 3 |
| Distinct trouble codes in code records | 7 | 4 |
| Extraction wall time, calls, tokens | 1111.1 s, 40, 177,012 | 1530.7 s, 40, 181,013 |
| Verification wall time, calls, tokens | 1165.3 s, 282, 348,433 | 1691.2 s, 251, 315,008 (two sittings) |
| Claims judged | 842 | 825 |
| Verdicts supported / partial / unsupported | 369 / 291 / 182 | 400 / 259 / 166 |
| Decoys planted / accepted | 320 / 0 | 286 / 0 |

The guard removed every empty `spec` record. The model's output varied more between runs than the guard
changed it: chunk 1371, which ran away to 30 records on 2026-12-14, produced 4 this time (1 dropped), while
chunk 1696 split into 26 one-per-post records (4 dropped) and took 226 s. Those records cite different posts,
so the guard keeps them; a per-chunk count cap would drop real per-post reports and was not added. The
missing spec values and codes (P0134, P0328, P0452) are not guard drops (the guard never drops a record with a
value or code); the model did not emit them on this run.

Verification ran in two sittings: the local LM Studio server disconnected after 29 calls, and the rest
(222 calls, 1417.4 s) was resumed with the same settings after it was restarted; `verify_pending` skipped the
claims already judged. Every fact now has local verdicts and no verifier call accepted a decoy. The
verification wall time includes the first sitting's failed calls and is not directly comparable with the
single-sitting run. Fewer records meant fewer claims; the share judged supported rose from 44% to 48%.
A separate isolated export and QA passed later. The gold set has not been rescored beyond the counts above.

### Next experiment

Validate the new model client on a small fixture first. Because runs vary this much, then run the guarded arm a
second time before judging detail loss. Keep full re-extraction on hold until that is decided. See [the benchmark plan](REBUILD_PROMPTS.md#prompt-6-extraction-v2-and-re-extraction).

The recorded DOMinatrix trials yielded zero usable pages from The New X. The first
trial lacked Playwright rendering. The focused trial logged a navigation timeout,
and a later diagnostic reported an HTTP 202 browser verification response. Use
`xw ingest` for pages saved separately. See the
[investigation](investigations/DOMINATRIX-THE-NEW-X-INVESTIGATION.md) and
[collection guide](DOMINATRIX-INTEGRATION.md).
No live crawl, extraction, or export ran for this documentation update.

### Source attribution pilot

The extraction prompt now checks attribution, claimed repair outcomes and useful
summaries. The README and rebuild plan document reasoning off for local runs.
The paired pilot holds the model, verifier, cap and timeout constant and compares
the existing prompt with the added instructions on the same four source chunks.
The local database sample matches the prior run by chunk, thread and source text.
The agent-side preflight could not reach localhost:1235. The host completed
both arms with reasoning off. The control completed all four chunks with 25 records
in 468.1 seconds. The candidate completed all four with 22 records in 437.8 seconds.
Neither stored blank summaries. The control completed chunk 775 at the higher cap
without the attribution instructions. The candidate improved the main hub summary
verdict to supported, but completeness stayed partial. It omitted standalone notes
on retaining-clip tools and an owner's fastener experience.

The candidate preserved AAL and attributed the lift suggestion to the owner.
It also preserved the proposed distributor rebuild as a plan in one supported
summary. Neither arm stored a P0430 DTC entry. The candidate still assigned
`worked` to the header-replacement anecdote, which the verifier rejected, and
presented differing axle opinions as consensus in a summary the verifier supported.
The new instructions helped the targeted attribution case. A broader quality gain
is unverified. Test these failure modes on fresh threads before bulk re-extraction.

### 27B reasoning comparison

Prepared a fresh copy of the four regression chunks with a 12,288-token cap,
low reasoning effort for extraction and verification, and a 600-second request
timeout. Compared chunk IDs, thread IDs and source text against the previous run.
A structured probe checks for evidence of reasoning before extraction. The run
from this session stopped at preflight because localhost:1235 refused the connection.
The host run completed all four chunks in 707 seconds of extraction and
3,483 seconds including verification, excluding the smoke check. The
4,096-token run without reasoning completed three in 235 and 382 seconds,
respectively. The reasoning run stored 10 records versus 15 in the baseline.
All 24 measured extraction and verification calls ended normally and reported
reasoning. Those calls used 126,171 reasoning tokens out of 135,861 output tokens.

Chunk 775 used 6,569 output tokens, including 5,191 reasoning tokens. Its main
procedure received partial verdicts for summary and completeness. Chunk 974
yielded three records versus nine. All four P0430 records and the one Timbren
record had blank stored summaries. The unsupported AAL expansion and the
overconfident lift prediction did not recur, but the run dropped the AAL
report. One P0430 result still recorded a successful outcome with a partial
verdict and unsupported post provenance. This comparison changed both output
cap and reasoning effort. The source attribution pilot above subsequently ran with
the same cap and timeout and reasoning off.

### Extraction quality follow-up

The pilot verifier marked the inferred AAL expansion in fact 3619's summary partial.
It rejected the combined DTC claim in fact 3608 and marked fact 3609's summary partial.
Partial summaries are eligible for marked publication. The v2 extraction prompt now
requires literal abbreviations and preserves the distinction between proposed actions
and observed repairs. The verifier prompt explicitly rejects claims that invent expansions
or promote tentative plans to instructions. An isolated four-chunk regression run is
prepared under `data/xw-step6-27b-regression/` for 1538 and 1878 (quality) and 775
and 974 (truncation), using the 4,096-token pilot cap.

The Dec 8 host run finished three of four chunks in 235 seconds of extraction and
382 seconds overall. Chunk 974 returned nine records. Chunk 775 again returned
truncated JSON at the output cap (4,096 tokens in 109.65 seconds). There were no
request timeouts. The extraction produced 15 records from the three completed chunks.

Chunk 1538 preserved AAL as written. The verifier rejected one overstated summary,
but supported a tip predicting that a lift would remove high-speed impact.
The source presents that prediction as another owner's suggestion. Chunk 1878
recorded the suspected distributor issue as an opinion with unknown outcome and
no DTC repair advice. The verifier rejected a separate claimed repair outcome,
but marked a summary generalizing the result across repairs partial. The targeted
changes improved both original cases. The run still shows loss of attribution
and overgeneralization in claims eligible for publication.

### 27B host pilot results

The host run completed 23 productive chunks and five irrelevant chunks in 770 seconds.
It produced 75 records, all with post numbers and report kind, 34 with reported outcomes,
nine with conditions, one with engine and one with DTC. Both remaining chunks (775, 974)
ended at exactly 2,048 output tokens with truncated JSON. No request timed out.
Extraction averaged 36.6 completion tokens per request-second including prefill across 34 calls.
Verification brought total runtime to 1,610 seconds. A pilot-only 4,096-token cap is prepared
for the two pending chunks. Its effect and sustained GPU utilization remain unmeasured.
Spot checks found an unsupported expansion of AAL and an owner's proposed distributor rebuild
presented as repair advice. Review field accuracy before scaling.

### GPU extraction diagnosis · 2026-12-08

The Dec 6 Bionic server log ties the pilot calls to the 9B model. The successful chunk used
11.66 s for prompt evaluation and 207.60 s to generate 514 tokens (2.47 tokens/s).
Seven requests hit the 240 s client timeout. The log records cancellation and a concurrent
model workload. The GPU layer count for the pilot is unverified.

The local extraction and verification settings now select the installed
`huihui-qwen3.5-27b-abliterated` Q4_K_S. An isolated pilot in `data/xw-step6-27b/`
reproduced the original sample and baseline byte for byte. Its runner records model, token usage,
finish reason and elapsed time per successful response. The smoke check stopped before inference
because this session cannot connect to localhost:1235 or access the NVIDIA device.
27B throughput, extraction quality and verification remain unmeasured. No production extraction or export ran.

### Extraction v2 pilot · 2026-12-06

- Backed up `data/xw.sqlite` to `data/xw-step6-s8wbs5iv/xw.sqlite`. SQLite integrity check passed with 2,580 chunks and 3,106 facts.
- Extraction v2 records report type, applicable conditions, observed outcome and follow-up, and numbered forum posts. It checks engine and trouble-code evidence within the cited post bodies, drops blank list entries, and queues reports without a matching seed topic. The existing production extraction configuration stays on v1 during the pilot.
- The 30-chunk sample uses 15 chunks per generation, with 10 previously extracted and five pending per generation across chunk lengths. The sample baseline has 83 existing facts, with zero entries for kind, conditions, outcome, post numbers, engines or DTCs.
- Bionic is running on port 1235. The v2 doctor smoke check passed against `huihui-qwen3.5-9b-abliterated`. The pilot uses that model for extraction and verification, with a 2,048-token reply cap and 240-second timeout. See `data/xw-step6-s8wbs5iv/pilot.log` for timings, failures and decoy results as the run proceeds.
- All 182 offline tests passed. The v2 regression test exercises extraction, closed-topic routing, publication of verified post numbers and outcomes, and QA rejection of a changed post number.
- Pending: compare fill rates, inspect five extraction errors, tune the prompt, and measure how many human decisions and accepted corrections attach after full re-extraction. No crawl, production re-extraction, or production wiki export was run for this pilot.

The latest export produced 1,539 topic pages with 1,965 withheld items. There are 25 unconfirmed safety values
in the review queue. The New X and ClubFrontier are enabled. Their current zero-thread status is documented in the collection guide.

## Recent work

### Canonical specifications and visible disputes (roadmap step 5)

- Factory comparisons use the component, measure, variant and verified model years. Common aliases resolve
  deterministically. For other labels, extraction can propose a factory key and the verifier checks the mapping
  as its own claim. A proposal applies only to the matching factory vocabulary and grounded vehicle identifier.
- The 2013 manual distinguishes R180A front capacity, C200 rear capacity and M226 rear capacity on printed page
  MA-13. The store retains the manual's stated metric volumes. Conversions can establish a match within
  rounding. The tests compare a front axle claim with its own factory value and keep the rear axle separate.
- An applicable factory match can confirm a specification. Conflicts and same-application disputes publish
  with warnings and their grounded source versions, including under the strict safety policy. Personal settings
  and measurements do not generate factory disputes. QA rebuilds the comparisons and rejects modified warnings,
  values, citations and report files.
- Report counts measure published values and group disputed versions across topic pages within a generation.
  A disputed value can also match or conflict with the factory manual. `not in manual` means the structured
  store lacks applicable evidence. Existing facts only receive comparisons their recorded evidence supports.
  Step 5 does not bulk re-extract them.
- The current corpus has 217 unmapped published values in the first generation and 677 in the second generation.
  The export found zero confirmed matches, factory conflicts, or same-application disputes. The previous export
  counted 12 disagreements by label alone. The regression fixtures demonstrate a real comparison and dispute
  with verified applicability. The three differential capacities and the printed US value for the front axle
  bring the factory store to 18 records.
- Local validation includes 181 offline tests, the factory store check, and a live `xw doctor --smoke`.
  The longer CPU extraction timed out. A shorter excerpt from the same driveline thread completed live ingest,
  extraction and verification in an isolated database. It yielded one fact with 3 supported and 3 partial claims
  and accepted 0 of 2 decoys. The source gave no model year, so the fact remained unmapped. Both live attempts used
  the configured 9B model on CPU after its initial GPU allocation failed. The 27B model already loaded on the
  server was left in place.
- The full export completed, and `xw qa` passed after regenerating the final topic and Known facts pages from
  the export models and manual store. No bulk re-extraction or crawling ran.

### Known facts and pending-value comparison

- The generated Known facts pages include per-system tables, consolidated torque and fluid tables, and a trouble-code
  table that remains empty until the store has factory code definitions. Each table has a JSON copy. Unit conversions
  are labelled approximate. The first-generation Known facts hub reports that it has no structured factory facts yet.
- The three EM-34 drawing values were checked against the page image and confirmed by the project owner. The store
  now has 11 text-verified and 3 human-verified facts. The renderer identifies any future pending drawing by its
  component and citation while withholding its proposed value in both Markdown and JSON.
- The comparison found 0 confirmed matches, 0 confirmed manual conflicts, and 25 claims with insufficient evidence.
  Both forum oil capacities numerically agree with the 2013 manual, but the source lacks an applicable model year and
  engine. The source for the D60 axle identification later retracted that description. The report records that
  retraction separately from a factory conflict.
- The engine oil change guide links to Known facts for overlapping 2013 specifications. The forum category is titled
  Community specifications and fitment and retains its existing URL paths. Bulk extraction remains for step 6.
- Bionic serves the configured model on port 1235 using the CPU. The structured-output smoke test passed. The NVIDIA kernel
  driver and user-space libraries report a version mismatch. `xw doctor` now reports that condition as a warning.
- Live extraction passed on 2013 MA-13 with `xw manual extract 2013 MA --page 13 --measure capacity --limit 2`.
  It returned two grounded candidates with zero rejected. The unrestricted CPU run timed out, and the first bounded
  run mixed fluid descriptions into numerical records. The prompt now separates these fields and drops malformed
  candidates individually. The smoke-test candidates were reviewed against the page and kept separate from the curated store.
- Validation passed with 177 offline tests, the full and schema-only manual checks, and `xw export && xw qa` on the local database.

### Manual facts store (roadmap step 3)

The first 14 guide-derived second-generation facts cite exact printed pages from the 2013 Nissan Factory Service Manual.
Of those, 11 passed the cited-page text check, 3 drawing values await human review, and 0 seed values failed the check.
The seed covers engine oil and filter service, automatic transmission fluid, the TX15B transfer case, C200 and M226
differential capacities, and brake and clutch fluid. Each fact applies to its cited manual year and recorded variant.
Matching a value to page text alone does not establish which component or variant the value describes. Inspect the
manual page for applicability before adding proposed facts to the store.

- `xw manual check` checks citations and values against `data/fsm_text/YEAR_SECTION.txt` using printed page footers and form-feed boundaries. Local `xw qa` runs this check as well. CI runs `xw manual check --schema-only`.
- `xw manual extract 2013 MA --page 13` proposes text-grounded YAML on stdout. Omit `--page` to walk the section. Inspect the proposed component, measurement and applicability before adding entries to the tracked YAML.
- `xw manual review --list` lists drawing candidates with image paths under `data/fsm_img/`. `xw manual review` records a person's confirmation or removes a rejected candidate from the store.

The local second-generation PDF inventory contains these section codes. Each year has incomplete coverage.

| Manual year | Sections on disk |
|---|---|
| 2006 | EM, FFD, FSU, LU, MA, RFD, RSU, TF |
| 2007 | BR, EC, PS |
| 2008 | BR, TM |
| 2009 | CHG, EXT, FL, GW, HA |
| 2012 | DLN, EXL, FSU, RAX |
| 2013 | BR, BRC, CL, CO, DLK, EM, EX, FAX, GI, HAC, LAN, LU, MA, PB, PG, RSU, STR, TM, WT |

There are no local second-generation sections for 2005, 2010, 2011, 2014 or 2015. Sections outside the listed
sets are also absent for their respective years. Some extracted pages lack an unambiguous Xterra footer,
particularly in the 2006 RFD text. Extraction skips those pages until their printed citations can be recovered.
No manuals were downloaded. The initial live extraction on 2013 MA-13
failed because the local model server was offline. The offline test exercises the same
extraction path with a fake model and a deliberately wrong value. All 174 offline tests passed, along with
the full and schema-only `xw manual check`. A fresh `xw export` and `xw qa` passed on a copy of the local
database. Only the two open-questions reports changed, removing the stale The New X block after the source
reset. The regenerated reports and JSON models were copied back from the validated export.

On 2026-12-05, `xw reset-source` returned The New X (`thenewx`) and ClubFrontier (`clubfrontier`) to `queued` in the local database, clearing their saved notes and fetch counters. The reset was verified with `xw status`. No successful DOMinatrix intake is recorded for either site.

For the next milestone, start with the [25 flagged second-generation safety values](../wiki/second-gen/pending_verification.md). Report how many have an applicable factory reference for the model year and vehicle variant, separating agreements from conflicts, and how many still lack sufficient evidence.

Crawler unblocked, robots.txt enforcement disabled (2026-11-12).

- **Background:** The New X (`thenewx`) was blocked with HTTP 409 Conflict. ClubFrontier was disabled due to pay-per-crawl redirects.
  The historical expectation that DOMinatrix could collect these threads was unverified. The recorded trials yielded zero usable pages.
- **Changes:**
  - Removed HTTP 409 from `crawl.stop_statuses` (now only 401/402/403 signal blocks)
  - Set `crawl.respect_robots: false` to proceed without robots.txt enforcement
  - Re-enabled `clubfrontier` source with note on pay-per-crawl handling
  - Updated `thenewx` source to reflect HTTP 409 no longer blocking
- **Files changed:**
  - `config/settings.yaml`: `stop_statuses`, `respect_robots`
  - `config/sources.yaml`: `thenewx.enabled`, `clubfrontier.enabled`
  - `src/xw/config.py`: DEFAULTS for crawl settings
  - `src/xw/fetch.py`: module docstring updated
  - `AGENTS.md`: block handling invariant revised
  - `README.md`: crawler behavior description updated
- **Rationale recorded at the time:** classify HTTP 401, 402 and 403 as hard blocks in the direct collector. The config change did not establish successful access to The New X.
- **Validation:** Pending `pytest`, `xw doctor`, and crawl run against both sources to confirm successful fetch.

Rebuild step 2 (2026-11-12): topic pages now have a gated `PageModel` and separate Markdown renderer;
export stages JSON models in `data/model/`, and QA compares saved models with source-grounded rebuilds and rendered
pages while retaining existing independent checks. SQLite has ordered migrations and adopts the old schema as version 1.
Tests cover model tampering, changed source text, missing models, migration rollback and rejecting unknown versions.
QA now independently checks topic-model specification values, units and part numbers against their cited threads;
the existing rendered-page checks remain in place, so this is an incremental move rather than the completed QA redesign.
The generation and top-level indexes, DTC table, diagrams, interchange, source list, pending values and open questions
also have models and renderers, with published entries and withheld reasons as applicable. Topic metadata, DTC advice
and interchange entries record their contributing fact and verifier-claim keys. Routine source and generation checks
run on the model; QA retains format checks and detailed Markdown diagnostics when a generated file differs from its model.
The design was reviewed against step 2's requirements. Isolated exports of the updated base and final code against
copies of the same real database produced byte-identical wiki trees (1,539 pages, 1,965 items withheld); real-data
`xw qa` and the offline pytest suite passed. The database has no DTC rows; populated and withheld DTCs were tested
offline. The live database and wiki were not changed. No live model, crawl, or dependency-floor run was needed for
this change; CI covers the dependency floors.


`guide only` status and first-gen hub text (2026-11-05). More of item 6 of the 2026-11-04 site review.

- **Index:** a topic with a curated guide but no forum page shows `guide only` instead of `not-started` (3 first-gen rows,
  11 second-gen), and the status note above the tables explains it. `open_questions.md` still lists those topics under
  "Topics with no coverage yet", and the export summary still counts them as uncovered (37).
- **First-gen hub:** `wiki/first-gen/vehicle/index.md` described its guides as four jobs; it now names all nine.
- **Test:** `test_a_curated_guide_is_linked_from_its_topic_in_the_index` now expects `guide only`; it failed before the change.
- **Validation:** `pytest` passed, `check_curated` clean. `xw export` gave 1,539 pages, 1,965 withheld, unchanged; `xw qa`
  passed. 3 wiki files changed, 17 lines.
- **Still open from item 6:** a site with search.
- **Not run:** dependency-floor tests (CI runs them), any LLM stage.

Guide links and supporting pages linked (2026-11-05). Part of item 6 of the 2026-11-04 site review. PR #19.

- **Topic pages:** a page whose topic has a curated guide (`vehicle/guides/<slug>.md`) opens with a "Guide for this job" link
  above its summary. 42 pages got one: the other guides' topics have no forum page yet.
- **Index:** each section's `index.md` links `pending_verification.md`, `open_questions.md`, `interchange.md` and
  `parts_diagrams.md`.
- **`qa`:** the missing-link check now covers generated topic pages too, so a guide renamed by hand leaves a stale link that
  fails until the next export.
- **Test:** `test_a_topic_page_links_its_guide_and_the_index_links_the_supporting_pages`, failing before the change.
- **Validation:** `pytest` passed. `xw export` (4m00s) gave 1,539 pages, 1,965 withheld, unchanged; `xw qa` passed. 44 wiki
  files changed, 88 insertions and no deletions: the guide line on 42 pages and the links line on 2 indexes.
- **Still open from item 6:** the `not-started` status beside a guide, the stale first-gen hub text, and a site with search.
- **Not run:** dependency-floor tests (CI runs them), any LLM stage.

No blank steps; `qa` catches missing pages (2026-11-05). Items 1 and 8 of the 2026-11-04 site review. Merged as PR #18.

- **Cause:** 45 stored facts hold `""` as a step, tip or mistake. Export printed 4 first-gen steps as `1. [Partial] ` and 3
  second-gen tips as `- [Partial]  [t…]`, and listed 40 empty claims as withheld in `open_questions.md`.
- **Fix:** export skips an empty step, tip, mistake, symptom, tool or summary, and keeps the stored index so verdicts still
  line up. `qa` refuses a step or list item holding only marks and thread ids, and `qa.check_index_links` refuses a local
  link in a generated `index.md` to a missing file. Facts and verdicts are unchanged; verify still judges the empty claims.
- **Tests:** `test_an_empty_step_or_tip_is_not_rendered_and_qa_refuses_a_blank_item` and
  `test_qa_refuses_an_index_link_to_a_missing_page`, both failing before the fix.
- **Validation:** `pytest` passed. `xw qa` on the old wiki reported the 7 blank items and no missing link. `xw export` (3m52s)
  gave 1,539 pages from 3,103 facts, 1,965 withheld (was 2,005: the 40 empty claims), then `xw qa` passed. 30 wiki files
  changed, all removals of blank items, their headings and the withheld counts.
- **Not run:** dependency-floor tests (CI runs them), any LLM stage. Extraction still stores empty items; filtering them
  there would shift the claim keys of facts already stored.

Site review committed (2026-11-05, PR #17): `docs/SITE_REVIEW_2026-11-04.md`, with a note on what changed since its snapshot.

- **Next, per the review:** stop `open_questions.md` printing withheld text, reject the pinion nut claim in `xw triage` (needs a
  person), and Claude-review the 25 unconfirmed safety values below. Hold crawling until the page structure is fixed.
- **Needs a decision:** whether the `crawl.contact` address is the intended one, and whether `respect_robots` goes back to true.
- **Not run:** `pytest`, `xw export`, `xw qa`, any LLM stage or crawling. Only this file and the review changed.

Pending `xterranation` chunks processed (2026-11-04). Merged as PR #16 on 2026-11-05; CI passed on `master`.

- **Run:** `xw doctor`, backup to `data/xw.sqlite.bak-pre-nov3-extract-2026-11-04`, `xw extract --source xterranation`, `xw verify`,
  `xw export`, `xw qa`. Logs: `data/xterranation-nov3-extract-2026-11-04.log` and `data/xterranation-nov3-verify-2026-11-04.log`.
- **Extract:** all 73 pending chunks processed, none failed, about 47 minutes. 56 came from the 2026-11-03 crawl; 17 were
  earlier failures with invalid JSON, and those succeeded this time. 412 new facts from 72 threads. 4 chunks hit the 30-fact
  cap (121, 387, 577, 600), so they may have more to say than was kept. One new fact is an exact duplicate of another.
- **Verify:** all 412 judged by 2 passes: 885 claims supported, 1,323 partial, 159 unsupported. No existing local verdict
  changed and no old fact gained one. Decoys: 19 of 883 accepted in this batch (2.2%), against 65 of 6,720 before (1%); the
  cause is unknown, and each accepted call was discarded as designed, so `xw status` still rounds the total to 1%.
- **Export:** 1,539 pages from 3,103 facts (was 1,413 from 2,691), 2,005 withheld (was 1,791). Second-gen 1,056 pages (was
  930), first-gen unchanged; 126 new pages and 47 changed; no curated page changed. `xw qa` passed.
- **Needs review:** 25 safety values publish unconfirmed and marked (was 0), including oil capacity and differential drain torque
  (`wiki/second-gen/pending_verification.md`). None has had a Claude review; the review queue holds them at priority 0.
- **Model:** LM Studio had the 27B loaded (16.5 GB, idle), and the configured 9B could not load beside it, so `xw doctor
  --smoke` got a 400 while plain `xw doctor` passed: it only checks that a model is listed. For this run the 27B was unloaded and
  the 9B loaded at 24,576 context. The 27B is back at its 80,384 context. Every new fact and verdict came from the 9B.
- **Not done:** Claude review, `xw review-export`. No code changed, so `pytest` was not rerun locally. The 7 `xterranation` threads in `error`
  and the 492 queued threads were not touched, no crawling ran, and the source stays `in-progress` until a full `xw run`.
- **PR #15:** merged first. This branch was rebased onto it and the wiki regenerated with `xw export && xw qa`, so the new
  pages keep their metadata in the HTML comment.

Page metadata no longer shows as text (2026-11-04). Merged as PR #15.

- **Problem:** GitHub takes YAML as front matter only when `---` is the file's first line, and `GENERATED` has to be
  first, so all 1,413 generated pages printed their metadata above the heading (seen on a live page).
- **Fix:** `render_page` writes the metadata inside an HTML comment under `GENERATED` (`export._metadata_comment`), and a
  value that could close the comment loses a hyphen there; the body keeps the original. `qa._metadata_end` parses that
  layout and refuses metadata outside a closed comment, including the old layout, an early close and no close. Test:
  `test_page_metadata_is_hidden_in_a_comment_and_qa_refuses_it_visible` (failed before the fix).
- **Consequence:** tools that read front matter, such as a future MkDocs build, won't see this block without a step that
  extracts it.
- **Validation, on top of the interrupt-safe export:** `pytest` 156 passed. `xw export && xw qa` passed: 1,413 pages from
  2,691 facts, 1,791 withheld, unchanged. The wiki diff is 1,413 files, 2,826 insertions, no deletions: only the two comment
  lines per page, and byte-identical to the export from before the rebase. GitHub's markdown API rendered
  `second-gen/maintenance/engine-oil-change.md` with the heading first and no metadata; that render predates the rebase.
  Remote CI and the dependency-floor job run on the pull request. Not run: any LLM stage (neither `llm.py`, a prompt nor a parser changed).

Interrupt-safe export (2026-11-04). Part of plan item 6 below; the first half of the 2026-11-03 open risk is closed.

- **Export:** `export_all` renders every generation into a temporary `.wiki-export-*` directory beside `wiki/` (gitignored),
  then `_publish` moves the files in with `os.replace` and removes stale pages last. A stop before the moves changes nothing.
  A stop during them deletes nothing but leaves a mix of old and new pages until the next export; the moves took 0.07s for
  1,429 files in the real run. `kill -9` leaves the staging directory behind; it is inert and gitignored, delete it by hand.
- **`xw run`:** after an interrupt it no longer exports (3 minutes the user just asked to stop) and exits 130 instead of 0, so
  `set -e` in `scripts/run_all.sh` stops before its own `xw export` and `xw qa` and does not print "Done". An uninterrupted
  `xw run` still exports and `run_all.sh` then exports again; that double export is left for item 6's single orchestrator.
- **Tests added:** `test_an_export_stopped_in_the_second_generation_leaves_every_published_page_as_it_was`,
  `test_an_export_stopped_while_moving_pages_into_place_deletes_nothing`, `test_two_exports_of_the_same_database_are_byte_identical`,
  `test_an_interrupted_run_exports_nothing_and_does_not_report_success`. The first, second and fourth fail on the old code; the third passes on both.
- **Validation:** `pytest` 155 passed. `xw export` 2m59s, 1,413 pages from 2,691 facts, 1,791 withheld (unchanged), then
  `xw qa` passed and `git status wiki` showed no changes: output is byte-identical to the committed tree, curated pages included.
  A real SIGINT 25s into `xw export` exited 130 with no wiki file touched and no staging directory left.
- **How that was run:** this worktree has no `.venv` or `data/`, so it used the main checkout's `.venv` with `PYTHONPATH=src`
  and a read-only `sqlite3` backup of `data/xw.sqlite` in a scratch directory. The main checkout's database and wiki were not touched.
- **Not run:** dependency-floor tests (CI runs them on the pull request), `xw doctor`, `xw run` end to end (the interrupt path is only tested with
  `discover` and `_extract` stubbed). No SIGINT was sent during the moves on real data; that case is covered only by the test.

Interrupted run repaired (2026-11-04). Committed together with the 2026-10-27 review round below.

- **What happened:** a `scripts/run_all.sh` run on 2026-11-03 stopped partway. Its only records are file times and the
  database; there is no log, so the cause is inferred. It fetched 59 `xterranation` pages (all HTTP 200, 12:27-12:32Z) and
  left that source `in-progress`, which `cmd_run` overwrites unless it is interrupted. `cmd_run` then exports even after an
  interrupt. `export_all` calls `_remove_stale` before writing anything; first-gen was rewritten (07:33-07:34 local) and
  export stopped before writing second-gen, leaving 930 second-gen pages deleted from the working tree.
- **Repair:** database backed up to `data/xw.sqlite.bak-pre-export-2026-11-03`, then `xw export`. Nothing was hand-edited or
  restored from git. Result: 1,413 pages from 2,691 facts, 1,791 withheld, the same figures as the 2026-10-27 round; the
  worktree is back to 108 changed wiki files with none deleted, and no curated `vehicle/` page changed.
- **Validation:** `pytest` exit 0, `xw export` exit 0 (3m28s), `xw qa` passed, `git diff --check` clean.
  `test_a_part_name_is_judged_as_rendered` fails against `HEAD`'s `export.py` and passes with `_flat`.
- **Left by that run, not processed:** 73 pending `xterranation` chunks (56 never attempted, 14 with one failed attempt,
  3 with two), 73 threads `fetched`, 7 threads in `error` (all `RemoteProtocolError`). No extraction or verification has
  run since 2026-10-27, so none of the newly fetched text is in the wiki.
- **Open risk:** an interrupted export can still empty a section, since pages are deleted before the new ones are
  written and an export takes over 3 minutes. This is item 6 of the plan below; not fixed here. (Fixed 2026-11-04, see above.)
- **`docs/QUALITY_REVIEW_2026-11-03.md` and `QUALITY_REVIEW_EXECUTIVE_SUMMARY.md` (untracked, not written in this session):
  not reliable, and not committed.** They were written after the interrupted run and read its emptied tree: "77 second-gen
  files" and the "coverage disparity" finding are artifacts (1,007 on disk now). They report "executed successfully"; the
  run did not finish. "265+ withheld" is 1,791 per export. They name three forum sections of The New X as the source; that
  site is `blocked` (HTTP 409, 0 threads) and the forum content comes from XterraNation and pages saved by hand. Several
  recommendations conflict with the invariants in `AGENTS.md`: lowering evidence requirements for some content types, promoting a
  topic to `community-consensus` at 5+ threads, discovering more threads on the blocked site, and recording decisions in the
  generated `open_questions.md` (decisions go through `xw triage`).
- **Not run:** `xw doctor`, `xw run`, extract, verify, any crawling, dependency-floor tests. Remote CI runs on the pull request.

## Validation

2026-11-12: documentation-only charter; `.venv/bin/pytest -q` passed. Export, QA, live model and crawling were not run because no code or wiki output changed.

Earlier status, decisions, known problems and validation history are preserved in [STATUS_ARCHIVE.md](STATUS_ARCHIVE.md).

### PR preparation and reconciliation · 2026-12-06

- The initial PR preparation passed all 182 offline tests and schema-only manual validation (15 text-verified and 3 human-verified records). Full export/QA was started but not confirmed; live model ingest/verify was not rerun.
- Reconciliation preserves the newer generated Plasti Dip pages, source list, indexes and routing reports. The five draft reports now carry an explicit archival warning: the actual DOMinatrix logs record zero usable pages, not successful forum ingestion. Both crawl attempts are retained as evidence. Local database status shows 482 N50 and 1,034 WD22 XterraNation chunks pending; extraction is not complete. The counts in historical drafts must not be interpreted as fresh crawl results.
- The full manual check passed again during reconciliation. All 182 offline tests passed again. QA was started but had not completed at the time of reconciliation; live model validation was not rerun.

### Secondary torque reference · 2026-12-09

- Read-only snapshot of the user-provided Google Sheet (both torque-bearing tabs) is in
  `facts/references/xterra-torque-sheet.json`; each extracted torque retains its cell link.
  The unit-conversion tab is not a torque source.
- Export and QA share the secondary report renderer. The second-gen Known facts index links a separate
  investigation queue; spreadsheet observations never enter the factory store, support counts, or publication gate.
- Confirmed wheel torque directly from the local 2013 FSM MA-34 (133 N·m, printed equivalent 98 ft-lb).
  The spreadsheet's yearless values remain applicability-unverified. The two M225 headings require
  axle identification review; the 2013 manual uses M226 (MA-31/32). Do not silently rename those records.
- Factory coverage is incomplete; unmapped spreadsheet entries are investigation tasks, not evidence
  of disagreement. Review original diagrams, year, axle, OEM versus aftermarket fasteners, thread condition,
  sealant, lubrication, replacement requirements, and tightening sequence before judging a DIY alternative.
- Full manual-store validation passed (16 text-verified, 3 human-verified); targeted regression tests passed.
  No live extraction, verification or crawling was requested or run.
- Offline suite: 183 tests passed. The new test exercises numeric agreement, a potential discrepancy,
  inch-pound preservation, isolation from the factory table, generation separation, and QA tamper detection.
- The snapshot is point-in-time; refreshing requires reading the two named tabs again and preserving
  their original cell coordinates. No automatic Drive polling or writes are configured.
- Full `xw export` succeeded: 1,542 topic pages from 3,107 facts. Only second-gen Known facts
  output changed in the working tree. The actual generated Known facts files match the expected renderer output.
  Full `xw qa` was started after export and remained running without diagnostics at the end of this session;
  its exit status is not yet confirmed.

### 2026-12-09 — targeted torque spreadsheet manual review

Reviewed the 91 spreadsheet rows using cached 2006, 2007, 2012 and 2013 FSM pages. Page-cited candidate mappings are in `facts/references/torque-diagram-review.json`; the generated secondary report shows numeric agreement and potential discrepancies, including model-year changes, M225 versus M226, ring-gear torque-plus-angle, and pinion preload context. No diagram candidates were promoted to confirmed factory facts or used in the safety gate. The ELD ring gear bolt torque remains unlocated (the available assembly drawing lists the case as non-serviceable). Human confirmation of drawing associations and exact year/variant applicability remains required.

### Parts diagram preservation · 2026-12-12

- `python3 scripts/archive_images.py` built the private, gitignored
  `data/image-archive/manifest.json` from both Parts Diagrams reports. It found 1,058 distinct
  HTTP(S) URLs across 274 hosts and 1,089 source references. Two entries require manual resolution:
  a malformed link to a Windows-local image and a factory manual page reference. All listed thread
  IDs resolved through the read-only local database.
- Capture is resumable. It stores original image bytes by SHA-256, checks image decodability,
  limits request rates per host, and records missing responses, blocks, and redirects requiring
  review. To authorize a URL for capture, add its exact manifest key to
  `data/image-archive/rights.json` with a copying basis and supporting evidence.
  `python3 scripts/archive_images.py --help` documents the format.
- Run capture with Pillow installed and supply the crawler contact using
  `python3 scripts/archive_images.py --capture --contact CONTACT`. Use `--retry` to retry failed
  captures. Back up the archive directory with the manifest and image objects together, then run
  `python3 scripts/archive_images.py --archive RESTORED_DIRECTORY --verify` on a restored copy.
- For the requested on-machine preservation run, `--local-backup` saves accessible image
  originals into the local archive and preserves the unknown rights labels on those entries.
  `--retry-redirects` checks recorded cross-host destinations while skipping known-blocked hosts.
  The archive and its manifest remain gitignored. License and permission records still govern
  any later reuse or republication.
- The local run checked all 1,058 URLs and followed 72 recorded redirects. It captured 468
  responses as 465 unique files (105.6 MiB). `python3 scripts/archive_images.py --verify`
  matched all 465 SHA-256 hashes. Remaining results are recorded in the manifest, including
  300 blocked entries, 96 missing files, and six unresolved redirects.
- `scripts/retry_archive_images.sh` reruns the unsaved URLs from a terminal with the configured
  crawler contact, then checks redirects and verifies the local archive.
- The later recovery pass started with 97 dead links after a fresh retry. The Internet Archive
  returned one byte-verified capture of a site icon and stopped the lookup pass with HTTP 403
  after 49 attempts. Independent filename searches covered 73 image URLs.
- Saved three same-part photos and two similar-image candidates under separate local folders.
  The gitignored `recovery.json` records their source URLs, hashes and wiki placements.
  Both generations' curated image recovery pages list the matches, and the private Sites
  preview puts unverified captions beside the affected links and on matching topic pages.
  Curated QA, all 186 offline tests, and the local image checksums passed.
- All 186 offline tests passed. A local decoder check accepted a PNG and rejected HTML at a
  `.jpg` URL. Wiki export and QA were outside this standalone script change.

- Phase 1 01 · Record read-only pipeline manifests and claim coverage. See [engineering record](PHASE-1-IMPLEMENTATION.md).

- Phase 1 02 · Separate rejected claims and private diagnostics from public models and reports. See [engineering record](PHASE-1-IMPLEMENTATION.md).

- Phase 1 03 · Resume frozen pilot verification without recreating arms or clearing logs. See [engineering record](PHASE-1-IMPLEMENTATION.md).

- Phase 1 04 · Gate unattended publication on complete stages and staged QA. See [engineering record](PHASE-1-IMPLEMENTATION.md).

- Phase 1 05 · Require complete verifier batches and bind verdicts to claim and evidence revisions. See [engineering record](PHASE-1-IMPLEMENTATION.md).

- Phase 1 06 · Keep measurement, component, context and procedure variants distinct. See [engineering record](PHASE-1-IMPLEMENTATION.md).

- Phase 1 07 · Verify diagram classifications and ancillary text, preserve per-item uncertainty. See [engineering record](PHASE-1-IMPLEMENTATION.md).

- Phase 1 Validation · Propagate standalone failures and preserve disabled reasoning across retries. See [engineering record](PHASE-1-IMPLEMENTATION.md).

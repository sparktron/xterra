# Phase 3 implementation record

Branch `phase-2-provenance` (worktree `/home/mythos/repos/xterra-phase2`), on top of Task 08 (fc2f40c). Phase 3 is review
tasks 15–21 in [PIPELINE-REVIEW-2026-12-15.md](PIPELINE-REVIEW-2026-12-15.md). Facts below are verified unless marked.

## Checklist

| Task | State |
|---|---|
| 15 Profiling, queues, deferral, single writer | done (this commit) |
| 16 Generation context in prompts, guide fragments, DTC retry | done |
| 17 One page per job | done behind `export.layout: jobs` (default stays `legacy` until Task 20) |
| 18 Holdout evaluation | in progress: development runs scored 2027-01-02; 92% of kept records are under a right job (target 95%) and 60 of 84 items publish; the holdout has not been run |
| 19 Staged manifest publishing | done |
| 20 Shadow v2 rebuild / promotion | needs approval (full re-extraction, production rollout) |
| 21 Collection expansion | needs approval (live crawling) and Task 09 |

## Task 15

**Profiling.** `xw export --profile` and `xw qa --profile` print one JSON line on stderr: wall and CPU seconds, peak RSS,
SQL statement count (`xw.profile.Profile`, via `sqlite3` trace callback) and named counters.

**Hotspots found with cProfile on the frozen production snapshot** (Task 08 code):
- `topics.TopicIndex.resolve` scored every suggestion against every topic name with `SequenceMatcher`. Fix: a
  pair is scored only when an upper bound can reach the 0.8 threshold (Jaccard first, then `2*min(len)/T`, then the
  character-multiset bound `2*|A∩B|/T`); the pure pair decision is memoized. The resolver's own choice, which depends on
  registration order, is not cached (the review found that caching it changed 9 QA results).
- `grounding._signed` searched the whole text before each number with an end-anchored pattern, so every chunk was
  quadratic in its numbers. It now applies the same two patterns to the only window that can match (trailing
  whitespace plus one character). `numbers_with_units` is cached per text (an LRU of 2,048 texts).
- Both are checked against copies of the original code: 400 suggestions × every title, 1,500 ordered resolves including
  new topics, and 20,000 random strings for the sign check.

**Measurements** (`/usr/bin/time -v`, `export --preview` then `qa --preview`, frozen production snapshot, 1,542 pages
from 3,107 facts; 20-CPU host also running other work, so CPU time is the fairer figure):

| | export wall | export CPU | qa wall | qa CPU | peak RSS |
|---|---|---|---|---|---|
| Task 08 code (fc2f40c) | 10:00 | 513 s | 7:59 | 478 s | 124 MB |
| Task 15 | 0:42.5 | 42 s | 0:58 | 58 s | 222–227 MB |

The Phase 1 handoff measured 73 s export and 173 s QA. [Inference, not profiled on Phase 1 code] Most of the Task 08 slowdown came from routing calling the resolver
for every fact in each phase. The extra memory is the pair memo (bounded at 500k entries) and the text cache.

**Parity.** The `diff -r` of the pre and post preview trees (models under `data/model` plus every rendered page, 3,229 files)
shows no differences. The candidate, guarded and control pilot snapshots also give byte-identical previews (35, 34 and 32 pages).
QA passed on all eight previews.

**Deferral of unmatched jobs.** `jobs.deferred(cfg, conn, source)` gives each v2 fact whose routing ends `unknown`,
`ambiguous`, `cross_generation` or with no generation its reason. Routing uses the same year grounding and
`generations.route` as `export.load_rows`. The deferred set equals export's unrouted set (test). `verify_pending` skips
these facts. `census.verification(..., cfg=cfg)` does not expect them and reports `deferred`. This applies to `cmd_verify`'s
exit code, the export gate, `stages.inspect_source` and `xw census`. Nothing is stored, so a new job in `topics.yaml`
requeues the fact on the next run (test). Setting `verify.defer_unmatched: false` restores the old accounting. v1 facts are
never deferred, so production (all v1) is unaffected: there were 0 deferred facts.

| Snapshot | Deferred | Expected local claims |
|---|---|---|
| prod | 0 | 23,915 (unchanged) |
| candidate | 10 | 983 → 913 |
| guarded | 11 | 950 → 877 |
| control | 4 | 1,062 → 1,021 |

These are the Task 08 `unknown` facts.

**SQL-limited queues.** `extract_pending` selects chunk ids in the same order, with `LIMIT` in SQL. It reads each chunk
when it processes it and skips one another consumer finished. `verify_pending` reads ids and fact JSON. It reads a fact's
chunk text only when that fact has claims to judge, and skips a fact rewritten since the queue was read. The deferral scan
still reads v2 chunk text, because year grounding needs it.

**Single writer.** Migration 4 adds `leases(name, owner, pid, host, acquired_at, heartbeat)`. `xw.lease.hold` takes the
lease inside `BEGIN IMMEDIATE`. A lease whose pid is gone on the same host, or whose heartbeat is more than six hours old,
is taken over. `extract` (including `--watch`), `verify`, `summarize`, non-preview `export` and the matching `xw run`
stages hold their lease. A second process exits 75. Different stages do not block each other, so `extract --watch`
beside `run --crawl-only` still works.

On copies of prod and candidate, the migration took them to schema version 4. `integrity_check` returned ok and
`foreign_key_check` was empty. A second connection was refused the held lease, and the lease was released on exit.

**Not done or not run:**
- No live verify or extract against LM Studio, so no model calls or tokens were measured. The offline fake shows that
  deferred facts cost zero calls.
- `beat()` exists, but nothing calls it during long stages yet. Other hosts rely on the six-hour TTL.
- Facts have no new indexes. The queues are id scans, and their cost did not show up in the profiles.

## Task 16

**Generation context.** `GUIDE_PROMPT` and `SUMMARY_PROMPT` carry a `<<VEHICLE>>` placeholder filled from the source
generation's `prompt_vehicle`; before this, a first-gen guide or summary call was told it was reading about a second-gen
vehicle. `resummarize` looks up each thread's source generation. The guide prompt now also covers a post that lists the
steps of a job, not only a whole guide.

**Retries.** `_merge_retry` keys facts by job (category, topic, title, kind, cited posts). A longer retry replaces only the
same-job fact; a retry fact for no first-run job is appended only if it has more steps than anything in the first run,
with no carry-over. Before, the longest retry procedure replaced the longest first-run procedure whatever job it was.
`apply_guide_steps` no longer puts steps on a lone story or opinion.

**Post-scoped steps (v2 only).** `numbered_steps` also counts `Step N` lines. When one post numbers three or more steps
and exactly one procedure cites only that post with fewer steps, one guide-step call runs on that post's labelled
evidence. Its result replaces the steps only if longer, after `reword_copied`. On the candidate snapshot, chunk 1651
post 21 (the lost upper-control-arm job) numbers 6 steps and is the one v2 post that would get the call.

**Literal codes.** `missing_literals` finds DTCs and Nissan engine codes (VQ/VK/VG/KA/QR/YD/ZD) stated outside post
headers that no fact carries. One `_extract_once` call with a `MISSED LITERALS` note follows; `merge_literals` keeps only
the missing codes that the chunk grounds, on the same-job fact or on the retry's fact stripped to those codes. Anything
else the retry invents is dropped, and the chunk log records missed and recovered codes. On stored facts (read-only,
candidate snapshot): 5 of 30 extracted chunks would retry (4 for codes, 1 for an engine), including the three pilot chunks
that lost P0420/P1148, P0430 and P0301.

**Guide fragments.** `export.guide_parts` maps each guide chunk to (part, parts, steps the whole guide numbers), per
thread revision. Fragments of a multi-part guide sit together in part order and are labelled; a page holding two or more
parts marks every fragment partial when their published steps fall short of the numbering (`guide_short`, refused by
`qa` if unmarked). The prod snapshot has 151 guide chunks and 5 multi-part guides (threads 4, 286, 755, 1046, 2125); none
is short there. A first version of the check also applied to a part routed alone to another job's page and marked 9
pages short; it was narrowed, since such a part is judged by its own `complete` claim.

**Verifier evidence.** The verifier request already carried the labelled evidence (post headers) since Task 12; a test
now pins it.

**Preview, prod snapshot** (load average 13–30; the Task 14 code re-run under the same load took 67 s / 77 s):

| | pages | facts | withheld | export | qa | QA |
|---|---|---|---|---|---|---|
| Task 14 | 1,056 | 2,117 | 2,708 | 43 s (quiet host) | 59 s | passed |
| Task 16 | 1,056 | 2,117 | 2,708 | 70 s | 80 s | passed |

Diff: 23 pages change, only in guide labels and in one page (`titan-vk56-engine-swap-with-auto-trans`) whose two partial
fragments of thread 286 now appear as part 1 then part 2. The candidate snapshot (no guide chunks) is unchanged: 18 pages,
74 facts, QA passed.

**Not run:** no extraction call against the local model. The prompt changes, the post-scoped call and the literal retry
are tested only with fakes, and their recall gain is unmeasured until the Task 18 holdout run.

## Reproduction

Scratch scripts are in the session scratchpad (`p2/scripts/bench.sh CODE_SRC ROOT OUT`). Each builds an isolated root
from a sqlite-backup snapshot and runs the two timed previews. Compare the outputs with `diff -rq prev/pre prev/post`.

## Task 17: job pages (done, behind `export.layout: jobs`)

- `export.generation_pages` selects pages for export and qa; `listed_topics` limits the index to seeded jobs in the jobs layout.
- `PageModel.variants`/`layout`; `_variants` groups gated reports by application and condition; jobs render order is Summary (one lead
  per variant plus a count), Specifications (known facts, manual comparison), Procedure, Field notes, Symptoms, Tools, Parts, Diagrams.
- Private queue `data/queue/unassigned-<gen>.json`; removed when the layout is legacy.
- Validation (2026-12-20, snapshot copies): suite 356 passed. Legacy previews: wiki byte-identical to t16 on prod and candidate; models
  differ only by the empty `variants` and `layout: legacy` keys. Jobs previews: prod 49 second-gen + 32 first-gen pages (legacy 1,056
  second-gen), qa passed; candidate 18 + 17 pages, qa passed. Prod queue items by reason: no approved job: 1459; no publishable content: 2.
- The layout stays off by default until Task 20.

### Before and after: the 24-summary diagnostics page

This is the page the review cites: `second-gen/diagnostics/dtc-reference-vq40de` from the completed 30-chunk attribution arm (the
candidate snapshot). It is built from 3 threads. Counts come from the Task 17 legacy and jobs previews of the same database.

| | Legacy layout | Jobs layout |
|---|---|---|
| Lines (characters) | 167 (6,504) | 120 (6,422) |
| Summary | 24 paragraphs, one per report | 2 leads (one per variant) and "22 more reports are under Field notes" |
| Report details | 33 bullets of report type, post number and condition, apart from the text they describe | gone: each detail now sits in its report's card header (`[tN] {kind} report, post #N`) or variant heading |
| Field notes | none | 27 cards under 2 variants: "Application not stated" (26) and "when: Cold weather" (1) |
| Threads cited | t331, t465, t510 | the same three |

Nothing was deleted to shorten the page. All 24 summaries are on the jobs page word for word (24 of 24 found after normalising
case and punctuation): 2 as leads and 22 as card actions. Every fact behind a legacy report still has a card. The 3 extra cards
are facts with no summary, which now lead with their first detail rather than disappearing into Report details. Dissent and
uncertainty marks stay on the card where they apply.

Limitation: 26 of the 27 reports state no gated application, so they fall into one "Application not stated" variant. One lead
mentions a model year in its text, but the verified `applies` field carries none, so the year does not form a variant. Grouping
is only as good as the verified applicability metadata.

### Three multi-source jobs (production snapshot, second generation)

Each page below draws on many threads. The figures compare the legacy and jobs previews (`t17-prod`, `t17j-prod`).

| Job | Threads | Variants (headings) | Cards | Legacy summary paragraphs → jobs leads | Specs |
|---|---|---|---|---|---|
| `repair/sway-bar-links` | 14 | 4: 2005; 2005 · S; 2015 · P4X; Application not stated (16 cards) | 19 | 18 → 4 leads + "14 more" | 5, all single-report and marked |
| `diagnostics/electrical-faults` | 19 | 5: 2005 · S; 2008 · X; 2011 · PRO-4X; X; Application not stated (16) | 20 | 20 → 5 leads + "15 more" | none |
| `maintenance/atf-change` | 6 of 7 sources have cards | 4: 2011 · X; X; Matic S; Application not stated | 35 | 35 → 4 leads + "31 more" | 6, all single-report and marked |

What the jobs layout shows on these pages:
- **Each report keeps its own source.** A card holds one report's action, citation, report kind and post number, with its
  procedure, warnings and tips as sub-lines. Legacy pooled the tips and mistakes in separate page-wide lists. Nothing was lost in
  the move: sway-bar-links has 34 tip lines and 10 warning lines (legacy had 34 tips and 10 mistakes), electrical-faults has
  28 and 5 (legacy 28 and 5), and atf-change has 6 and 2 (legacy 6 and 2).
- **Known facts come first.** Specifications move ahead of Procedure, with the "Known facts first" intro and a comparison line on
  each value.
- **Marks are kept.** `[Partial]` and `[Unverified]` counts do not fall on any of the three pages. They rise slightly because a
  variant heading carries `[Partial]` when its application is partly verified.

Weaknesses these pages expose (recorded here, not fixed in Task 17):
- **No factory comparison yet.** Every one of these specs, and every spec on every prod jobs page, compares as "owner-reported
  value": none has a factory value attached. The Known facts section is in place but has no manual data on these jobs until
  the factory store covers them (Task 14 keyed the comparison; Task 20 re-extraction is needed).
- **Trim names were not normalised (fixed after this demonstration).** "PRO-4X", "Pro-4X" and "P4X" formed separate variants
  (seen on `mods/performance-mods` and `sway-bar-links`). `grounding.TRIM_SPELLINGS` now maps each spelling of a factory trim
  (X, S, SE, LE, XE, Off-Road, NISMO, PRO-4X, Desert Runner) to the spelling the curated reference pages use, for variant
  grouping and headings only. Front matter keeps each source's own spelling, because qa matches every metadata value against
  its claim. A name not in the map is not a trim (next item). Test: `test_spellings_of_one_trim_form_one_variant`. Jobs preview of the production copy against
  the Task 19 jobs preview: 6 second-gen pages change, and only in variant headings (P4X, Pro-4X, Off Road and Nismo take the
  canonical spelling) and in the lead order those headings set. On `performance-mods` the two PRO-4X variants merge, so the
  page has one lead fewer ("10 more reports" instead of 9). All 746 card lines are identical; export and qa pass.
- **Non-trims headed variants (fixed after this demonstration).** On atf-change, "Matic S" (a fluid name) headed a variant as
  if it were a trim. 315 production facts carry a value in `trims` that is not a factory trim. `grounding.sort_applicability`
  now keeps only factory trims, moves a drivetrain (4x4, 2WD) or engine (Supercharged, V6, VG33) filed there to its own field
  so the report stays limited (60 facts), and drops the rest. Extraction, `export.load_rows` and qa share it, so stored
  facts change on the next export without re-extraction, and qa refuses a published trim that is not one. Review answers and
  carried-over human decisions compare against the same sorted text (`corrections.shown_claims`). Tests:
  `test_only_factory_trim_names_count_as_trims`, `test_non_trims_are_kept_out_of_applicability_and_qa_refuses_one`,
  `test_a_drivetrain_or_engine_filed_as_a_trim_keeps_limiting_the_report`,
  `test_a_review_of_the_sorted_applicability_claim_applies_and_a_human_answer_carries_over`.
  - Production-copy previews, against the previous commit: atf-change now has three variants (2011 · X; X; Application not
    stated). In the jobs layout 27 pages change visibly, in variant headings, leads and their counts, and applicability lines
    in `open_questions.md`; all card lines are identical. In the legacy layout 7 pages change visibly and 226 only in
    metadata: 4 lose the `[Partial]` banner because the only partial claim was a dropped trim, one merges a repeated tool,
    and the two `open_questions.md` pages lose applicability lines. Export and qa pass in both.
  - Known loss: a few facts had another vehicle's cab style as a trim ("SE KC"), and ambiguous values (NA, V8, VK, "SE/SC")
    are dropped too.
- **Years filed as trims (kept 2026-12-21).** 14 production facts had a year (6) or a span of years (8) under `trims`. A bare year now
  joins `years`. A span ("Pre-'08", "09+", "02-04") goes to the new `Fact.year_ranges` as the source writes it, never expanded
  into years the source does not state. Either counts only if the evidence states it outside the post headers. A span heads the
  variant ("09+ model years"), is in `applies_to.year_ranges` (written only when there is one) and in the `applies` claim, and
  qa re-derives it. `sort_applicability` now does all of this in one place for extract, export, review, routing and qa; the
  model's schema and prompts are unchanged. Tests:
  `test_years_and_year_ranges_filed_as_trims_are_kept_only_when_the_source_states_them`,
  `test_years_filed_as_a_trim_keep_limiting_the_report`, `test_a_source_without_a_generation_routes_by_stated_years`.
  - Routing (`generations.route`): a closed span counts as its years; an open one must reach the generation the fact goes to.
    So 6 facts now publish nowhere and are listed in `open_questions.md`: t383 f1818-f1822 (a 2003 truck in a second-gen forum)
    and t1178 f2533 (2005 parts in a first-gen forum).
  - Production-copy previews, against the previous commit: export and qa pass in both layouts, and every spec line is
    identical in the jobs layout. There, t936 ("09+") and t2233 ("02-04") head their own `[Partial]` variants, which changes
    one lead on door-window-electrical. In the legacy layout the span shows only in the page metadata; one page (first-gen
    `mods/mods`) disappears with f2533, and one page lists "Drill" twice because two reports now have different limits.
  - Not covered: the interchange table and the factory-value comparison use only `years`. No production fact with a span names
    a shared platform.
- **The verifier judges the applicability that publishes (PR 27 review, 2026-12-21).** Sorting changed the published `applies`
  claim, but `xw verify` still sent the stored one and the verdict's identity still hashed it. So a verdict on "trims Silver,
  PRO-4X, 4x4" vouched for "trims PRO-4X; drivetrain 4x4", which nobody had judged. `verify.shown_claims` now supplies the
  sorted claims to verify, verdict identity, the census, review answers and triage. A migration binds an old verdict to the
  claim as extracted, so it expires if sorting changes that claim; every other verdict keeps its identity. Tests:
  `test_the_verifier_judges_the_applicability_that_publishes`,
  `test_an_old_verdict_on_unsorted_applicability_is_not_adopted_for_the_sorted_claim`.
  - Production copy: sorting changes the `applies` claim of 393 of 3,110 facts. For 225 nothing is left to claim; the other
    168 have a different claim and need `xw verify` again (not run). No other claim key changes.
  - Until then those 168 are withheld, as for any claim without a verdict. Export and qa pass in both layouts with the same
    set of pages. Some pages lose years, trims or engines from their metadata, and in the jobs layout some reports lose their
    variant heading. The items are listed in `open_questions.md` as "local verifier: not run".
- **Off-topic reports become visible.** One sway-bar-links lead describes pinion seal work. The topic assignment is wrong; the
  rendering only exposes it.
- **No outcomes.** None of the cards carries an Outcome line, because the prod facts are v1 extractions without an outcome
  field.
- **Most reports state no application.** Most cards sit under "Application not stated", so variants split pages less than the
  review hoped.

## Task 18: holdout evaluation (development run scored, holdout not run)

- `scripts/holdout.py` froze 60 chunks from 60 unused threads (`scripts/holdout_sample.json`), 5 per stratum per generation. None
  comes from the 93 threads earlier pilots used. `extraction_fresh_pilot.py --holdout` runs it once, and only after
  `reference.json` answers every chunk.
- `scripts/score_stages.py` scores an arm through a real export and `qa` of a copy, and names the stage that lost each expected item.
- [HOLDOUT-SCORING.md](HOLDOUT-SCORING.md) fixes the rules before the holdout is opened, and holds the development baseline.
- Found while scoring: export could bind an outcome to an action whose unit the cited posts never give, which `qa` then refused
  (facts 3554 and 3564 of the guarded arm). Export now withholds that outcome.
  Test: `test_an_outcome_is_not_bound_to_an_action_with_a_unit_the_cited_post_never_states`.
- Development baseline, no model run: right job 102/131 (candidate) and 90/114 (guarded) against a 95% target; both publish 48 of 84
  expected items; the guarded arm publishes two unsupported successes. Extraction v2 is not ready for promotion.
- Second guarded run on the 30 development chunks (2027-01-01, 35.9 GPU minutes): only 10 of 84 expected items publish, because the verifier
  rejects 82 of 95 `job` claims, 66 of them right filings. In a diagnostic copy without that check, right job is 79/95 (83%) and 45 of 84 items
  publish. Counts, hand reading and cost are in the scoring sheet.
- The pilot script counted records deferred for having no job as missing work, so a complete run exited 1. Fixed.
  Test: `test_a_record_deferred_for_having_no_job_is_not_missing_work`.
- Job check fix (2027-01-01, 9.9 GPU minutes over two wordings): the claim asks where a report belongs, the verifier prompt and all four
  copies of the reviewer instructions say how to judge it, and no decoy is made from a page title. By hand count it keeps 69 of 77 right filings (13 before)
  and rejects 9 of 18 wrong ones (18 before). 43 of 84 items publish, and 69 of 78 kept records (88%) are under a right job, against a 95% target.
  Tests: `test_the_job_claim_asks_where_a_report_belongs_and_never_becomes_a_decoy`,
  `test_every_copy_of_the_reviewer_instructions_says_how_to_judge_a_filing`.
- **Filing at extraction (v2 only).** The record is written before its page is chosen, the page is a closed list, and the prompt shows each
  title's scope (`covers` in `topics.yaml`, never used for matching). On a new 30-chunk run 81 of 86 kept records are under a right job (94%)
  and 47 of 84 items publish; the job check rejects 31 right filings. Details: [HOLDOUT-SCORING.md](HOLDOUT-SCORING.md). Tests:
  `test_v2_files_a_record_after_describing_it_and_only_under_a_listed_title`, `test_only_the_v2_prompt_carries_the_scope_hints`.
- **Page scope for the verifier (2027-01-02, 7.1 GPU minutes).** The verifier sees the same scope beside the `job` claim; the stored claim is
  unchanged. Judging the same 130 filings again keeps 103 of 112 right ones (81 before) and rejects 9 of 18 wrong ones (13 before). 60 of 84
  items publish, and 103 of 112 kept records (92%) are under a right job.
  Test: `test_the_verifier_sees_what_the_page_covers_but_the_claim_stays_the_same`.
- Validation (2027-01-02): 415 tests passed.

**Not done:** the 60 holdout answers and the holdout run. Production data and `wiki/` are unchanged.

## Task 19: staged manifest publishing (done)

- `src/xw/publish.py`. `export_all` still renders into `.wiki-export-*` and `.model-export-*` staging directories. Before anything
  moves, `publish.validate` checks the staged set as a whole:
  - every `.md` carries `GENERATED`, and JSON and CSV files parse;
  - each generation has its seven supporting files (`index.md`, `dtc_table.csv`, `parts_diagrams.md`, `interchange.md`,
    `sources.json`, `pending_verification.md`, `open_questions.md`), and the top level has `index.md` and `open_questions.md`;
  - every page model has its page;
  - every local link resolves to a staged file or a hand-made file in `wiki/` (guide paths included). A generated page that is
    about to be replaced or removed does not count;
  - nothing is staged under a curated `vehicle/` folder;
  - no withheld item's text appears in a public file. The check matches the first 8 normalised words, then the full item. Texts
    shorter than 8 words are not checked, and a text that a published item also states is excused.
- Withheld texts come from `Page.withheld_text`, which is filled by the gate's `drop()` and is never serialised. The published
  texts come from the page models (`export.published_strings`, which skips the withheld-item locators).
- Any problem raises `PublishError`; `xw export` and `xw run` print each one as `VIOLATION:` and exit 1. Nothing moves.
- Publish order: `data/publish/pending.json` (the manifest about to be applied, written atomically), then the page models and
  their stale-file removal, then the wiki pages, then `_remove_stale`, then `data/publish/manifest.json` (SHA-256 of every wiki
  file and model). The pending file is removed last. Models move first so that a stop during that step leaves the wiki whole.
- `qa` (`publish.check_published`) refuses while `pending.json` exists. With a manifest, it also refuses a generated file that is
  missing, has a different hash, or lost its header. This closes the old AGENTS gap "No test covers hand-editing".
- "Public search input" is the staged wiki. There is no separate search index today; if one is added, it must be built into the
  staged set so the leak check covers it.
- Tests (`tests/test_publish_manifest.py`, 7; written first, 6 failed against the Task 17 export):
  - a second identical export gives identical hashes and bytes, and curated pages are untouched;
  - a staged page without the header publishes nothing;
  - a withheld sentinel tip never reaches `wiki/` or the models, and an injected leak is refused;
  - a stop during the model moves, and a stop during the wiki moves: pending is reported by qa, no page is deleted, and the next
    export settles it and removes the stale page;
  - qa refuses a published page that lost its header, was edited, or is missing;
  - a validator unit test covering links, supporting files, JSON, orphan models and curated paths.
- Validation (2026-12-20, snapshot copies):
  - Suite: 363 passed.
  - Legacy previews of prod and candidate, each run twice: the two `manifest.json` files are byte-identical (prod 1,584 wiki
    files and 1,558 models; candidate 77 and 51). The wiki and models are byte-identical to the Task 17 previews. qa passed.
  - Jobs-layout previews: qa passed, and the wiki is identical to the Task 17 jobs previews.
  - Prod timings: export 44.8 s, 232 MB; qa 53.6 s (host load varies; Task 17 measured 75.6 s and 80.4 s). Measured alone,
    `validate` takes 0.19 s and `build_manifest` 0.09 s on the prod output.
- Not done: a non-preview export into an existing wiki on a production copy. The prod snapshot has incomplete work, so
  `xw export` refuses with "Incomplete work" (an existing guard I left alone). That path is covered only by the unit tests
  against the conftest database.

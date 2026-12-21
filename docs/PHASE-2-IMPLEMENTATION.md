# Phase 2 implementation record (provenance)

Branch `phase-2-provenance`, worktree `/home/mythos/repos/xterra-phase2`, started from `phase-1-integrity` 4a4d490.
Living record; facts below are verified unless marked inference or untested.

## Baseline (verified 2026-12-15)

- `pytest`: 250 passed, 30.0 s wall. `scripts/phase1_smoke.sh` against the local LM Studio server: exit 0, qa passed.
- `xw census` on production (read-only): every Phase 1 handoff number matched (2,397 threads; 2,584 chunks; 1,520 pending;
  3,110 v1 facts; 23,915 expected claims; 1,334 missing incl. 1,328 diagram; 6 failed; 119 accepted / 27 pending
  corrections; 46 thread errors; overlap 40). Schema version 1 on production and all three pilot databases.
- Work runs on sqlite-backup snapshots of production and the attribution (`candidate`), `control` and `guarded` pilots in
  the session scratchpad; no production file was written.

## Checklist

| Task | State |
|---|---|
| 08 Deterministic job identity and routing | done (fc2f40c) |
| 09 Source collection and refresh | done (27de21d) |
| 10 Source revisions and normalized posts | done (b026f87) |
| 11 Evidence-preserving chunks | done (8091a66) |
| 12 Unified evidence selection and attribution | done (f7606de) |
| 13 Review identity and human decisions | done (09a0e49) |
| 14 Factory spec applicability | done (4f8bfee) |

## Task 08

**Implemented.** `src/xw/jobs.py`: `JobRegistry` built from `topics.yaml`; job id `<generation>/<id or slug>` (an explicit
`id:` survives a slug rename; duplicate ids refused); registry fingerprint. A v2 fact is assigned only by a unique exact
normalized title (NFKC, casefold, whitespace, trailing punctuation) within its own generation: `exact`,
`title_recovered` (category from the registry, the model's category kept), `ambiguous`, `cross_generation`, `unknown`;
plus `no_generation`, `rejected` and `legacy` (v1 keeps fuzzy `TopicIndex.resolve`, so v1 output does not move). No fuzzy
matching decides v2 publication. `export.route_rows` assigns once per row (`FactRow.job`); `page_topic` replaces the
scattered `topics.resolve` calls in the page builder, diagram, interchange and source reports and the review queue, so
every consumer places a fact on the same page. New v2 claim `job` (in `review.CLAIM_KEY`): a reviewer reject or local
`unsupported`/`decoy_failed` quarantines the fact; a missing verdict rejects nothing (placement was never a claim before).
Migration 3 adds `job_assignments` (history rows, current row unique per fact, bound to a hash of `fact_json`);
`xw jobs [--record] [--detail]` reports and records without touching facts.

**Replay (verified, isolated copies, Phase 1 code vs this branch):**

| Pilot | Phase 1 routed | Task 08 routed | Recovered | Unknown |
|---|---|---|---|---|
| attribution (candidate) | 119 / 141 | 131 / 141 | 12 | 10 ("none of these") |
| guarded | 105 / 125 | 114 / 125 | 9 | 11 |
| control | 132 / 147 | 143 / 147 | 11 | 4 |

Both previews pass `qa --preview`; curated `vehicle/` pages unchanged. Fact 3564 is withheld (its `complete` and summary
claims are `unsupported`), fact 3565 publishes marked `[Partial]` on `first-gen/bumpers-armor`, as the review predicted.

**Semantic audit of the 12 recovered attribution facts (manual reading of summaries; judgement, not a test):** 9 belong
(tire-size facts 3560/3566-3568, 3616 steering linkage, 3624 fuse maps, 3675 fuel pump, 3685 shackles, 3564 gap guards
near the bumper). 3565 (heat-shield rattle damped with fuel line) does **not** belong on bumpers; 3591 (power steering
pump reseal) and 3597 (wheel squeal cured by tire pressure) are marginal. Title recovery cannot detect this: the model
picked the title itself. The `job` claim is the mechanism to catch it once verified or reviewed; it has not been run on
the pilots (no model work done for Task 08).

**Tests:** `tests/test_jobs.py` (17 cases) written first (failed on import), now pass; full suite 267 passed.

## Task 09

**Implemented.** One collection policy in `fetch.Fetcher` and `crawl.discover`:
- No network request without `crawl.contact`: `fetch.PolicyError` is raised before anything is sent (a cached page needs
  no contact). `xw collect`/`xw run` stop with exit 2 and leave the source `queued`.
- `crawl.validate_source`: known adapter, http(s) base URL, every seed and thread URL http(s) and on the source's site.
  A violation raises `SourceInvalid` before any request and the source is marked `failed`. A source with no inputs
  is valid and `inspect_source` reports "no seeds or thread_urls configured" (zero-yield), separate from
  "no threads discovered".
- Throttle, backoff and counts per host and per physical request: each redirect hop and each 429/503 retry waits for its
  own host's delay, increments `Fetcher.requests[host]` and the source's counter. The 429/503 run is counted per host,
  so three on one host block that host only. An injectable `clock` makes this testable.
- Budgets are per run and per kind: `crawl.max_listing_fetches` (60) for listings, `max_fetches_*` for thread pages.
  `sources.fetch_count`/`listing_count` keep lifetime physical-request totals; `reset-source` clears both.
- Expiring caches: listings re-requested after `crawl.listing_ttl_h` (24), 404/410 after `crawl.negative_ttl_h` (168);
  thread pages are kept until an explicit refresh. A re-request sends `If-None-Match`/`If-Modified-Since` when the
  stored response had an ETag/Last-Modified; a 304 reuses the cached copy. A missing cache file is a cache miss.
- Discovery stays on the source's site (thread stubs, subforums and next pages) and keeps its frontier in the new
  `frontier` table: a run stopped by its budget resumes where it stopped; a revisited page ends that forum's walk with a
  log line ("pagination returns to a walked page"); a finished pass starts again from the seeds.
- Migration 5 `COLLECTION`: `fetches.kind/etag/last_modified`, `sources.listing_count`, `frontier`. `db.connect` skips
  an `ADD COLUMN` whose column exists, so adopting an unversioned database (which replays every migration) still works.
- Unchanged: 401/402/403 stop after one request (now also asserted in `test_collection.py`), the challenge check, no
  robots enforcement by default, no retry through another collector.

**Validation (verified):** migration 5 on a copy of the production snapshot: 1.1 s, version 5, 2,560 fetch rows kept
(all `kind='thread'` because the old rows don't record kind; listing expiry depends on `max_age`, not the column).
`validate_source` passes for all 7 configured sources. No live request was made.

**Tests:** `tests/test_collection.py` (14 cases: contact, cache without contact, two hosts, redirect-hop throttling,
401/402/403, stale listing with 304, negative expiry, missing cache file, separate per-run budgets, off-site stubs and
pagination, frontier resume and cycle, validation, no-inputs zero-yield) written first and failing on import; now pass.
`test_blocked_source_does_not_stop_the_run` moved its seed onto the source's site (an off-site seed is now refused before
the 402 could be seen). Full suite 292 passed.

**Not run:** any live crawl; conditional refresh against a real forum (whether the forums send ETag/Last-Modified is
unknown).

## Task 10

**Implemented.** Migration 6 `REVISIONS`: `thread_revisions` (content hash over normalized posts, origin fetch|file,
pages, `complete` + `reason`, duplicates dropped), `page_snapshots` (page number, URL, body hash, cache or file path),
`posts` (ordinal, forum post id, author, permalink, date, body hash, text), and `revision_id` on `threads` and `chunks`.
- `crawl.store_thread` is the one path for fetched pages and saved files (`ingest_file` now passes its snapshot). The
  same posts again change nothing (chunk rows and ids are kept). Different posts are a new revision: before any
  extraction its chunks replace the pending ones; after extraction the thread becomes `revised` (its error names the
  new revision), keeps its extracted chunks and facts, and `inspect_source`/`xw export` treat it as incomplete work.
  Extract never sets a `revised` thread back to `extracted`. Chunks of two readings are never mixed.
- A thread read before revisions existed and re-read unchanged is adopted (revision recorded, chunks tagged, status
  restored), not flagged.
- Duplicate posts are dropped by forum post id, or by author + date + body hash without ids, and counted.
- XenForo posts carry their permalink (`Post.permalink`).
- Harvest: a page that fails after the first stores nothing and names the page (`partial fetch: HTTP 404 on page 2`);
  the page limit and a pagination cycle keep what was read as an incomplete revision with the reason (before: the
  page limit discarded the whole thread as an error). Timeouts, connection errors and 500/502/504 are retried up to
  `crawl.max_attempts` (3) with `retry_delay_s` doubling to `max_retry_delay_s` (60); a site's Retry-After is honoured
  in full. A failure that outlasts its retries is `transient: ...`. Refusals (401/402/403) still stop the source and
  leave the thread queued.
- `xw ingest` refuses several files with one `--url`.

**Validation (verified, disposable copy of the production snapshot, cache-only transport that refuses every
request):** every cached forum thread re-harvested (2,304 extracted/fetched + 46 error threads, 106 s). 803 extracted
threads adopted unchanged, 1,501 fetched threads kept their pending chunks; all 2,584 chunk rows kept the same id and
text; 26,708 posts recorded, every one with a post id and a permalink; 0 duplicates and 0 incomplete revisions. The 46
error threads stayed errors (their later pages were never cached; offline they end `transient: ...` after 3 refused
attempts each, the 138 counted requests). No real network request.

**Tests:** `tests/test_revisions.py` (12 cases: idempotent replay, changed file before and after extraction, two files
one URL, normalized posts with permalinks and duplicate drop, missing middle page, 15-page limit, pagination cycle,
transient retry with bounded delay, persistent transient failure, refusal is not a thread error, adoption of a
pre-revision thread) written first (11 failed on the missing tables and CLI check), now pass. Full suite 304 passed.

**Not run:** the page limit on real threads (none of the 46 error threads has its later pages cached). Revisions for
manual sources are recorded on their next ingest; there is no backfill.

## Task 11

**Implemented.** `crawl.build_spans` builds chunks at post boundaries and returns each chunk with the first and last
post it holds; `build_chunks` returns the texts. Migration 7 `SPANS` adds `chunks.first_post`/`last_post` and
`posts.excluded` (the reason a post is left out, '' when kept).
- A post under `crawl.min_post_chars` is left out only when `short_post_exclusion` finds nothing that can carry
  evidence: a digit (value or code), a negation, an outcome or correction, or advice naming a check, an action or a
  part. A bare "+1" is noise. Each exclusion is recorded with its reason.
- No chunk is dropped: the old rule kept only discussion chunks of at least `min_chunk_chars` (falling back to the
  first). A short last group now joins the chunk before it when it fits, or stays its own chunk.
- Packing runs from the first post, so posts added later move no earlier chunk (tested).
- A post split into parts is headed `(part k of n)`, in order. A later post by the opening author is headed
  `(thread author)`, so the discussion chunk tells the author's answers from other replies. The headers still match
  `grounding.post_bodies` (replaced in Task 12 by `evidence.HEADER`) and `POST_HEADER`.
- A pre-revision thread whose stored chunks quote exactly the posts of the new reading is adopted, chunks kept,
  even when today's chunker would cut it differently (`crawl._same_posts`). Re-chunking extracted threads is a
  re-extraction decision (Task 18), not a side effect of re-reading. A post whose words changed is still `revised`.

**Validation (verified, cache only):**
- Replay of the review's sample: the first 200 one-page fetched or extracted threads with a fetch file (the same
  1,624 posts; the old chunker omitted 309, matching the review). The new chunker omits 179 (176 short posts with no
  evidence, 3 empty) and keeps 130. Chunks 213 → 214. Characters 620,082 → 634,936 (≈155.0k → 158.7k tokens at 4
  chars/token, +2.4%). Duplicate cost: the per-chunk `THREAD:` head repeats 9,795 characters (1.5%); no post appears
  in two chunks. No tail content was dropped by either chunker in this sample (all one-page threads); the tail rule is
  covered by `test_a_short_tail_chunk_is_never_dropped`.
- Labels (read by Claude, 2026-12-17, not a second person): every one of the 309 previously omitted posts was read.
  Critical = states a value, code, check, cause, part, fitment, outcome or advice. A first rule (numbers, negation,
  outcomes) still left out about 25 critical replies, for example "check the fusible links at the battery", "did the
  relearn and it's good now", "sounds like a wheel bearing", "Main fuse box under the hood"; the vocabulary was widened
  until none of the 179 left out was labelled critical. The 179 are thanks, compliments, housekeeping, "reserved",
  image-only posts and questions; about 10 are one-word answers whose meaning depends on the question before them
  ("Manual", "Front", "yes"), labelled context, not critical. The rule was tuned on this sample, so its recall on new
  threads is unmeasured.
- Migration and re-read on a copy of the production snapshot: version 7; all 2,350 forum threads replayed through
  `store_thread`. All 803 extracted threads adopted (0 `revised`; without `_same_posts`, 663 would have become
  `revised` only because the chunk format changed). The 936 extracted-chunk rows kept id and text; 1,116 pending chunk
  rows of fetched threads were rebuilt under the new rules (they had not been extracted). 2,517 of 2,584 chunks carry
  a span; the 67 without are manual-source chunks, which were not replayed. 3,146 of 26,708 posts carry an exclusion
  reason. No network request.

**Tests:** `tests/test_chunks.py` (8 cases) written first (failed at import), now pass. Full suite 312 passed.

**Not run:** recall on unseen threads; token cost on multi-page threads; extraction of the newly kept posts (no GPU).

## Task 12

**Implemented.** `src/xw/evidence.py` is the one evidence selector. `select(chunk, posts, thread_author)` returns the
citation status, the evidence text with and without post headers, the posts used and their authors. `grounding.post_bodies`
and its private header regex are gone; a test fails if any stage selects evidence on its own.
- **Four citation states.** Absent (no posts cited): the whole chunk, as before. Cited: the bodies of the cited posts
  (all parts of a split post). Invalid: a cited post is missing or empty. Ambiguous: a post number appears twice with
  different headers. The old code could not tell the last two from absent: extraction silently cleared an invalid
  citation and every later stage read the whole chunk, so a fact could be judged and published on another speaker's
  words. Now an invalid or ambiguous citation is kept as extracted, the verifier records `posts` as unsupported without
  asking the model, and `export.gate` withholds every claim of that fact, even one a human approved. The review queue
  skips it (nobody can say which posts back it).
- **Speaker boundaries.** Any `### Post N ...` line is a boundary, anonymous headers included. The verifier and the
  reviewer excerpt get the selected posts with their headers, so they see who said what; grounding gets the bodies.
  Corrections (`corrections.apply`, `review.apply_reviews`) are checked against the cited posts only.
- **Attribution.** `FactRow.author` is the writer of the cited posts when they share one known writer; for an absent
  citation it is the one writer of the chunk, or the thread author when the chunk has no post headers (manual and
  single-page sources). Otherwise it is "" and the fact counts as no one's independent report. Before, every fact took
  the thread's opener, so one respondent replying in two threads counted as two independent openers.
- **Outcomes are bound.** A condition or outcome note needs a valid citation, its `posts` verdict, and the fact's
  summary published on the page (grounded, no copy, no safety value); it renders as
  `Reported outcome: Worked, for: <summary> (post #3)` and is [Partial] if the action or citation is. `qa` re-selects
  the evidence and refuses a note without an action, with posts that differ from the fact's, or whose action is not
  grounded in the cited posts. Repeating the summary is verbose; a later layout can nest notes under their summary.

**Validation (verified, preview export + qa on snapshot copies, Task 11 code vs Task 12 code):**
- Production snapshot (v1 facts, no citations): 1,056 pages from 2,117 facts, 2,708 withheld, before and after; `qa`
  passed both. No claim was added or withheld. The change is attribution: 1,766 source rows lose an author they never
  had (multi-author chunks), 96 pages drop from `community-consensus` to `[Unverified]` with the single-report banner
  (1,424 → 1,520 banners), 7 safety specs move from community-consensus to unconfirmed (still published, marked;
  1,035 spec rows before and after), and `community-consensus` mentions fall 490 → 92. This is the predicted, fail-safe
  cost of not crediting a reply to the thread's opener; measured authors per v1 fact: 2,655 from multi-author chunks,
  55 single non-opener, 400 single opener.
- Candidate snapshot (v2 facts with citations): 18 pages, 74 facts, 66 withheld, before and after; `qa` passed both.
  Outcome notes 25 → 18: the three orphan outcomes the review named (facts 3576, 3619, 3660) and a fourth (3564), each
  with an unsupported summary and posts, are gone; three more lost their action (one summary states a safety value,
  two summaries carry an ungrounded number). Conditions stay 12, now each with its action. Two replies are now credited
  to their writer instead of the opener (t2079).
- Time: export 42.5 → 43.4 s, qa 59.5 → 59.8 s on the production copy (one run each; within noise).

**Tests:** `tests/test_evidence.py` (10 cases) written first; 6 failed before integration, all pass. Updated
`test_v2_uses_cited_post_body_and_queues_unknown_topic` (an invalid citation is now kept, `[99]`). Full suite 322 passed.

**Not run:** the verifier on real data with the new labelled evidence (needs the GPU; the prompt is unchanged and only
the text it is given now carries post headers); a measure of how many v1 facts would regain an author once re-extracted
with citations (Task 18).

## Task 13

**Implemented.** A review verdict counts only for the batch, claim text and evidence it answers, and a person's answer is
one durable decision whichever way it arrives.
- **Batch identity.** `review.write_batch` names each batch `batch-<UTC time>-<8 random hex>.json`, records that
  `batch_id` and its `verdict_file` inside, and never reuses a name. The old counter took the number of files on disk,
  so deleting a batch handed its name (and any stale verdict file left beside it) to new claims.
- **Claim identity.** Each item carries `claim_sha256` of the claim text shown, beside the Task 05 evidence `revision`.
  `apply_reviews` reads only `_batch_items`: the batch beside the verdict file, whose `batch_id` matches its file name,
  and items whose hash matches their text. A renamed or hand-edited batch answers nothing. A verdict for an id not in
  the batch, or a second answer to the same id in one file, is invalid input (both answers are refused). A changed
  claim or changed evidence is still counted stale, as before.
- **One path for human answers.** `review-apply --by human` now goes only through `triage.decide` (verdict, identity
  binding, `human_decisions`, judged `complete` list). It used to write the verdict itself and then call `decide` too.
  A human verdict outranks a Claude one in `export`, so a later Claude file cannot override it (tested).
- **Corrected claims.** `triage.reapply_decisions` matches stored decisions against the text a person is shown, with
  accepted corrections applied, so a decision on a corrected step follows it across a re-extraction. A decision on the
  old wording no longer applies once a correction rewords what is shown (it judged different text).
- **Resummarize.** `xw summarize --redo` drops the verdicts of every claim whose text changed with the summary
  (compares `claims_for_fact` before and after). That adds `job`, which embeds the summary and was missed; identity
  binding had already made that verdict invalid, so this only removes a dead row.
- The reviewer contract is unchanged (reviewers write to `verdict_file`; `batch-*.json` still matches), so the three
  copies of the reviewer instructions were not edited.

**Corrections accounting (production snapshot copy, verified):** 119 accepted corrections, all Claude's (60 steps,
27 summaries, 27 tips, 5 mistakes), and 27 pending (10 steps, 13 summaries, 4 tips). Every one matches a current claim
by thread, kind and original-text hash. 116 accepted apply; 3 are refused on every load because they give a number a
unit the source does not (unchanged, the checks are not loosened). The 27 pending stay pending for `xw triage`. Task 13
does not change correction keys, so all 146 carry over. The database holds no human decisions or human verdicts yet.

**Legacy review files (main checkout, read only):** 502 batches and 43 verdict files. No batch carries a revision or a
batch id, so none could apply after Task 05 and none can now: no pending work is lost by requiring a batch id.

**Validation (verified):** preview export + qa of the production snapshot copy with Task 13 code: 1,056 pages from
2,117 facts, 2,708 withheld, `qa` passed, and the preview tree is byte-identical to Task 12's (`diff -rq` empty), as
expected with no human decisions stored. Export 42.7 s, qa 59.0 s.

**Tests:** `tests/test_review_identity.py` (6 cases) written first; 4 failed before the change (batch id, batch/claim
binding and duplicates, decision on a corrected claim, resummarize dropping `job`); the human-import and precedence
cases already held and now guard the new single path. `claude_verdicts` and `correction_round` in `test_pipeline.py`
now write real batches with `write_batch`; `test_review_queue_prioritises_and_measures_the_verifier` answers a
different claim with its invalid verdict, since two answers to one id are now both refused. Full suite 328 passed.

**Not run:** a real `wiki-reviewer` round on a new batch (needs Claude and the review step, which this task does not
run); `xw triage` interactively.

## Task 14

**Implemented.** Pages, the pending-safety comparison, disputes and the torque sheet's factory column now use one rule:
component, measure, variant, the claim's stated years, and evidence (`spec_compare`).
- **One comparison.** `known_facts.compare_pending` no longer has its own oil-capacity logic. It identifies each item
  with `spec_compare.identify` per claim (that claim's stated years and engines) and compares with `spec_compare.compare`.
  Every claim behind an item must match, or all must conflict; otherwise the item is unproven. `spec_compare.application`
  names the factory rows to show when no year is stated. The topic-name condition is gone (the engine and variant carry it).
- **Year overlap.** `spec_compare.disputed` groups keys by application and compares keys whose year sets share a
  year, so a 2013 report and a 2012-2013 report of one axle dispute. Before, only equal year tuples were compared.
  `compare` still needs the store to cover every stated year: overlap never extends the manual's coverage.
- **Row binding.** `manual.text_grounded` now requires a table value to sit on the line of the designation its variant
  names (C200, M226, R180A, TX15B) when the page prints that designation. Before, "M226 1.6 L" passed because the C200
  row prints 1.6. Run read-only against the real FSM text: all 19 store entries still pass `check_store` (16 text-verified, 3 human-verified).
- **Cited notes with input hashes.** The thread-specific notes (`_review_note`, `_OWNER_REPORTS`), the A5/G37
  "Rounded match (135 N·m)" override and the M225 label notes are now entries in
  `facts/references/comparison-notes.json`. Each records its kind, the input it judged, `input_sha256` and a `basis`
  (the FSM citation or the commit it came from). `load_notes` refuses a note without a basis or whose stored input no
  longer hashes to `input_sha256`. A note applies only to the exact item, sheet cell plus drawing candidate, or section
  heading it was written for: change the sheet's 100 ft-lb and the rounding note lapses (tested). The 16 pending notes
  were pinned to the 16 items the production snapshot shows them on today.
- **Separate sheet comparisons.** Each torque-sheet row has `factory_comparison` (store) and `drawing_comparison`
  (unconfirmed drawing candidates) plus `label_note`; the Markdown shows them in separate columns. Before, a drawing
  result overwrote the store result. `status` keeps the previous combined wording.

**Validation (verified):** preview export + qa with Task 14 code. Production snapshot copy: 1,056 pages from 2,117
facts, 2,708 withheld, `qa` passed; against Task 13's preview only `known-facts/torque-reference.{md,json}` differ
(new columns and fields). All 91 row statuses and every drawing comparison are identical, the two rounding notes apply
by hash, and no topic page, dispute report or `manual-comparison` file changed. Candidate snapshot copy: 18 pages, 74 facts,
66 withheld, `qa` passed, the same two files differ. Export 43.1 s / 222,580 KB, qa 58.6 s / 227,444 KB (Task 13: 42.7 s, 59.0 s).
No current pending item or published spec is affected by the year-overlap or row-binding change.

**Tests:** `tests/test_factory_applicability.py` (10 cases) was written first and failed at import. The cases cover:
neighbouring table cells, differing variants and uncovered years, overlapping year sets, owner measurements, pending
items through the shared rule, a note lapsing when its item changes, refused notes, the rounding note held only for its cell,
separate store and drawing fields, and the 19 checked entries retained. Existing `test_manual.py` cases pass unchanged.
Full suite 338 passed.

**Not run:** `xw manual check` through the CLI (the same `check_store` was called directly, read-only); human
review of the drawing candidates; any new factory extraction.

## Reproduction

```bash
PYTHONPATH=src .venv/bin/python -m xw.cli --root <copy> jobs --detail
PYTHONPATH=src .venv/bin/python -m xw.cli --root <copy> export --preview <new dir> && ... qa --preview <same dir>
```

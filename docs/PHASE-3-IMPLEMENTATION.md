# Phase 3 implementation record

Branch `phase-2-provenance` (worktree `/home/mythos/repos/xterra-phase2`), on top of Task 08 (fc2f40c). Phase 3 is review
tasks 15–21 in [PIPELINE-REVIEW-2026-12-15.md](PIPELINE-REVIEW-2026-12-15.md). Facts below are verified unless marked.

## Checklist

| Task | State |
|---|---|
| 15 Profiling, queues, deferral, single writer | done (this commit) |
| 16 Generation context in prompts, guide fragments, DTC retry | done |
| 17 One page per job | blocked: needs Phase 2 Tasks 12 and 14 |
| 18 Holdout evaluation | needs approval (GPU run) and Tasks 16–17 |
| 19 Staged manifest publishing | blocked: needs the Phase 2 provenance tasks |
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
- Not done: the written demonstration of three multi-source jobs and the before/after of the 24-summary diagnostics page; the layout
  stays off by default until Task 20.

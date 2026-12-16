# Phase 3 implementation record

Branch `phase-2-provenance` (worktree `/home/mythos/repos/xterra-phase2`), on top of Task 08 (fc2f40c). Phase 3 is review
tasks 15–21 in [PIPELINE-REVIEW-2026-12-15.md](PIPELINE-REVIEW-2026-12-15.md). Facts below are verified unless marked.

## Checklist

| Task | State |
|---|---|
| 15 Profiling, queues, deferral, single writer | done (this commit) |
| 16 Generation context in prompts, guide fragments, DTC retry | blocked: needs Phase 2 Tasks 11 and 12 |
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

## Reproduction

Scratch scripts are in the session scratchpad (`p2/scripts/bench.sh CODE_SRC ROOT OUT`). Each builds an isolated root
from a sqlite-backup snapshot and runs the two timed previews. Compare the outputs with `diff -rq prev/pre prev/post`.

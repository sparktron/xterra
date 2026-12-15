# Phase 1 engineering record · 2026-12-15

Working base 5f74a78 plus ec99722, an isolated snapshot of the pre-existing guard, tests, pilot and review.
The original Git directory was mounted read-only. The implementation branch lives in data/phase1-checkout.
No data or generated wiki changes are staged. Use the checkout's src on PYTHONPATH with the parent venv.

## 01 · Census ✓

The old status command seeds sources and counts rows. cli.py now dispatches census.py without opening
the write path. Run `xw census > /tmp/before.json` and repeat to another file. Compare inputs, verification
keys, counts and outputs separately from timestamp and timings. Table hashes cover ordered rows including
chunks, source identity and review state. Code hashes include uncommitted Python changes. The configuration
digest excludes environment credentials by construction. Saved wiki and JSON hashes describe existing files,
not a replay. Use --calls with a matching pilot JSONL to measure request time and observed model IDs.
Main historical inference time and actual served IDs are unknown. Snapshot the database and files while idle.

Original local DB v1 had 2,560 fetches, 2,397 threads (46 errors), 2,584 chunks (998 done, 66 irrelevant,
1,520 pending), 3,110 facts and 22,587 expected claims. Six missing on 3548, six decoy failures on 1590,
zero below two passes among expected rows present. 11,492 partial verdict rows, 1,000 Claude reviews,
119 accepted and 27 pending corrections, zero durable human answers. Guarded arm had 125 facts,
118/825 verdicts. Saved models had 1,542 topics, 1,119 with procedures, 2,266 procedures, 894 specifications,
1,092 diagram entries, 1,973 withheld, 40 verbatim. Claims scan 0.313 s (~72k keys/s), census 1.29 s.
These are CPU audit times. tests/test_census.py passed, full suite 188 → 189 (25.53 s).
Doctor smoke failed on localhost:1235 and GPU driver access. No model calls, crawling or live export.

## 02 · Public reports ✓

Commit 6bfe5d4 completed 01. Independently located each of 15 + 25 saved overlaps in the corresponding
thread and tracked report. export.py copied 160 characters and sometimes a value inside the reason.
Report builders now expose local IDs and controlled reasons. Source errors, withheld metadata, URLs,
DTC advice, part claims and strict safety values stay in SQLite. Join facts.chunk_id to chunks.id for evidence.
Manual comparisons consume published entries only. The rejection sentinel in tests/test_pipeline.py
failed before the change. Older assertions requiring rejected content now require its absence.

Representative DB = SQLite backup with all facts on those threads plus id % 50 = 0 and IDs 3548 and 1590.
Removed verdict, run and decoy rows for other facts. 310 facts, 309 routed, 176 topics, 203 procedures,
62 specs, 255 withheld. Export/QA 9.80/24.98 s before, 19.79/31.05 s after under concurrent load.
All 40 strings absent across wiki and model. No changed curated pages. Only three question pages,
their JSON, diagram/interchange diagnostics and 102 topic JSONs changed (withheld or metadata_withheld).
No counts of published items changed. Existing tracked reports remain unsafe until reviewed regeneration.
Focused 4 passed, full 190 passed (70.00 s).

## 03 · Resume ✓ offline

02 = a2a442d. scripts/extraction_fresh_pilot.py formerly unlinked both the database and call log,
and inferred success from extraction only. Fresh arms now reserve new directories. Verification resumes
validate frozen input, settings, fact digest, arm and call history before smoke and SQLite backup.
Use --resume-verify --arm candidate or control for paired arms. A stopped extraction is refused.
tests/test_resume.py covers interruption, outage, replay, drift and preservation. Read-only preflight
against the actual guarded arm confirmed 707 missing. On a disposable backup a synthetic verifier
answered unsupported for every missing item. All 825 keys were present, the original 118 rows were
byte-for-byte equivalent, and the second resume did no work. This measures recovery only.
Historical call log shows 40 extraction requests (1,528.6 s) and 29 successful verification responses
(249 s) plus one HTTP 400. No live resume attempted. Original launcher settings were reconstructed
from code and the frozen log, not a historical full configuration manifest.
Focused 2 passed, full 191 passed (63.84 s).

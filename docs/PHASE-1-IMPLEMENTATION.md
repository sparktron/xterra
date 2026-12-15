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

## 04 · Orchestration ✓

03 = f25276b. cli.py, stages.py, crawl.py, extract.py, verify.py, export.py and scripts/run_all.sh.
A later successful chunk ignored a failed sibling. Collection could save a truncated thread.
Source completion ignored errors and expected keys. The runner now separates blocked, failed, retryable,
incomplete, zero-yield and done, keeps local work after a block, verifies once (scoped when requested),
and checks global release readiness. xw run owns one export and checks the staged wiki and manual before
publication. Direct export refuses incomplete work. Use export --preview NEW_PATH followed by qa --preview
SAME_PATH to inspect incomplete evidence. Generated output stays isolated. Failed harvest rows require
investigation before requeue. Collection refresh and new source adapters are deferred.
Tests in test_pipeline cover mixed chunks, blocked, error, pending, missing, empty, interrupt, retry,
preview isolation and repeat run. Nine focused passed. Isolated export/QA passed in 21.27/25.73 s.
Counts unchanged from 02, 0/40 copied strings, curated folders byte-identical.
Full 199 passed (63.75 s). Fresh preview omits .gitkeep and four top-level historical review documents.

## 05 · Verification ✓ offline

04 = 652a35a. Full stock baseline export finished in 685.88 s under concurrent load. Compared to saved:
271 wiki files changed, topics 1,542 unchanged, procedures 2,266 → 2,203, pages with procedures
1,119 → 1,082, specs 894 → 876, parts 1,729 → 1,718, withheld 1,973 → 2,148. This precedes Phase 1
behavior changes. Do not attribute those differences to the new gates.

verify.py rejects malformed, omitted, duplicate and extra IDs, including decoys. After bounded retries
no new approval is stored and log records failure. Redo invalidates the selected local signatures before
the first call. llm.py validates envelopes and termination. LM Studio already rejected an explicit different
model. Missing IDs, malformed successes, truncation and other providers were gaps. New HTTP fixtures
carry explicit model and completion markers. Census, export, review and QA share validity checks.
db.py migration 2 adds verdict_identity. identity.py fingerprints claim, applicability, post scope
and chunk revision. Legacy trust starts at migration. Historical evidence cannot be reconstructed.
On a full disposable SQLite backup all six compared tables (chunks, facts, verdicts, verdict_runs,
corrections, human_decisions) matched row for row, 23,581 signatures, zero stale expected keys.
review.py binds new batches to source revisions, skips missing batches, avoids filename gaps and sends
human imports through triage. Old unsigned batches need fresh review. extract.py invalidates dependent
summary claims. Regressions in test_pipeline, test_db_migrations, test_llm_topics, test_extract_prompt,
test_extraction_v2. 19 focused passed. Representative export/QA 14.70/20.36 s, same as 04 in content.
Full 213 passed (33.86 s). Live server envelope compatibility remains untested.

## 06 · Measurements and merging ✓

05 = 90a477e. Tests in test_measurements and test_pipeline reproduced unit, ordering, sign, polarity,
context, retry, component and displacement errors before edits. extract.py compares full payloads,
limits retry replacement to matching scope and prefix, keeps distinct procedures and unions exact
parts, specs and DTC objects. export.py dedupes only punctuation/space equivalents with matching
context and uncertainty. Alternatives keep their full provenance. grounding.py checks ordered signed
measurements, ranges and explicit units. Safety prose needs evidence in a component-bearing clause.
Only a matching same-fact spec can remove the prose warning. Component recognition is a finite
vocabulary, not general language understanding.

58 focused, 234 total passed in 30.38 s. Isolated export/QA 9.42/21.62 s. Same 176 topics, 203
procedures, 77 diagrams. 231 → 234 parts after separating variants. Withheld 255 → 272. Eleven of
62 specification rows no longer pass. They include compound tire and bolt sizes, load and speed
ranges, light output, elevation, cost, component count, and inch dimensions. Hold ambiguous forms
for review. Eight foot-pound reports now carry the safety warning. List and procedure differences
reflect component checks, marks and stricter deduplication. Pending and comparison reports follow
these decisions. Curated trees identical, 0/40 strings. No performance inference from single runs.

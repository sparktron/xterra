# Phase 1 engineering record · 2026-12-15

Branch `phase-1-integrity` starts at fe0865e. The original worktree was on 5f74a78 with uncommitted
guard changes when work began. Those changes were committed independently during implementation.
After comparing the files, I rebased onto that commit. New host notes in STATUS and ROADMAP and the
untracked pipeline review are outside this series.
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

Commit 828bcee completed 01. Independently located each of 15 + 25 saved overlaps in the corresponding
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

02 = 8b29d8c. scripts/extraction_fresh_pilot.py formerly unlinked both the database and call log,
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

03 = 9c1d748. cli.py, stages.py, crawl.py, extract.py, verify.py, export.py and scripts/run_all.sh.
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

04 = 93bc0b8. Full stock baseline export finished in 685.88 s under concurrent load. Stock QA passed in 576.06 s. Compared to saved:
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

05 = ae09d1c. Tests in test_measurements and test_pipeline reproduced unit, ordering, sign, polarity,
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

## 07 · Published fields ✓ offline

06 = b83fe08. In verify.py and review.py, diagram:N asks about the URL and the classification.
An exact HTTP(S) URL token must occur in evidence. export.py applies the same gate to the topic
and report. A missing or rejected classification withholds the URL. A partial carries its own mark.
The three reviewer copies (.claude, .codex, .agents) and batch instructions agree. The source URL,
thread title, author and date are citation data. The model does not adjudicate those fields.
Topic resolution and factory facts still come from the registry and existing manual comparison path.

| Field | Evidence and uncertainty |
|---|---|
| Summary, symptom, tip, mistake, step | Existing claim, number and overlap checks, component check for safety values |
| Step list | Completeness plus every step. Alternate lists now contribute to partial counts and show their own warning |
| Part and tool | Part number plus name and notes, checks for copied text, numbers and units. Tool overlap now checked |
| Specification | Item, value, unit and mapping claim. Safety confirmation, disagreements and manual precedence retained |
| DTC | Existing compound claim includes advice. Each selected value inherits uncertainty from its contributing records. Mixed CSV rows and partial advice both marked |
| Conditions and outcomes | Grounding includes copied text, numbers, units and duration. Existing kind and post claims retained |
| Metadata | Applicability, platform, difficulty and time claims. Check free text, propagate partial applicability in interchange |
| Diagnostics | Source references and controlled reasons. Local evidence remains in SQLite |

QA rebuilds models and checks the rendered files. Independent checks also inspect cited evidence
for notes, tools, DTC values, conditions and diagram URLs. Added adversarial tests to test_pipeline.py.
pytest now includes the checkout root for script imports. The main database still has the same
table hashes. The new contract expects 23,915 keys. 1,334 are missing (1,328 diagrams + six
previous gaps), six decoy failures remain. Legacy signatures cannot establish historical freshness.
No bulk verification was started.

The separately completed guarded arm now has 825 two-pass verdicts (400 supported, 259 partial,
166 unsupported), 286 decoys and zero accepted. Both preflight and normal resume returned zero with
no work. A separate isolated export and QA passed, 105 routed facts out of 125, 30 topics, three DTC
rows, 103 withheld and 199 partial items. These are historical host verdicts. They do not validate the
new HTTP client. The guarded arm had no diagram claims.

### Paired replay, identical 310-fact selection

| Output | Stock | Phase 1 | Explanation |
|---|---:|---:|---|
| Topics / routed facts | 176 / 309 | 176 / 309 | No job or generation changes |
| Procedure lists | 203 | 203 | Added alternate warnings, checked each step |
| Summaries | 283 | 281 | Grounding lost three entries and closer matching separated one variant |
| Tips / mistakes | 362 / 49 | 362 / 49 | Wording variants kept and safety marks reapplied |
| Tools | 197 | 199 | Six variants separated and four entries withheld on measurement checks |
| Parts | 231 | 229 | Three net new variants at 06, five withheld at 07 |
| Specifications | 62 | 51 | Eleven unsupported or ambiguous measurements, detailed in 06 |
| Diagrams | 77 | 0 | 86 candidates lack new classification or exact links, including prior duplicates or exclusions |
| Items marked partial | 692 | 781 | Alternate procedures now included, with changes to parts and lists |
| Withheld items | 255 | 368 | +86 diagram, +11 spec, +6 part, +4 tool, +3 step, +3 summary |
| Historical overlap strings present | 40 | 0 | Local diagnostics separated from every output model and report |

A QA-only tamper test initially accepted all five introduced errors. Adding independent checks also
found two real tool records that passed the first exporter revision. One lacked a matching unit,
the other a grounded range. Tightened the exporter, tested positive versus negative values in prose,
unitless ranges and explicit engine oil quantities. These conservative checks can lose useful variants.
The row counts describe inclusion, not the accuracy of advice. No DTC rows exist in the v1 sample.
The guarded arm and the mixed-verdict fixture cover that path.

The final comparison found 184 changed files, including 112 topic models and 52 topic pages.
The remaining changes include questions (three Markdown and three JSON), diagrams (two of each), conflict
reports (two of each), and the paired interchange, manual and pending
reports. One time estimate lost its metadata provenance because the range lacked a match. New JSON
shapes include a partial flag for diagram entries and partial_fields for DTC advice. Consumers must
read the new shape. Both curated directories matched the original bytes. All 40 strings were
present in the stock sample and absent from the new wiki and models. Ten focused and 242 offline
tests passed (189.07 s full) with only the package src on PYTHONPATH.

Representative export/QA elapsed 1m13.191s/2m53.134s. Both passed. Wall times include concurrent tests and variable host load.

07 = f12825b.

## Follow-up validation

Additional failure probes showed that standalone extraction could exit zero on outage, standalone
collection could leak a fetch exception, and a schema fallback could silently omit reasoning_effort.
cli.py now propagates standalone stage failures, measures discovery and harvest, omits an extra global
readiness scan and refuses production publication with local verification disabled. llm.py keeps
reasoning off through schema fallback. Unsupported servers fail closed. The only settings.yaml change
is a comment. See tests/test_pipeline.py, test_llm_topics.py, test_resume.py and test_db_migrations.py
for standalone failures, failed staged QA, configuration drift, incomplete extraction, fallback and
version 1 decisions and corrections surviving migration and reopen. The production DB has zero durable
human decisions, so this last case needs a synthetic fixture.

The guarded copy exported in 6.25 s and passed QA in 9.29 s, identical to the previous preview.
The host smoke script reached the preflight and stopped at localhost:1235 (EPERM). NVIDIA driver
access was also unavailable. Independent fixture ingestion produced two chunks. No new inference,
server-side timing comparisons or crawling. Ten focused tests passed in 13.83 s.
Final suite passed 250 tests in 192.32 s on Python 3.10.12. The follow-up suite ran in a disposable
checkout and its code, configuration, prompts, scripts and tests were compared with the branch.

## Reproduce the checks

Use this setup in Bash from the parent checkout with the local environment installed. After
importing the branch into another worktree, point `impl` at that worktree. Use an idle database.
Temporary folders contain private snapshots. Keep them outside the public tree.

```bash
set -eo pipefail
cd /home/mythos/repos/xterra
base=$PWD
impl=$base/data/phase1-checkout
export PATH="$base/.venv/bin:$PATH" PYTHONPATH="$impl/src"
work=$(mktemp -d)
echo "$work"
(cd "$impl" && pytest)
xw --root "$base" census > "$work/before.json"
python -u "$impl/scripts/extraction_fresh_pilot.py" --resume-verify --check-only
```

The exact historical resume command now exits without inference. Use it only for this frozen arm.
A new pilot must use a new directory. For a paired pilot pass its directory and specify
`--arm control` or `--arm candidate` with `--resume-verify`.

```bash
cd /home/mythos/repos/xterra
PYTHONPATH="$PWD/data/phase1-checkout/src" .venv/bin/python -u data/phase1-checkout/scripts/extraction_fresh_pilot.py --resume-verify
```

### Isolated representative replay

This selection includes all 33 threads associated with the 40 historical overlaps. Keep the original
saved rejection models for the exact string check. After regeneration those examples may no longer
be present in the historical file locations. The verifier runs only on explicit request.

```bash
mkdir "$work/data"
cp -R config prompts facts wiki "$work/"
cp -R data/fsm_text data/fsm_img "$work/data/"
python - "$work" <<'PY'
from pathlib import Path
import sqlite3, sys
from xw.config import Config
root = Path(sys.argv[1])
cfg = Config.load(root)
assert cfg.db_path.resolve() == root / "data/xw.sqlite"
assert cfg.wiki_dir.resolve() == root / "wiki"
threads = (22,25,52,83,167,179,200,236,373,501,535,559,588,626,746,755,762,852,856,
           904,1089,1237,1278,1424,1476,1684,1686,1851,1890,1941,2070,2125,2218)
with sqlite3.connect("file:data/xw.sqlite?mode=ro",uri=True) as src, sqlite3.connect(cfg.db_path) as dst:
    src.backup(dst)
    dst.execute(f"DELETE FROM facts WHERE thread_id NOT IN {threads} AND id%50!=0 AND id NOT IN (3548,1590)")
    for table in ("verdicts","verdict_runs","decoy_checks"):
        dst.execute(f"DELETE FROM {table} WHERE fact_id NOT IN (SELECT id FROM facts)")
    assert dst.execute("SELECT count(*) FROM facts").fetchone()[0] == 310
PY
time xw --root "$work" export --preview "$work/view"
time xw --root "$work" qa --preview "$work/view"
for g in first-gen second-gen; do
    diff -qr "wiki/$g/vehicle" "$work/view/wiki/$g/vehicle"
done
python - "$work/view" <<'PY'
from pathlib import Path
import json, sys
xs = [i["text"] for p in Path("data/model").glob("*/reports/open_questions.json")
      for i in json.loads(p.read_text())["withheld"] if i["why"].startswith("verbatim")]
assert len(xs) == 40
for path in Path(sys.argv[1]).rglob("*"):
    if path.suffix in (".md", ".csv", ".json"):
        text = path.read_text()
        assert not any(x in text for x in xs), path
PY
```

For the stock comparison use another fresh work directory, repeat the backup and selection, then
use the fe0865e package on PYTHONPATH for `xw --root "$work" export` and `xw --root "$work" qa`.
Compare wiki and data/model separately. The old export does not support --preview.
For a full migration dry run omit the DELETE statements and sample assertion. Compare ordered rows
of the six state tables listed in 05 before and after opening the copy with xw.db.connect.


### Remaining host check [Unverified]

The following script copies the configuration, prompts and factory inputs into a private temporary
workspace, checks paths, reasoning and consensus, runs `xw doctor --smoke`, ingests a two-chunk
fixture, runs extract and verify, checks for nonzero claims and decoys, then exports and checks a
preview. It prints the working directory. No crawling is involved.

```bash
cd /home/mythos/repos/xterra
bash data/phase1-checkout/scripts/phase1_smoke.sh "$PWD"
```

After importing into a separate checkout, run its scripts/phase1_smoke.sh with the original project
directory as the first argument. The script uses that directory's venv, configuration and manual cache.
If a server refuses the reasoning-off parameter, investigate the server configuration.

### Outstanding and subsequent work [Inference]

Begin Phase 2 offline work on job identity, evidence and traceability after branch review. Keep
production publication, additional crawling and bulk extraction on hold. The saved reports still expose
40 copies. No search index was present to rebuild. Future search inputs should come only from reviewed
public models. Current checks do not establish historical correctness of legacy judgments, semantic
equivalence of new candidates or measured GPU throughput. Review conservative exclusions, keep human
corrections and check citations in their original contexts. Phase 2 should address post identity,
orphan outcomes and valid application-specific comparisons. Deferred performance work includes
eliminating repeated full coverage scans. Cross-directory crash-atomic release is still out of scope.

## Commit index

| Task | Commit | Offline suite |
|---|---|---:|
| 01 Census | 828bcee | 189 |
| 02 Public output | 8b29d8c | 190 |
| 03 Resume | 9c1d748 | 191 |
| 04 Stage completion | 93bc0b8 | 199 |
| 05 Verdict validity | ae09d1c | 213 |
| 06 Measurement and variants | b83fe08 | 234 |
| 07 Published fields | f12825b | 242 |
| Follow-up | 6814e1e | 250 |

The transport bundle includes the implementation series and this record. After review, use Git
from a writable host to import the branch without switching the active checkout or changing master.

```bash
cd /home/mythos/repos/xterra
git bundle verify ./xterra-phase-1.bundle
git fetch ./xterra-phase-1.bundle refs/heads/phase-1-integrity:refs/heads/phase-1-integrity
git log --oneline fe0865e..phase-1-integrity
```

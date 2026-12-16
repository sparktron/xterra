# Xterra crawl-to-wiki review and implementation plan

**2026-12-15 · [Inference] Recommendations and estimates.** Counts below come from the local snapshot. Replays and synthetic failures are identified separately. Individual repair instructions have not been validated.

## Decision

**Hold the full re-extraction and crawl expansion.** Keep the raw cache and SQLite. First contain publication errors and make incomplete runs resumable. Then assign jobs deterministically, keep evidence tied to the person who supplied it, and evaluate the actual pages. A larger crawl today would add to 1,520 pending chunks while the default path still selects v1.

The most useful immediate experiment needed no model calls. In a copy of the completed attribution pilot, deriving category from a unique exact job title within its generation recovered 12 of 22 unrouted records. It restored the only procedure eligible to appear, still marked partial. The other procedure failed completeness and stayed withheld. Do this **before** paying for another corpus-wide pass. A valid job ID still needs a relevance check.

**Start with tickets 01, 02, 03 and 08.** They cover the audit baseline, public report leak, interrupted verification and job assignment. Estimated effort is **15–27 engineer-hours**. The full backlog is **124–215 engineer-hours**, including the first batch. Model runtime and large-scale manual review are additional.

| Phase | Work | Estimated hours |
|---|---|---:|
| 1 · 01–07 | Publication integrity, recovery and verifier failures | 35–61 |
| 2 · 08–14 | Collection, attribution, job routing and manual evidence | 45–77 |
| 3 · 15–21 | Performance, useful pages, evaluation, rollout and expansion | 44–77 |

## What the project produces today

Reviewed the working tree based on `5f74a78` on `step6-fresh-pilot`, including the in-progress guard, pilot script and tests. The main database, pilot arms, stored models and tracked wiki are different artifacts. Counts below distinguish them.

| Stage | Observed in the main snapshot | Interpretation |
|---|---|---|
| Collection | 2,560 fetch rows, all HTTP 200 with files present, all from the two XterraNation sources. 47 additional threads under manual ingest. | The New X, Nissan Frontier Forum and ClubFrontier each show `done` with zero threads under that source ID. This does not count pages saved under manual ingest. |
| Thread queue | 2,397 threads. 846 extracted, 1,505 fetched, 46 errors, zero queued. All 46 errors begin with `RemoteProtocolError`. | An empty fetch queue hides failed work. Error rows are outside the harvest query. |
| Chunks | 2,584 total. 998 done, 66 irrelevant, 1,520 pending. Pending by source is 1,034 first-gen XterraNation, 482 second-gen XterraNation and 4 manual. | Preserve the distinction between untouched inputs and the 1,064 already processed. No new network access is needed to start evaluation. |
| Extraction | 3,110 v1 facts from 813 threads. No structured DTC entries or fact-level post citations. Both forum DTC CSVs are header-only. | The v2 prompt and guard exist in pilots. Effective normal configuration still defaults to v1. |
| Verification | 22,587 claims from `claims_for_fact`, six without a local verdict, all on fact 3548. Local verdicts include 11,492 partial. Of 2,881 local completeness verdicts, 12 supported, 2,466 partial, 402 unsupported and one decoy failure. | Count expected claim keys and required passes. Counting verdict rows includes legacy or sentinel keys. |
| Review | Of 633 locally supported claims also reviewed by Claude, 396 approved, 165 rejected, 72 referred to a human. 119 accepted corrections and 27 pending. No saved human decisions in this snapshot. | The reviewed subset is selected and cannot establish a population error rate. Rejection and uncertainty need separate metrics. Test human carryover with fixtures. |
| Factory comparison | Manual check passed for 16 text-verified and 3 human-verified entries. All 894 saved forum specification entries carry the owner-reported comparison. All 25 rows in the second-gen pending comparison report have insufficient evidence. | Zero recorded conflicts says little about agreement when no displayed value has an applicable comparison. The 894 include non-safety items. |

### Page quality

Counts from saved topic JSON under `data/model/<generation>/<category>/`, excluding reports, curated pages and Known facts. A seed match means the generation, category and slug exist in the registry. A missing match does not by itself mean the information is wrong.

| Measure | First gen | Second gen | Total |
|---|---:|---:|---:|
| Generated topic pages | 486 | 1,056 | 1,542 |
| Configured jobs with a generated page / configured jobs | 33 / 58 | 50 / 62 | 83 / 120 |
| Pages outside the seed registry | 453 | 1,006 | 1,459 |
| One listed thread | 442 | 975 | 1,417 |
| No body content or guide link | 24 | 31 | 55 |
| Summary only | 19 | 30 | 49 |
| Pages with a procedure | 339 | 780 | 1,119 |
| Primary procedure marked partial | 338 | 775 | 1,113 |
| All procedures, including alternatives | 692 | 1,574 | 2,266 |
| Procedures without a partial mark | 1 | 5 | 6 |

A page counted as empty has no summary, symptom, tip, mistake, tool, part, spec, procedure, diagram or field note. Example [first-gen fuel pump and sending unit issues](../wiki/first-gen/diagnostics/fuel-pump-and-sending-unit-issues.md). It still has a heading, warnings and a source. One second-gen thread appears on 41 pages. The 118 pages labelled community consensus count contributing threads and opening authors. On 110 of them no individual list item, part or specification cites multiple threads. That diagnostic does not test semantic agreement between procedures. The label currently describes page breadth.

### The saved wiki is behind the database

The standard `xw qa` run took 13 min 8 s and returned **272 violations** against the saved tree. They comprise 263 topic model mismatches, four conflict report differences, two interchange models, two open-question models and one index. These count disagreements between artifacts. They do not measure factual accuracy. The accelerated check independently returned the same total and passed after isolated regeneration. The main database replay routed 3,107 of 3,110 facts to 1,542 pages. It differed from the tracked wiki in **271 files** (97 first gen, 174 second gen). The separate JSON comparison found 263 topic models with changed metadata. Of the changed topics, 55 differed in procedures, 84 in prose lists and 31 in specifications. These sets overlap. For example, the first-gen ABS page picks up a reviewed tip. Inspect the diff before any publication.

| Measure | Saved | Database replay |
|---|---:|---:|
| Empty topics | 55 | 55 |
| Summary-only topics | 49 | 58 |
| Topics with a procedure | 1,119 | 1,082 |
| Unmarked primary procedures | 6 | 6 |
| Displayed forum specifications | 894 | 876 |
| Withheld items in the two reports | 1,973 | 2,148 |
| Items flagged for verbatim overlap | 40 | 40 |

The replay is an audit artifact. It did not replace the working wiki. The performance experiment and validation method are documented at the end.

### Experiments on saved inputs

**Pilot replay.** Used separate SQLite backups, generation-specific registries, the current gate and `qa.check_wiki`. No prompts, post text, verdicts or verification thresholds were changed. The second replay changed only category when exactly one seeded title matched within the source generation. All replayed trees passed wiki checks. A passing tree can still be incomplete.

| 30-chunk arm | Facts | Routed before → after | Exact title, wrong category | Still unmatched | Pages before → after |
|---|---:|---:|---:|---:|---:|
| Attribution, completed | 141 | 119 → 131 | 12 | 10 | 31 → 35 |
| Guarded, verification interrupted | 125 | 105 → 114 | 9 | 11 | 30 → 34 |

The completed arm spent verdicts on 146 claims across the 22 unrouted facts. Of these, 86 belonged to the 12 category mismatches. Both step-bearing records, 3564 and 3565, named the listed armor job under repair instead of mods. Only 3565 rendered after reassignment. The original export produced seven unique DTC rows, zero procedures and a single diagnostics page with 24 summaries and 35 report-detail entries. This explains why a pre-export score can overstate reader-visible results. Do not count a reclassified record as a correct match until a reviewer checks job relevance.

**Guarded arm.** Only 14 of 125 facts received any local verdict. There were 118 verdicts against 825 expected claims, leaving 707 missing. In isolation, 26 of its 30 topic pages were empty, yet wiki checks passed. This is a failure simulation for release readiness. It says nothing about quality after completion. The [existing pilot history](STATUS.md) reports grouped verification saved 18% wall time but changed 284 of 842 verdicts, with observed false upgrades and losses. Keep the current per-fact evidence boundary.

**Cached parser replay.** Reparsed the first 200 one-page, fetched or extracted threads by ascending thread ID with a matching fetch file. Of 1,624 parsed posts, 309 were absent from rebuilt chunks, all below the configured 60-character threshold. Of those, 44 contained a digit and three matched a narrow correction, code or unit pattern. This ordered sample measures filtering. The number of lost repairs remains unknown. Include short answers and tail chunks in a labelled test before changing the threshold.

## Defects and failure paths

The severity below is a recommendation. “Observed” refers to stored artifacts or replay. “Probe” means a synthetic input reproduced the behavior. “Code” indicates a reachable branch identified by inspection, without a claim that it affected live content.

### Release blockers

1. **Rejected text is copied into the tracked wiki.** Observed in both generation-level `open_questions.md` files. [export.py](../src/xw/export.py) truncates dropped claims to 160 characters in `build_page_model`, then `render_questions_model` prints them. All 40 entries rejected for verbatim overlap (15 first gen, 25 second gen) still contained a matching 12-word run in the tracked report. The reports contain 1,973 withheld items overall. QA reproduces the same report. Keep diagnostic text local and test every public output, including future search documents. No finding here establishes external distribution.
2. **A failed model run can look complete.** Observed and code. [verify.py](../src/xw/verify.py) breaks on consecutive failures and returns a count. [cli.py](../src/xw/cli.py) checks queued threads and chunk state, omitting missing verdicts and thread errors, then exports. [The pilot](../scripts/extraction_fresh_pilot.py) returns success based on chunk states alone. Repeating `--guarded` deletes the arm and clears the call log. It is not a resume command. In [extract.py](../src/xw/extract.py) a later successful chunk can mark a thread extracted despite an earlier error. A run that encounters a block also skips that source's local stage.
3. **A verifier can skip every decoy.** Probe. A fake responder returned only the real claim as supported on both passes. `_judge` counted zero accepted decoys and returned supported. Duplicate IDs overwrite prior entries. Missing, malformed and contradictory answers need a failed-call path distinct from a valid unsupported judgement. `load_rows` reads local verdicts without checking `verdict_runs`, so raising the required count and stopping verification partway leaves old verdicts available for export.
4. **Unsafe near-duplicate merging.** Probe. `export._dedupe_marked` merged otherwise identical instructions containing `40 in-lb` and `40 ft-lb`, retained the first wording, combined citations and cleared its partial mark when the second was supported. `_similar` also matched an affirmative instruction to its negation. The v2 `is_repeat` probe discarded an otherwise identical experience with a different job and condition. Its payload omits applicability, conditions, links and duration. `_carry_over` ignores units in its spec key and matches parts by name alone.
5. **Evidence can change owners or scope.** Observed, probe and code. In the completed pilot 75 of 141 facts cited replies without post 1. `load_rows` supplies `threads.author` to corroboration even for replies. Three rendered “Worked” notes (3576, 3619, 3660) had unsupported summary, kind and post claims. Their outcome verdicts were supported separately. The notes lack their supporting context. The actual repair outcomes remain unknown. `post_bodies` only recognizes headers with “by”, so a probe selecting post 1 also included an anonymous post 2. Invalid references are cleared and verification falls back to the entire chunk. The XenForo parser captures `post_id`, but chunking stores only an ordinal. `verify` strips post labels when joining bodies. A bare outcome claim does not identify the action or owner.
6. **Value and citation checks have blind spots.** Probe and code. [grounding.py](../src/xw/grounding.py) treats `4.0 L` as displacement even in explicit fluid prose. An unknown unit such as `MPa` passes `unit_grounded` against the same numeral in `psi` because the unit is unrecognized. `loose` accepts a number/unit pair appearing in any published spec on the page, even for a different component. `diagram_links` go to pages and reports on substring presence without a verifier claim. DTC rows use one partial flag for all advice, so a supported mention can clear the mark for different partial advice. No claim is made that the synthetic values occur in the wiki.

### Data loss, waste and maintainability

7. **Discovery has no effective refresh cycle.** Code. [fetch.py](../src/xw/fetch.py) returns URL hits, including 404/410, with no expiry. Discovery never requests refresh. The frontier is in memory. Listing seeds consume the same cumulative budget as article pages. Links from thread stubs and next-page controls lack the same host check used for subforums and redirects. A shared rate counter crosses hosts. A mock produced three 429s on one source then a single 503 on another, immediately classified as the fourth consecutive response. Both fetch counters stayed zero. One logical fetch may involve several requests. Preserve immediate refusal handling and the existing access policy.
8. **No-work and successful acquisition share a status.** Code and observed. [sources.yaml](../config/sources.yaml) enables a generic ClubFrontier adapter with no explicit URLs. Generic discovery returns no threads. The CLI does not distinguish empty parse, stale cache, source without inputs or a real completed queue. [DOMinatrix](../scripts/dominatrix/crawl_and_import.py) has a separate target registry and gives manual import instructions. The prior investigation reported zero usable New X pages. This review did not test current site accessibility.
9. **Harvest and import lose information silently.** Code and probe. [crawl.py](../src/xw/crawl.py) can store a thread as fetched after a later non-200 or the configured page limit. No visited-page set or stable post deduplication. Short replies and small trailing chunks can disappear. [ingest.py](../src/xw/ingest.py) returned the existing ID after a changed document was supplied for an extracted thread, leaving the first text intact. For a partially processed thread, deleting pending chunks and inserting by position with `OR IGNORE` can mix revisions. Multiple paths can share one CLI URL.
10. **Procedures and outcomes lose context.** Code. [extract.py](../src/xw/extract.py) hardcodes second generation in guide and summary calls. A retry can replace the longest procedure with a longer one for a different job. Guide processing can combine distinct jobs or attach steps to the first fact when no initial procedure exists. Splitting a long write-up creates separately judged fragments. The verifier sees a generic “this fix worked” claim and may have no action anchor. These are testable mechanisms, not a measured explanation for all partial results.
11. **Review identity is incomplete.** Code. [review.py](../src/xw/review.py) checks stale text only if the original batch contains the ID. Missing batches or unexpected IDs can bypass that comparison. Batch filenames use file count, which can collide after a gap. Import with `--by human` writes verdicts without the durable decision path in [triage.py](../src/xw/triage.py). `resummarize` drops summary verdicts while `kind` and `posts` claims also embed the old summary. Review excerpts and corrections need the same post scope as extraction. Retain the existing human precedence and corrected-list checks.
12. **Two paths decide manual applicability.** Code. [spec_compare.py](../src/xw/spec_compare.py) handles canonical items. [known_facts.py](../src/xw/known_facts.py) repeats special oil logic and stores thread-specific editorial observations in code. [torque_reference.py](../src/xw/torque_reference.py) overrides comparisons by spreadsheet cell for A5 and G37. [manual.py](../src/xw/manual.py) checks numeric occurrence on a printed page without binding the component to that row, and checks file presence for human-reviewed images. Disputes key on equal tuples of years, missing a shared year in overlapping sets. Do not infer an application merely to improve match counts.
13. **Reruns repeat expensive work.** Code and timing probe. `cmd_run` calls global verification after each source, even with `--source`. Both extract and verify read all candidate rows before enforcing limits. Neither reserves work between concurrent consumers. [run_all.sh](../scripts/run_all.sh) exports a second time after `xw run`. [topics.py](../src/xw/topics.py) scans a growing list, repeatedly scoring the same fact for topic, diagram, interchange, source and review reports. In a scratch export with a resolution cache, 7,946 of 9,696 calls reused a key. Even then 108.6 of 175.8 seconds were spent resolving first occurrences. The timings came from a single instrumented run under shared load. The v1 registry mutates while resolving, so an early cached decision may differ from later resolution. Prefer one explicit mapping per fact with parity tests.
14. **QA checks agreement with the generator more thoroughly than reader usefulness.** Code and replay. [qa.py](../src/xw/qa.py) rebuilds models with exporter logic. Some independent checks use all chunks in a thread. Wrong-author context, unsupported parent claims, rejected text in reports and empty topics can all survive. The model includes withheld material. Search must consume an explicit public projection. The external private site preview was outside this repository review.

## Ordered implementation backlog [Inference]

Each row is a reviewable work item. Model and reasoning effort refer to the **coding agent**. A = `gpt-6.3-astra`, S = `gpt-6.2-sol`. Estimates are engineer-hours for implementation, local tests and review with agent assistance, excluding unattended inference, network delays, extensive manual annotation and deployment. Sequence by ID unless the dependency column permits earlier work. This review changes documentation only.

### Phase 1 · Contain publication errors and protect pilot work

| ID | Depends on | Model / effort | Hours | Change and acceptance check |
|---|---|---|---:|---|
| 01 | — | S / medium | 3–5 | Add a read-only census and frozen replay manifest. Record code revision, config fingerprint without secrets, prompt/schema hashes, actual served model, source hashes, manual version, expected claim keys and output hashes. Reproduce the stage counts and separate old snapshots from current DB state. |
| 02 | 01 | A / high | 4–8 | Split local diagnostics from public reports. Render issue type, job, safe source reference and reason code only. Keep excerpts, generated rejects, raw errors and contact details out of Markdown, JSON, CSV and search. Add a sentinel for an unsupported claim and a 12-word copy. Confirm all 40 observed overlaps disappear from regenerated reports and local reviewers retain the evidence. |
| 03 | 01 | S / high | 4–7 | Add pilot `--resume-verify` using immutable run IDs, backup, sample/config checks, append-only logs and missing-key accounting. Explicit fresh runs get new destinations. Refuse incompatible resume before modifying files. Interrupt after 14 facts, resume, verify 825/825 current keys for this frozen arm, preserve earlier verdicts and exit nonzero on incomplete verification. |
| 04 | 01, 03 | A / high | 6–10 | Return structured stage results. Distinguish blocked, zero-yield, partial fetch, retryable, failed and complete. Scope verification by selected work or perform one global pass. Do not silently publish after failure. Keep explicit partial previews isolated. One export owner, one QA run. Test model outage, source failure, mixed chunk errors, cancellation and a second no-op run. |
| 05 | 01 | A / high | 5–9 | Validate verifier IDs and required responses including every decoy. Retry invalid calls within bounds, then withhold and record failure. Bind local verdicts to claim text, evidence revision and pass count. Invalidate changed dependent claims. Test omissions, duplicate IDs, stale pass counts, malformed success envelopes, truncation and wrong model. Preserve two-pass consensus and existing decoy rejection semantics. |
| 06 | 01 | A / xhigh | 7–12 | Tighten measurement and duplicate checks with regression tests first. Compare ordered signed values, units, ranges, vehicle, job, conditions, duration, negation and action. Keep conflicting variants separate, including part numbers. Bind safety prose to the right evidence and component. Unknown units wait for review. Test displacement versus explicit fluid volume plus all four synthetic merge and unit probes. |
| 07 | 02, 05 | A / high | 6–10 | Audit all output fields. Add diagram classification claims and review keys, enforce exact source URL membership, check numbers and overlap in part notes, tools, DTC advice and conditions. Carry uncertainty per advice item and alternate procedure. Reject a mixed supported/partial DTC row that loses a warning. Keep lists index-aligned and the three reviewer instruction copies synchronized. |

**Exit gate.** No rejected sentinel reaches a public artifact. A failed or stale run cannot replace the previous release. Resume preserves evidence, and adversarial measurement and decoy tests pass. The historical guarded arm may be finished as a baseline under its frozen settings. Never combine verdicts from incompatible prompt or policy versions into a new benchmark.

### Phase 2 · Make each source, post and job traceable

| ID | Depends on | Model / effort | Hours | Change and acceptance check |
|---|---|---|---:|---|
| 08 | 01 | S / high | 4–7 | Use a stable generation-scoped job ID with registry-owned category and slug. Accept unique exact same-generation titles for legacy v2, quarantine ambiguous or unknown matches, and retain the proposed category for audit. Replay 119 → 131 and 105 → 114 routed facts. Check 3565 stays partial and 3564 withheld. Never use fuzzy matching as authority for v2. |
| 09 | 04 | S / high | 6–10 | Unify source validation and per-host policy. Enforce configured contact before live collection, validate seeds, stubs and pagination, throttle/count physical requests and isolate backoff. Add expiring listing and negative caches, conditional refresh where available, separate listing/harvest budgets and persistent next-page state. Test two hosts, stale listings, missing cache, pagination cycles, challenges and immediate 401/402/403 stops. |
| 10 | 04, 09 | A / high | 8–14 | Add ordered SQLite migrations for page snapshots, thread revisions and normalized posts with original ID, ordinal, author, permalink, date and body hash. Reuse the same path for saved files and fetched pages. Retry transient failures with bounded delay and explicit terminal reasons. Keep refusal states separate. Test changed input, missing middle page, 15-page limit, duplicate posts, two files/one URL and idempotent replay. |
| 11 | 10 | A / high | 6–10 | Build chunks from stable spans. Preserve short corrections, negative outcomes, codes and measurements. Retain tail content or assign a logged exclusion reason. Keep split guide parts ordered and distinguish opening author from replies. Replay the 200 cached threads and label the omitted subset. Require all labelled critical replies retained, with token and duplicate costs reported. |
| 12 | 05, 10, 11 | A / xhigh | 9–15 | Use one evidence selector for extraction, verification, corrections, review, export and independent checks. Separate absent, invalid and ambiguous citations. Keep speaker boundaries and bind outcomes to a specific action and supporting posts. Unknown author does not count as independent. Test one respondent in two threads, an anonymous post boundary, invalid references and all three orphan outcomes. |
| 13 | 05, 12 | A / high | 5–9 | Bind review files to a batch ID, claim hash and evidence revision. Reject missing or mismatched items, use collision-free filenames, and persist human imports through the triage decision service. Test re-extract, revised evidence, corrected lists, resummarize, undo, and reviewer precedence. Account explicitly for all 119 accepted and 27 pending corrections. |
| 14 | 06, 08, 12 | A / high | 7–12 | Unify factory comparison on component, measure, variant, applicable year and evidence. Move case-specific notes to cited data with input hashes. Detect overlaps by year without extending coverage. Keep spreadsheet and drawing candidates separate. Test neighboring table cells, differing variants, owner measurements and a changed A5/G37 input. Retain all 19 checked entries. |

**Exit gate.** Trace a sample from raw file through post, chunk, claim, verdict, job, page and citation in both directions. Require a named reason for every exclusion. Prove same-author and unrelated-component examples cannot create consensus. Refresh only authorized inputs, never retry a blocked site through another collector.

### Phase 3 · Improve usefulness before spending GPU time at scale

| ID | Depends on | Model / effort | Hours | Change and acceptance check |
|---|---|---|---:|---|
| 15 | 04, 08 | S / high | 5–9 | Profile stage time, SQL rows, calls, tokens and peak memory. Use a deterministic job assignment per fact, indexed queues and SQL limits. Defer unmatched jobs before verification while retaining a requeue path. Use a single writer or transactional leases. Compare every pre/post model and rendered file on a frozen snapshot. Explain every difference. |
| 16 | 08, 11, 12 | A / high | 8–14 | Fix generation context in secondary prompts and pass labelled evidence into verifier requests. Keep guide fragments ordered, forbid unrelated retry merges, validate step completeness against the full guide. Flag literal DTC and engine candidates missing from structured output for targeted retry. Include the lost UCA procedure in chunk 1651, post 21 and one first-gen guide. No invented step, outcome or code may be promoted to improve recall. |
| 17 | 08, 12, 14 | A / high | 9–15 | Build one page per approved job. Group distinct variants by application and condition. Show source-specific action, outcome, warnings and citations together. Separate manual facts and field notes, preserve guide links, withhold empty topic bodies, and keep unassigned items in a private queue. Demonstrate three multi-source jobs and curb the 24-summary example without deleting dissent. |
| 18 | 05–08, 12–17 | A / xhigh | 7–12 | Freeze an independent, thread-disjoint holdout before tuning. Score two runs on identical inputs plus the holdout through actual export. Record per-stage losses, all wrong examples by risk, reviewer agreement and cost. Test whether narrower retrieval or same-evidence batching helps only after baseline accuracy is known. Release criteria below. |
| 19 | 02, 04, 07, 17 | S / high | 5–9 | Publish from a staged manifest. Validate pages, JSON, supporting files, links, generated headers, guide paths, and public search input together. Preserve curated content. Test interruption during model and wiki moves, stale files, a missing header and a rejected-text sentinel. Compare exact content hashes after a second identical run. |
| 20 | 13, 18, 19 | A / high | 6–10 | Run a canary and then a shadow v2 rebuild. Keep old files and DB until review. Report mapped, deferred, dropped and published counts by reason, corrections replayed, missing verdicts and changed URLs. Promote only after end-to-end QA and a restore rehearsal. Activate v2 explicitly and reconcile README, AGENTS, roadmap and status. |
| 21 | 09, 17, 20 | S / medium | 4–8 | Rank future collection by missing jobs, unanswered disputes and independent sources. Trial one permitted source at a time. Carry measured yield through to usable pages. Retain saved-file import. Require a real post, evidence citation and useful gated contribution before expanding DOMinatrix or enabling another adapter. |

### Suggested boundaries for refactoring

Keep the CLI, SQLite, raw cache, ordered migrations and offline test suite. Avoid a wholesale rewrite. Introduce these seams as the corresponding tickets land.

- **Work state (03–04, 09–11, 15).** A run manifest owns stage outcomes. A snapshot is a set of page hashes and post IDs. A chunk is a versioned selection of spans. Store attempts separately from completion. Use unique work keys for revision, extraction profile and chunk. Fetch state cannot authorize publication.
- **Evidence and claims (05–07, 12–14).** A typed claim specifies its key, exact text, evidence IDs, deterministic checks, review eligibility and dependencies. Validate every public field against this registry. Keep QA's independent source and format checks. Avoid a single shared predicate that can approve its own bug.
- **Job assembly (08, 15–17).** Resolve one generation-scoped ID, then build variants and comparison rows. Strip model-created titles from public navigation. Keep a versioned mapping from old URLs to reviewed destinations. Preserve unmatched cases for later assignment. Compare count and content of legacy variants before retiring paths.
- **Publication (02, 17, 19–20).** Split the large exporter along existing boundaries into policy, job assembly, report builders, pure renderers and staged publishing. Public output has an allowlist. Private rejection reasons and snippets remain under ignored data paths. The site consumes the public projection only.

## Evaluation and rollout [Inference]

**Local model profile.** For comparable pilot runs use the existing `huihui-qwen3.5-27b-abliterated` identifier in LM Studio, reasoning off, output cap 12,288, timeout 600 s, zero extra JSON retries for benchmarking, two verification passes with decoys. Verify served model and effective parameters, including fallbacks, for each stage. These settings describe the pilot. Live availability remains unverified. Separate model selection from software changes. Keep the rejected grouping implementation off.

**Proposed acceptance criteria.** Agree on a fixed scoring sheet before opening the holdout. The 30 development chunks were selected for difficult cases. Do not extrapolate their error rate or throughput to the corpus.

| Question | Test and decision |
|---|---|
| Are the right facts routed? | Use at least 60 new threads, balanced by generation and stratified across guides, diagnostics, values, conflicting replies, short answers and irrelevant controls. Record expected job or abstention, author/post, key details, outcome, warning and final destination. Review at least 100 assignments if available. Target ≥95% correct job among assignments, report abstention and recall separately. Report numerators, denominators and uncertainty, including by generation. |
| Are outcomes and values trustworthy? | Inspect every published success, safety value, dispute and proposed factory match in the panel. Stop for any wrong owner, unsupported success, inflated consensus, missing safety mark, wrong application or suppressed disagreement. Zero observed errors in a panel is limited evidence. Maintain adversarial fixtures for each defect. |
| Is the resulting page useful? | Count expected guide steps and precautions retained in order, complete eligible procedures, codes as actual table entries and conditional alternatives. On the development set, meet or exceed 10/16 labelled code occurrences at extraction and separately measure their published coverage. Require no empty topic pages and a reason for every lost record. For a missed procedure, inspect parse → chunk → extract → route → verify → render before changing prompts. |
| Is a faster version worth it? | Compare paired end-to-end wall time, p50/p95 latency by chunk size, prompt/completion tokens, retries and useful published claims per GPU-hour. Hold correctness gates fixed. Reject a speedup with lost safety evidence or worse outcome accuracy. Benchmark 50 representative chunks before forecasting GPU time by stratum. |
| Can the run be interrupted? | Stop during acquisition, verification and publication. Restart, inspect pending counts and compare with uninterrupted output using recorded responses. No duplicate active facts, stale reviews, unclaimed omissions or mixed-generation pages. Test access refusal separately from model failure. |

**Rollout order.** Preserve backups of the DB, evidence, models and wiki with a release manifest. Complete the existing pilot on a copy, compare a second guarded run with the frozen sample, then use the untouched holdout once. Canary 50 chunks across both generations and both previously processed and pending inputs. After sign-off, rebuild from the validated revisions in bounded batches. Reconcile the original 2,584 chunks with split, combined or excluded replacements. Compare coverage against the same input set before adding pending material. Restore the preceding matched database, model and wiki set if checks fail. Never hand-edit a generated page.

**First implementation batch.** Begin with 01–03 and 08. These can establish a baseline, close the report leak, preserve interrupted work and recover deterministic routing before prompt tuning. Then complete phase 1 before publishing. This sequence moves part of roadmap step 7 ahead of the expensive part of step 6 and brings collection correctness forward from step 10. Expansion remains last.

## Validation record and reproduction

- Offline suite passed on Python 3.10.12, 188 tests collected. Manual evidence check passed. Used SQLite backups and separate output directories. No live collection, posting, model inference, verification restart, production re-extraction or publication. `xw doctor` could not access localhost from the review environment and could not communicate with the GPU driver. The earlier guarded log records a connection refusal. These observations do not establish current host health.
- Pilot exports and checks used the stock topic resolver. Full-snapshot profiling tested two optimizations **in scratch only**. Caching final topic choices produced nine QA differences, including a first-gen gear-ratio routing change involving thread 1424. That experiment is rejected. Its 278 changed wiki files are not the baseline.
- The stock before-check completed. The stock follow-on export and after-check were skipped in favor of the separate accelerated run. The second experiment retained the original resolver and mutable topic order. It memoized pure pair scores and skipped pairs only when both the token Jaccard score and a character-count upper bound on sequence similarity were below 0.8. The bound is twice the size of the multiset intersection divided by the combined normalized string lengths. No sequence match can use more characters than that intersection. All other pairs used the original scorer. This run took 40.4 s to export and 49.7 s for warm-cache wiki QA with zero violations. A full independent manual check also passed. That cache held 1,075,100 score pairs, so a production design should measure memory and prefer registry lookups. Do not extrapolate these timings to GPU work. At this scale, cache pure comparisons within one run or use a bounded cache. Do not memoize mutable job assignments.
- Short SHA-256 prefixes identify the inputs reviewed. Extractor `db30b32cb5f4`, v2 prompt `fe36dc9d869f`, job registry `b223482aba49`, pilot runner `32bc66b98c9d`, frozen chunk digest `df34342d91ea`. Local review artifacts and forum text stay outside Git.

### Reproduce on a separate root

The following stock commands are intended for a local checkout with the same ignored data. Verify any local path overrides first. Use the same policy as the main run. An existing wiki can fail the first check because it predates review decisions. Keep that result for comparison. The backup includes private material and should be discarded after review.

```bash
set -eu
audit_root="$(mktemp -d)"
export audit_root
mkdir "$audit_root/data"
cp -R config prompts facts wiki "$audit_root/"
cp -R data/model data/fsm_text data/fsm_img "$audit_root/data/"
.venv/bin/python - <<'PY'
import os, sqlite3
from pathlib import Path
from xw.config import Config
root = Path(os.environ["audit_root"]).resolve()
cfg = Config.load(root)
assert cfg.data_dir.resolve() == root / "data"
assert cfg.wiki_dir.resolve() == root / "wiki"
with sqlite3.connect("file:data/xw.sqlite?mode=ro", uri=True) as src:
    with sqlite3.connect(cfg.db_path) as dst:
        src.backup(dst)
PY
.venv/bin/xw --root "$audit_root" status
.venv/bin/xw --root "$audit_root" manual check
.venv/bin/xw --root "$audit_root" qa > "$audit_root/before.log" || tail -1 "$audit_root/before.log"
.venv/bin/xw --root "$audit_root" export
.venv/bin/xw --root "$audit_root" qa
diff -qr wiki "$audit_root/wiki" > "$audit_root/wiki.diff" || test "$?" -eq 1
wc -l "$audit_root/wiki.diff"
```

For the category replay, take a separate backup of each pilot arm, select the facts returned by `route_rows` as unmatched, look up the source generation, and compare the stripped title against that generation's seeded titles. Update only the category in the **copy** if exactly one title matches. Run export and QA before and after with fresh topic indexes. Compare both procedure IDs, completeness decisions, code rows, orphan outcomes and unassigned counts. Never rerun the current pilot launcher against the only copy of the interrupted arm.

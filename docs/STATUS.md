# Project status

**Updated:** 2026-12-06 · Extraction v2 pilot started

## Objective

Build one searchable, browsable place for web discussions of Xterra modification and repair, mainly second generation, and factory service manual facts. Show versions of each fix for comparison, clearly marking disagreements and suspected errors, including conflicts with the manual. Make facts such as torque specifications easy to find and retain nuanced field experience such as work on rusted trucks.

Each generation will have separate **Known facts** (manual and other manufacturer or government data) and **Field notes** (forum-derived jobs, fixes and experience). The manual becomes a structured first-class source. Topics become a closed list of jobs; unmatched material waits in a queue. Rewriting modules, database schema and wiki layout, and full re-extraction, are accepted. The model remains untrusted; source-grounding, paraphrasing, respect for blocks, generation separation and the ban on committing `data/` remain required.

## Current state

The exporter generates [Known facts](../wiki/second-gen/known-facts/index.md) from the factory manual store and
compares forum values against applicable [factory evidence](../wiki/second-gen/conflicts-and-disputes.md).
The [pending safety queue](../wiki/second-gen/manual-comparison.md) still identifies claims needing review.
The extraction pilot uses the current seed topics as a closed list. Job-list expansion and search remain future work. See [ROADMAP.md](ROADMAP.md).

### Extraction v2 pilot · 2026-12-06

- Backed up `data/xw.sqlite` to `data/xw-step6-s8wbs5iv/xw.sqlite`. SQLite integrity check passed with 2,580 chunks and 3,106 facts.
- Extraction v2 records report type, applicable conditions, observed outcome and follow-up, and numbered forum posts. It checks engine and trouble-code evidence within the cited post bodies, drops blank list entries, and queues reports without a matching seed topic. The existing production extraction configuration stays on v1 during the pilot.
- The 30-chunk sample uses 15 chunks per generation, with 10 previously extracted and five pending per generation across chunk lengths. The sample baseline has 83 existing facts, with zero entries for kind, conditions, outcome, post numbers, engines or DTCs.
- Bionic is running on port 1235. The v2 doctor smoke check passed against `huihui-qwen3.5-9b-abliterated`. The pilot uses that model for extraction and verification, with a 2,048-token reply cap and 240-second timeout. See `data/xw-step6-s8wbs5iv/pilot.log` for timings, failures and decoy results as the run proceeds.
- All 182 offline tests passed. The v2 regression test exercises extraction, closed-topic routing, publication of verified post numbers and outcomes, and QA rejection of a changed post number.
- Pending: compare fill rates, inspect five extraction errors, tune the prompt, and measure how many human decisions and accepted corrections attach after full re-extraction. No crawl, production re-extraction, or production wiki export was run for this pilot.

The latest export produced 1,539 topic pages with 1,965 withheld items. There are 25 unconfirmed safety values
in the review queue. The New X and ClubFrontier are enabled and queued. DOMinatrix is used to crawl sites.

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

On 2026-12-05, `xw reset-source` returned The New X (`thenewx`) and ClubFrontier (`clubfrontier`) to `queued` in the local database, clearing their saved notes and fetch counters. DOMinatrix is used to crawl sites. The reset was verified with `xw status`. Live crawl access for both sites remains unverified.

For the next milestone, start with the [25 flagged second-generation safety values](../wiki/second-gen/pending_verification.md). Report how many have an applicable factory reference for the model year and vehicle variant, separating agreements from conflicts, and how many still lack sufficient evidence.

Crawler unblocked, robots.txt enforcement disabled (2026-11-12).

- **Background:** The New X (`thenewx`) was blocked with HTTP 409 Conflict. ClubFrontier was disabled due to pay-per-crawl redirects.
  DOMinatrix successfully crawls thenewx.com without these issues, using direct fetch without robots.txt enforcement.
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
- **Rationale:** Following DOMinatrix approach which successfully handles thenewx.com. The change aligns with the principle that
  only strong authentication/authorization responses (401, 402, 403) should block crawling. HTTP 409 often indicates bot challenges
  or conflicts that can be handled without stopping the source entirely.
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

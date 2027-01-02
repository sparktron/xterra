# xterra wiki pipeline

Build one searchable, browsable place for Xterra modification and repair knowledge, mainly second generation, from web discussions and the factory service manual. Show versions of a fix side by side and clearly mark disagreements and suspected errors, including conflicts with the manual. Make manual facts such as torque specifications easy to find. Each generation stays separate, with **Known facts** (manual and other manufacturer or government data) and **Field notes** (forum-derived jobs, fixes and experience, including conditions such as rust).

## Objective

The 2026-11-12 charter makes the factory service manual a structured, first-class source and compares forum values with it. Topics will be a closed list of jobs; the model cannot create pages and unmatched material waits in a queue. This is a new project: modules, database schema and wiki layout may be rewritten, and full re-extraction is acceptable. The existing implementation has not yet been rebuilt to meet these decisions; see `docs/ROADMAP.md`.

- Setup: `scripts/bootstrap.sh`. Run: `scripts/run_all.sh`. Tests: `pytest -q`.
- Published facts must be grounded in source text. Do not loosen `grounding.py`, `export.gate` or `qa.py` without a test showing why.
- `wiki/` pages with the generated header are overwritten by `xw export`; never hand-edit them.
- Mark unverified claims `[Unverified]`. Do not commit `data/` or secrets.

## Architecture

`xw` (`src/xw/`) is a resumable pipeline whose state lives in SQLite (`data/xw.sqlite`) and whose output is
markdown in `wiki/`. Stages, each re-runnable: `discover`/`harvest` (polite fetch of forum threads into a
raw cache) or `ingest` (pages you saved yourself) → `extract` (local LLM turns chunks into structured facts)
→ `verify` (a second local-LLM pass) → `export` (policy gate, render pages) → `qa` (re-check the published
pages against raw source text). `xw run` chains crawl, extract and verify per source; `export` and `qa` are
separate. `export.py` builds gated topic and report models, writes their JSON under `data/model/`, and renders the wiki
from those models. QA checks models against sources and rendered files; its Markdown diagnostics handle edited files.
Schema changes use ordered migrations in `db.MIGRATIONS`, with existing databases adopted as version 1.
A source that blocks is marked `blocked` and skipped; the run
continues. The optional Claude review (`review-export` → `wiki-reviewer` agent → `review-apply`) feeds verdicts back
into the gate.
The README's Verification section is the design statement; this file holds what must not be broken.

## Important invariants

The local model is not trusted. Each item names the guarding test, or says none exists.

- **Nothing unconfirmed publishes unmarked.** A claim publishes if the verifier said `supported` or a reviewer approved it,
  or (decided 2026-10-16, `verify.publish_partial`, default on) the verifier said `partial`: then it carries a visible
  `[Partial]` mark ("needs more work", `export.PARTIAL`), the page says so, and the claim stays in the review/triage
  queues so a later verify, review or source drops the mark. `unsupported`, `decoy_failed`, a missing verifier run and a
  reviewer's `reject`/`needs_human` still publish nothing. `verify.require_local_pass` must stay true. Setting
  `publish_partial` and `publish_unverified_safety` to false restores the fail-closed policy (`strict` in the tests).
  Tests: `test_fails_closed_when_verifier_has_not_run`, `test_verifier_disagreement_withholds_claims_and_whole_procedures`,
  `test_a_partial_claim_publishes_flagged_and_loses_the_flag_once_confirmed`, `test_publish_partial_off_restores_fail_closed`.
- **`supported` needs every verifier pass to agree** (`verify.consensus_runs`, default 2; `verify.consensus`). Tests: `test_two_passes_must_agree_before_a_claim_is_supported`, `test_a_decoy_failure_in_either_pass_withholds_the_claim`. `tests/conftest.py` pins the other tests to one pass so their verifier call counts stay meaningful.
- **A human answer outranks every model and persists.** `xw triage` stores `human` verdicts (`triage.decide`) and a content-keyed copy in
  `human_decisions` (thread + claim kind + normalised claim text); `triage.reapply_decisions` runs in verify, export and triage, so a
  decision follows its claim across re-extraction and `verify --redo`, and a reworded claim is new and undecided. A human cannot publish what
  the deterministic evidence checks refuse: those claims are never queued and `export` drops them before the gate. Approving a safety value
  publishes it without a second source (the prompt says so). Tests: `test_a_human_decision_follows_its_claim_across_a_reextraction_and_a_redo`,
  `test_triage_never_shows_what_the_evidence_checks_already_refuse`, `test_triage_warns_before_a_single_source_safety_value_is_approved`.
- **A verdict is only as good as the passes and the text behind it.** Each local verdict records its pass count (`verdict_runs`; no row = one pass),
  so raising `verify.consensus_runs` makes a plain `xw verify` re-judge older claims. A review verdict applies only to the claim text it judged
  (`review.apply_reviews` compares the batch's claim with the current one and skips stale ones; `export_review` re-queues a changed claim), so
  `summarize --redo` cannot inherit an old approval. Tests: `test_raising_consensus_runs_re_judges_claims_that_only_had_one_pass`,
  `test_a_review_verdict_for_a_claim_that_was_rewritten_is_not_applied`.
- **Every verifier call carries decoys.** `verify.make_decoy` plants one or two claims that state a number the source
  never states; a call that calls one `supported` is retried once, then its claims are stored as `decoy_failed` (withheld).
  `decoy_checks` records the rate (`xw status`). Tests: `test_verifier_that_accepts_decoys_is_discarded`,
  `test_decoys_are_false_by_construction_and_honest_verifier_passes`. Test fakes must reject claims whose numbers are
  not in the source, or every call is discarded.
- **A procedure publishes only with every step publishable.** One unsupported or withheld step, or an `unsupported` or
  reviewer-`reject`ed `complete` claim (reject = a listed step is not in the source), withholds the whole procedure. A step the
  verifier only partly supports is shown with `[Partial]` before it; if any step is partial, or the list only *may* leave
  something out (local verifier `partial`, or a reviewer's `needs_human` on `complete`), the procedure carries `export.PARTIAL_NOTE`,
  sorts after complete procedures, and loses the mark on the next export once a verify or review upgrades the verdict.
  Tests: `test_partial_procedure_publishes_marked_partial_until_upgraded`,
  `test_unsupported_or_rejected_completeness_still_withholds_the_procedure`, `test_partial_never_rescues_an_unsupported_step`.
- **Grounding means "appears in the source", not "is correct".** Numbers (in specs and in prose), part numbers,
  DTCs and links must appear in the chunk, and a unit a spec gives must be the unit the chunk puts on that number
  (`grounding.spec_value_grounded`, `unit_grounded`). Only the value needs to be correct (decided 2026-10-16): the
  model's `evidence` quote is not a gate, it only helps the verifier and reviewer find the value
  (`test_a_value_needs_to_be_in_the_source_not_the_models_quote`,
  `test_a_value_with_a_paraphrased_or_missing_quote_publishes_and_a_wrong_value_does_not`).
  A diagram link stored as the parser's `[image: URL]` marker is checked and published as the address inside it
  (`grounding.link_address`); its claim keeps the stored wording, because rewording it would expire its verdict. Tests:
  `test_a_marked_image_link_still_needs_its_address_in_the_source`,
  `test_a_diagram_link_stored_as_an_image_marker_publishes_its_address_on_the_verdict_it_has`.
  An address with spaces or parentheses counts only as the whole address inside a source marker; a space publishes as
  `%20`. Tests:
  `test_an_image_address_with_a_space_is_grounded_only_as_a_whole_marker_and_publishes_encoded`,
  `test_a_diagram_address_with_a_space_publishes_encoded_on_the_verdict_it_has`,
  `test_an_image_address_with_a_parenthesis_is_grounded_only_as_a_whole_marker`,
  `test_a_diagram_address_with_a_parenthesis_publishes_on_the_verdict_it_has`.
  A comma between two numbers of four or more digits separates a list ("PN-40410,40415"), never a decimal or a thousands
  group (`grounding._flat`). Tests: `test_a_comma_list_of_long_numbers_without_spaces_is_read_as_whole_numbers`,
  `test_a_comma_list_never_changes_decimals_or_thousands_or_lends_a_unit`.
  A part number holding `...` is a web address the forum shortened, and is refused (`grounding.part_grounded`). Test:
  `test_a_shortened_web_address_is_not_a_part_number`.
  `ground_fact` returns lists index-aligned with the fact's lists; a new list field on `Fact` needs a matching
  entry. `export.load_rows` recomputes grounding from chunk text on every export (`facts.grounding_json` is not read),
  so a tightened rule applies to old facts. Tests: `tests/test_grounding.py`.
  A model year counts only if the chunk states it outside the `### Post N by name (date)` headers (`grounding.grounded_years`,
  decided 2026-10-26: facts took a 2013 post date as their model year). Extract, `export.load_rows` and `qa`'s routing all
  apply it, so stored facts lose a post-date year on the next export. Tests:
  `test_grounded_years_ignores_post_header_dates_and_author_names`, `test_a_post_date_is_not_a_model_year`.
  Only a factory trim counts as a trim (`grounding.sort_applicability`): a drivetrain or engine filed as one moves to its own
  field, anything else (a fluid, a colour, an axle) is dropped. Extract, `export.load_rows`, review answers and `qa` share it.
  Tests: `test_only_factory_trim_names_count_as_trims`, `test_non_trims_are_kept_out_of_applicability_and_qa_refuses_one`,
  `test_a_drivetrain_or_engine_filed_as_a_trim_keeps_limiting_the_report`,
  `test_years_and_year_ranges_filed_as_trims_are_kept_only_when_the_source_states_them`,
  `test_years_filed_as_a_trim_keep_limiting_the_report`. A year filed as a trim joins `years`; a span ("Pre-'08") stays as
  written in `year_ranges`, is never expanded, and routes with the years.
  The verifier, reviewers, the census and a verdict's identity all use the sorted claim (`verify.shown_claims`), so a verdict on
  the stored wording expires. Tests: `test_the_verifier_judges_the_applicability_that_publishes`,
  `test_an_old_verdict_on_unsorted_applicability_is_not_adopted_for_the_sorted_claim`.
- **Safety classification is deterministic.** `export.is_safety` (torque, capacities, pressure, preload) never
  relies on the model's `safety_critical` flag, which defaults to false. `grounding.safety_values` does not read an
  engine's displacement ("VQ40DE 4.0L", "Ford 4.6L", "5.3L V8") as a fluid volume, or a part named "bar" before a
  number ("frame bar: 42"") as a pressure; a volume or pressure next to an engine name still counts.
  Tests: `test_non_torque_safety_values_are_classified_deterministically`,
  `test_a_swap_engine_name_or_a_part_called_bar_is_not_a_safety_value`.
- **An unconfirmed safety value publishes only marked, and keeps being re-checked.** Confirmed means
  `verify.safety_min_threads` (2) threads with as many distinct authors, a manufacturer source, a reviewer's approval,
  or a match to an applicable factory specification.
  Decided 2026-10-16 (`verify.publish_unverified_safety`, default on): an unconfirmed torque/capacity/pressure value
  publishes with `[Unverified]` or `[Partial]` in its spec tag under `export.SAFETY_NOTE`, prose repeating it carries
  `[Unverified value]`, `pending_verification.md` lists it, and the review queue keeps it at priority 0. With the setting
  off it is withheld. **Decision 2026-11-12:** same-application disputes and factory conflicts publish even with that
  setting off, once the underlying claims pass grounding and verification. The exporter shows every grounded version
  with a `DISPUTED` warning and places the applicable factory citation and value beside each conflict. Model-proposed
  mappings must pass their own verifier claim and use the factory vocabulary. `qa` refuses an unconfirmed safety spec without a mark
  and the banner, and an unconfirmed value repeated in prose without `[Unverified value]`.
  Tests: `test_an_unconfirmed_safety_value_publishes_marked_and_is_rechecked`,
  `test_a_partial_safety_value_publishes_marked_and_a_partial_never_beats_a_firmer_no`,
  `test_consensus_below_a_raised_safety_threshold_is_marked_unverified` (qa also refuses a `community-consensus` tag
  with fewer threads than `safety_min_threads`),
  `test_single_source_safety_value_is_withheld_until_reviewed` (strict), `test_agreeing_threads_are_consensus_and_disputes_publish_marked`,
  `test_factory_axle_conflict_disputes_and_qa_warning`,
  `test_same_author_in_two_threads_is_not_consensus`.
- **A safety value in prose is backed by a spec or marked.** A torque, capacity or pressure value (`grounding.safety_values`)
  in a summary, step, tip, tool or part text publishes if the same number and unit published as a spec on that page (marked
  `[Unverified value]` when that spec is unconfirmed), or, with `publish_unverified_safety`, if the source puts that unit
  on that number (`unit_grounded`); then it is marked `[Unverified value]` and queued at priority 0. The DTC table never
  carries one. `qa` enforces it. Tests: `test_safety_values_in_prose_need_a_published_spec` (strict),
  `test_a_safety_value_in_prose_without_a_spec_needs_its_unit_in_the_source_and_a_mark`, `test_a_part_note_with_an_unconfirmed_volume_is_marked`.
- **The review queue takes pending and unconfirmed values from the exporter** (`export.pending_spec_keys`), so it counts
  corroboration exactly as the gate does. Test: `test_review_queue_counts_corroboration_like_the_exporter`.
- **Near-duplicate merging never merges different numbers** (`export._similar`). Test: `test_dedupe_keeps_disagreeing_numbers_apart`.
- **Everything published must have been verified.** `verify.claims_for_fact` must list every field the exporter
  prints: part notes, DTC causes/tests/fix, and the front matter and interchange metadata (`applies`: years, trims,
  engines, drivetrain; `platform`; `difficulty`; `time`). Add a published field, add its claim, and add its key to
  `review.CLAIM_KEY`. Tests: `test_verifier_sees_part_notes_and_dtc_advice`, `test_unverified_dtc_advice_is_not_published`,
  `test_applicability_and_interchange_need_their_own_verdict`.
- **No verbatim copying.** Text sharing a 12-word run with the source is dropped (`has_long_overlap`); the wiki
  paraphrases. Test: `test_copied_text_and_unstated_metadata_are_not_published`.
- **`qa.py` is coupled to the page format.** Its `SPEC_LINE`/`PART_LINE` regexes parse what `export.render_page`
  writes, and an unparseable line is a violation. Change one, change the other. Test: `test_qa_catches_tampering`.
- **The `GENERATED` first line is load-bearing.** `export` overwrites pages that carry it and `qa` checks only those.
  Removing it from a page would hide that page from `qa`, so `qa` also compares every file the last export wrote with the
  hash in `data/publish/manifest.json` and refuses one that is missing, edited or lost its header (Task 19). Test:
  `test_qa_refuses_a_published_page_that_lost_its_header_or_was_edited_by_hand`.
- **Nothing publishes blank, and a missing page fails `qa`.** The model sometimes returns `""` as a step, tip or mistake;
  export skips it without renumbering the stored claim keys, and `qa` refuses a step or list item that holds only marks
  and thread ids. `qa` refuses a local link in a generated `index.md` or topic page whose target is missing, so an
  export that lost pages cannot pass. Tests: `test_an_empty_step_or_tip_is_not_rendered_and_qa_refuses_a_blank_item`,
  `test_qa_refuses_an_index_link_to_a_missing_page`.
- **A page's metadata lives in an HTML comment under that line** (`export._metadata_comment`, `qa._metadata_end`). GitHub
  reads YAML as front matter only when `---` is the file's first line, so uncommented it shows as text above the heading,
  and tools that read front matter won't see this block. `qa` refuses metadata outside a closed comment. Test:
  `test_page_metadata_is_hidden_in_a_comment_and_qa_refuses_it_visible`.
- **Stopping `xw export` loses no published page.** It renders into a temporary `.wiki-export-*` directory beside `wiki/`, moves pages in only after
  every generation has rendered, and deletes stale pages last, so a stop leaves the old wiki or, during the moves, a mix the next export
  settles. An interrupted `xw run` exports nothing and exits 130. Tests: `test_an_export_stopped_in_the_second_generation_leaves_every_published_page_as_it_was`,
  `test_an_export_stopped_while_moving_pages_into_place_deletes_nothing`, `test_an_interrupted_run_exports_nothing_and_does_not_report_success`.
- **An export publishes a validated staged manifest or nothing** (Task 19, `publish.py`). Before anything moves, `publish.validate`
  checks the staged pages and models as a whole: every staged `.md` carries `GENERATED`, JSON and CSV parse, each generation has its
  supporting files, every page model has its page, every local link resolves to a staged file or a hand-made file in `wiki/` (curated
  guides included; a generated page about to be replaced does not count), nothing is staged under a curated `vehicle/` folder, and no
  withheld item's text (8 or more words, unless a published item says the same) appears in any public file. A part's name with its number, and an
  undisputed spec's item with its value, count as one published item, because the page prints each on one line
  (`export.published_strings`; `test_a_published_part_never_excuses_a_different_withheld_text`). A refusal raises
  `PublishError`; `xw export` prints the problems and exits 1. Publishing writes `data/publish/pending.json`, moves models, then wiki
  pages, removes stale files, writes `manifest.json` (SHA-256 of every file) and removes the pending file; `qa` refuses while it exists.
  A future public search index must be built into the staged set so the leak check covers it. Tests: `tests/test_publish_manifest.py`.
- **One writer per stage.** `extract` (including `--watch`), `verify`, `summarize`, a non-preview `export` and the matching
  stages of `xw run` each hold a named lease (`xw.lease`, table `leases`, migration 4); a second process gets exit 75. A lease
  whose pid is gone on this host, or whose heartbeat is over six hours old, is taken over. Tests:
  `test_a_second_writer_is_refused_while_the_first_holds_the_stage`, `test_a_lease_left_by_a_dead_process_is_taken_over`,
  `test_the_cli_refuses_a_concurrent_verify`.
- **A v2 fact with no job is deferred, not verified** (`jobs.deferred`, `verify.defer_unmatched`, default on). It publishes
  nowhere, so `verify` spends no calls on it and `census.verification(cfg=...)` does not expect it; nothing is stored, so
  adding its job to `topics.yaml` requeues it. It uses export's year grounding and routing; v1 facts are never deferred.
  Test: `test_verify_defers_v2_facts_with_no_job_and_requeues_them_when_the_job_appears`.
- **The `job` claim asks where a report belongs, not what its source says.** The page title is ours, so `prompts/verify.md` and all four
  copies of the reviewer instructions have a filing rule, and `verify._judge` never makes a decoy from a `job` claim. Tests:
  `test_the_job_claim_asks_where_a_report_belongs_and_never_becomes_a_decoy`,
  `test_every_copy_of_the_reviewer_instructions_says_how_to_judge_a_filing`.
- **Topic scope hints never match anything.** `covers` in `topics.yaml` (with the aliases) is shown only to extraction v2 and, beside the
  `job` claim, to the verifier; the fuzzy resolver and `JobRegistry` ignore it. The verifier's copy is added as the claim is sent
  (`verify._with_scope`), never stored, so changing `covers` does not expire a `job` verdict and reviewers do not see it. v2's schema puts the summary before the topic and lists the allowed titles; v1's is unchanged. Tests:
  `test_v2_files_a_record_after_describing_it_and_only_under_a_listed_title`, `test_only_the_v2_prompt_carries_the_scope_hints`,
  `test_the_verifier_sees_what_the_page_covers_but_the_claim_stays_the_same`.
- **Speed-ups must give identical answers.** The resolver bound (`topics._reaches`) and the windowed sign check
  (`grounding._signed`) are checked against the original code by `tests/test_profile_queues.py`; the 2026-12-16 previews of
  the production and three pilot snapshots were byte-identical before and after.
- **Blocks are signaled by authentication/authorization responses.** HTTP 401, 402, or 403 mark a source blocked.
  The crawler proceeds directly without robots.txt enforcement and does not attempt workarounds like header spoofing,
  proxies, mirrors, or cache fallbacks when a site refuses automated access. Tests: `tests/test_fetch.py`.
- **One collection policy** (Task 09). No request without `crawl.contact` (`fetch.PolicyError`); a source's seeds and
  thread URLs must be http(s) on its own site (`crawl.validate_source`) and discovery never leaves that site; every
  physical request (redirect hops, 429/503 retries) is throttled and counted for its own host, and backoff is per host.
  Tests: `tests/test_collection.py`.
- **A reading is a revision and revisions are never mixed** (Task 10). `crawl.store_thread` is the one path for fetched
  pages and saved files; unchanged input changes nothing; changed input after extraction marks the thread `revised` and
  keeps its extracted chunks; a thread missing a middle page stores nothing; a page limit or cycle is an incomplete
  revision with its reason. Tests: `tests/test_revisions.py`.
- **Chunks keep evidence and name their posts** (Task 11). `crawl.build_spans` leaves out a short post only when
  `short_post_exclusion` finds no number, code, negation, outcome or advice, and records why; it never drops a tail
  chunk. Header suffixes `(part k of n)` and `(thread author)` must keep matching `evidence.HEADER`. Re-reading
  unchanged posts never re-chunks an extracted thread. Tests: `tests/test_chunks.py`.
- **One evidence selector** (Task 12). Extraction, verification, corrections, the review queue, export and `qa` read a
  fact's evidence only through `evidence.select(chunk, posts, thread_author)`. A citation is absent (whole chunk, as
  before), cited, invalid (a post missing or empty) or ambiguous (a number used twice); an invalid or ambiguous one
  withholds the whole fact in `export.gate`, whoever approved it, and is never queued. A fact's author is the writer of
  its cited posts, or the one writer of its chunk; otherwise it is unknown ("") and never counts as an independent
  report. A condition or outcome publishes only with a valid citation, beside its published action (the summary) and
  its post numbers, and never beside an action that states a safety value; `qa` refuses one that is not. Tests: `tests/test_evidence.py`.
- **A review answer is bound to its batch, claim and evidence** (Task 13). `review.write_batch` gives each batch a
  never-reused `batch_id` (its file name) and each item `claim_sha256` and `revision`; `apply_reviews` ignores a verdict
  file whose batch is missing, renamed or edited, refuses ids not in the batch and ids answered twice, and counts a
  changed claim or evidence as stale. `review-apply --by human` goes only through `triage.decide`; decisions follow the
  shown (corrected) text across re-extraction; `summarize --redo` drops every verdict whose claim text changed.
  Tests: `tests/test_review_identity.py`.
- **One factory comparison, keyed on application and stated years** (Task 14). Pages, the pending-safety comparison
  and disputes all use `spec_compare.identify`/`compare` (component, measure, variant, the claim's stated years).
  A comparison needs the store to cover every stated year; overlap never extends coverage. Two keys of one application
  dispute when their year sets share a year (`spec_compare.disputed`), not only when the tuples are equal. A store
  value whose variant names a designation the page prints (C200, M226, R180A, TX15B) must sit on that designation's
  line (`manual._row_bound`), so a neighbouring table cell does not verify it. Case-specific notes live in
  `facts/references/comparison-notes.json`, each with a `basis` and the `input_sha256` of what it judged; a changed
  item, sheet cell or drawing candidate drops the note. The torque sheet's store and drawing comparisons are separate
  fields and columns. Tests: `tests/test_factory_applicability.py`.
  A published summary, step, part or spec that puts gear oil in a transfer case the factory fills with ATF (or the
  reverse) carries `export.FLUID_MARK` under a banner citing the factory fluid (`spec_compare.fluid_differs`). It is a caution, not
  a comparison: it never says the cited manual covers the source's years. Tests:
  `test_a_transfer_case_fluid_of_another_family_than_the_factorys_is_found`,
  `test_a_fluid_the_factory_does_not_use_publishes_beside_the_factory_fluid`.
- **Secondary extraction calls stay inside the evidence and the generation** (Task 16). The guide-step and summary
  prompts name the source generation's `prompt_vehicle` (`extract.guide_system`, `summary_system`; `resummarize` too).
  A retry replaces only the first-run fact for the same job (`extract.job_key`: category, topic, title, kind, posts) and
  never lends steps or content to another fact. Guide steps attach to a lone fact only if it is a procedure. In v2 a
  reply whose own post numbers 3+ steps gets one post-scoped step call, which may lengthen that post's single procedure
  and never creates a fact or shortens steps. A DTC or engine code the chunk states (outside post headers) but no fact
  carries gets one targeted retry; only missing codes the chunk grounds are kept, the rest of the retry is discarded,
  and the chunk's log records what was missed and recovered. A guide split over chunks (`export.guide_parts`)
  publishes its fragments together in part order, labelled "guide part k of n" (the one exception to
  complete-before-partial); on a page that holds two or more parts, fragments whose steps fall short of the guide's
  numbering are all marked partial, a downgrade only, and `qa` refuses a short fragment without the mark.
  Tests: `tests/test_extraction_context.py`.
- **Wiki scope years (`scope.years: [2000, 2016]`) are `[Unverified]`.** Facts stating only years outside it are dropped
  (`test_out_of_scope_years_are_dropped`); do not tighten the range without a source.
- **Each generation is a completely separate section** (decided 2026-10-20: the first-gen WD22 and second-gen N50 "are
  nothing alike"). `generations.route` sends a fact to its source's `generation` (sources.yaml), or, from a source
  with none, to the generation of its stated years. Years in two generations, years only in a generation other than
  the source's (decided 2026-10-21: in a first-gen forum a stated "2013" was a post date), no generation at all, or a
  fact title naming another generation publish nowhere (top-level `open_questions.md`). Export writes `wiki/<generation>/...` with its own index,
  topic tree (`topics.yaml` `generations:`) and supporting files, and withholds any claim that names another generation
  (`config.DEFAULTS["generations"]` markers); corroboration and the review queue are per generation. `qa` re-derives the
  routing from the database and refuses a page in the wrong section, a cited thread with no fact in that generation,
  and a line (generated or curated) naming another generation. A new source needs a `generation`. Tests:
  `test_a_fact_publishes_only_in_the_generation_of_its_stated_years`, `test_a_source_without_a_generation_routes_by_stated_years`,
  `test_a_fact_without_years_takes_its_sources_generation`,
  `test_a_fact_whose_years_span_both_generations_publishes_in_neither`,
  `test_a_fact_whose_title_names_the_other_generation_publishes_in_neither`,
  `test_a_claim_naming_the_other_generation_is_withheld_and_qa_refuses_it`,
  `test_curated_and_generated_pages_must_sit_in_their_generations_section` (a curated page naming the other generation,
  a leftover top-level `wiki/vehicle/`, and a generated page outside a generation's folder are all refused).
- **A correction never bypasses grounding.** A reviewer's `correct` verdict (`corrections.py`) rewords one step, summary,
  tip, mistake or symptom; values, metadata, tools and `complete` are only judged, and steps cannot be added or reordered.
  The corrected text is re-checked against the chunk on every load (numbers in the source, no 12-word copy) and still
  needs a published spec for a safety value. A Claude correction that changes a number waits for a person (`xw triage`).
  After a step is corrected, only a reviewer's `complete` verdict on the corrected list counts (`complete_lists`), never
  the local verifier's. Tests: `test_a_correction_with_an_unsourced_number_or_copied_text_is_never_used`,
  `test_a_corrected_step_with_a_torque_value_is_marked_unconfirmed_or_needs_a_spec`,
  `test_a_complete_verdict_on_the_old_list_does_not_publish_a_corrected_procedure`,
  `test_a_claude_correction_that_changes_a_number_waits_for_a_person`,
  `test_correcting_a_value_metadata_tool_or_complete_claim_is_invalid_input`.
- **Reviewer instructions exist in three copies**: `.claude/agents/wiki-reviewer.md`, `.codex/agents/wiki-reviewer.toml`
  and `.agents/skills/source-command-review-wiki/` (with `review.INSTRUCTIONS` in each batch). Edit them together.
  `test_every_copy_of_the_reviewer_instructions_describes_corrections` checks only the `correct` rules; nothing else
  covers drift.
- **`wiki/<generation>/vehicle/` is each section's hand-curated reference section, outside the pipeline.** The wiki is one product; these folders are the part nothing generates. Model-year, paint, dimension, fluid, maintenance,
  part-number and recall pages from manufacturer, EPA, NHTSA and catalog sources. `export.CURATED_DIR` is not a topic
  category, so export never deletes or rewrites it (it only links the hub from `index.md`); do not add `vehicle`
  to `topics.yaml`. Its pages must not carry the `GENERATED` line. `qa.check_curated` requires every line that states a
  number to cite an `[S<n>]` listed under that page's `## Sources` (with a URL) or say `[Unverified]`; that checks
  traceability, not truth. Test: `test_curated_pages_survive_export_and_every_number_cites_a_source`.

- **The jobs layout publishes only approved jobs** (Task 17, `export.layout: jobs`; default `legacy` until Task 20). `export.generation_pages`
  is the single page selector for export and `qa`: a model-made (unseeded) topic, a v2 fact with no job and a job page with no publishable
  body go to the private queue `data/queue/unassigned-<generation>.json` (fact ids, sources, proposed titles; never `wiki/`), and the index
  lists seeded jobs only. Field notes group each source's action, outcome, warnings and citation in one card per variant (application and
  condition); the summary shows one lead per variant and counts the rest, so dissent stays on the page. Every card text is a gated item from
  `build_page_model`. Tests: `tests/test_job_pages.py`.

## Repository layout

| Path | Role |
|---|---|
| `src/xw/` | Pipeline: `fetch`, `crawl`, `parse/`, `extract`, `grounding`, `verify`, `export`, `review`, `corrections`, `triage`, `qa`, `llm`, `db`, `cli` |
| `config/` | `settings.yaml`, `sources.yaml` (ranked sources), `topics.yaml` (seed page tree); `settings.local.yaml` is gitignored |
| `prompts/` | `extract.md` and `verify.md`, the LLM system prompts |
| `tests/` | Offline suite with HTML fixtures; no network or LLM server needed |
| `wiki/` | Generated output; pages with the `GENERATED` header are overwritten by `xw export`. Committed, so regenerate and review the diff before committing |
| `wiki/<generation>/vehicle/` | A generation's reference section: hand-curated pages (one per model year plus reference pages); edit by hand, cite every number, never name the other generation |
| `wiki/<generation>/vehicle/guides/` | Hand-written how-to guides, same rules. Regenerate the second-gen hub with `scripts/guides_hub.py`. Name a guide after its `topics.yaml` slug and the index links it from that topic's row, and the topic page links it above its summary (`export.GUIDES_DIR`, `test_a_curated_guide_is_linked_from_its_topic_in_the_index`, `test_a_topic_page_links_its_guide_and_the_index_links_the_supporting_pages`). Renaming a guide by hand leaves a stale link that `qa` refuses until the next export |
| `data/` | SQLite state and raw page cache. Gitignored; holds other people's posts |
| `.claude/`, `.codex/`, `.agents/` | `/review-wiki` command and `wiki-reviewer` agent, per tool |

## Build commands

```bash
scripts/bootstrap.sh     # venv, pip install -e ".[dev]", xw init, pytest, xw doctor
scripts/run_all.sh       # xw doctor, run, export, qa
```

## Test commands

```bash
.venv/bin/pytest         # the gate, also run by CI on every push to master and every pull request
.venv/bin/xw qa          # exit 1 if a published page violates the grounding rules (local only: needs data/)
```

CI (`.github/workflows/ci.yml`, GitHub Actions) runs `pytest` on Python 3.10, 3.12 and 3.13 with current releases and on
3.10 with every dependency at its declared floor (read from `pyproject.toml`), fails if anything under `data/`,
`config/settings.local.yaml` or a `.env` is tracked, and runs `qa.check_curated` on every `wiki/<generation>/vehicle/`. It cannot run
`xw qa` on the generated pages (they are checked against `data/xw.sqlite`, which is never committed) or anything that
needs the LLM server, so those stay local steps before a wiki commit.

## Validation requirements

The suite is offline and does not exercise a real LLM or a live forum. A change to `llm.py`, a prompt, or a parser
is not validated until `xw doctor` passes against the local server and a sample thread has been run through
`xw ingest` then `xw verify`. After any export-affecting change run `xw export && xw qa`. Dependencies are floors
with no ceiling (`httpx>=0.27`, `pydantic>=2.6`, `lxml>=5.0`, `beautifulsoup4>=4.12`); CI's `test-floors` job runs the
suite at exactly those floors on every change (it passed locally at the floors on 2026-10-17, see `docs/STATUS.md`).

## Cross-repository contracts

None. This repo is standalone. The internal contracts are the `data/review/batch-<batch_id>.json` format (with `batch_id`, `verdict_file` and per-item
`claim_sha256` and `revision`) written by
`review.py` and read by the reviewer agents, and the `{"verdicts": [...]}` file they write back.

## Security / safety constraints

- Never commit `data/`, `config/settings.local.yaml` or `.env`. The LLM API key is read from the environment
  variable named by `llm.api_key_env`; the key itself never goes in a file.
- Set `crawl.contact` before crawling; the User-Agent must stay honest. The crawler proceeds with direct fetch
  without robots.txt enforcement under the current configuration. [DOMinatrix](docs/DOMINATRIX-INTEGRATION.md) is an experimental collector with no verified ingestion gain.
- Torque, fluid-capacity and part-number claims drive real repairs. Do not loosen `grounding.py`, `export.gate` or
  `qa.py` without a test showing why.
- Review batches send only a claim and a short excerpt to Claude, and only when you run the review step.
- Forum text is others' content: publish paraphrased facts with source links, not copies.

## Definition of done

- `pytest` passes; `xw export && xw qa` passes if output or the gate changed.
- A new published field is covered by grounding, by `claims_for_fact`, and by `qa` where it is a value.
- `docs/STATUS.md` updated, including what was not run.
- Nothing from `data/` or `wiki/` hand-edits is committed by accident.

## Where to find deeper context

| Topic | Document |
|---|---|
| Current state | `docs/STATUS.md` |
| Design and verification layers | `README.md` |
| Settings and their meaning | `config/settings.yaml` (commented) |
| Source list and trust ranks | `config/sources.yaml` |

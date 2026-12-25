# xterra-wiki

The goal is one searchable, browsable place for web discussions about modifying and fixing the Nissan Xterra, mainly the second generation, alongside facts from the factory service manual. Readers should be able to compare every version of a fix and see clearly when sources disagree or a claim conflicts with the manual. Manual facts such as torque specifications should be easy to find; field experience should preserve conditions such as rust and seized fasteners.

## Objective

Each generation remains separate and will have two layers: **Known facts**, from the factory service manual and other manufacturer or government data, and **Field notes**, from forum jobs, fixes and experience. The manual will be a structured, first-class source for comparison. A closed list of jobs will govern topics; unmatched material will wait in a queue rather than become a model-created page. Rewriting modules, the database and the wiki layout, and fully re-extracting facts, are accepted. See [the roadmap](docs/ROADMAP.md) for the staged rebuild.

The current exporter builds Markdown and JSON models, publishes structured factory
facts, and marks applicable source disputes and factory conflicts. New extraction
behavior is evaluated in isolated pilots. See [project status](docs/STATUS.md) for
coverage and validation results.

## Quick start
```
scripts/bootstrap.sh     # venv, install, init, tests, doctor
# set crawl.contact and, if different, llm.endpoint / llm.model in config/settings.local.yaml
scripts/run_all.sh
```
Defaults assume LM Studio at `http://localhost:1234` with model `qwen3.8-27b` and `reasoning_effort: none` (model id confirmed by the local server); `ollama` is also supported via `llm.provider`. `xw doctor` checks the endpoint and model id. Context 16384 is an `[Inference]` for a 24 GB 3090; set it in LM Studio when loading the model.

## Checking a run

Use `xw census > /tmp/xw-before.json` for a read-only baseline. The manifest includes hashes of the
saved files. They can differ from what the database would produce today. Compare the verification
keys and input hashes separately from timing data. Keep these manifests local.

`xw run` verifies once and checks the staged output before installing it. Resolve incomplete stages
and retry. `xw verify` and production export return nonzero for incomplete verification. For an
isolated inspection of work in progress, use a new destination outside the wiki.

```bash
scratch=$(mktemp -d)
xw export --preview "$scratch/view"
xw qa --preview "$scratch/view"
```

Read the [Phase 1 engineering record](docs/PHASE-1-IMPLEMENTATION.md) before opening a legacy database
or resuming the guarded pilot. Diagram links now need individual classification verdicts.

## Extraction development

Keep reasoning off for local extraction and verification (`llm.reasoning_effort: "none"`).
Run the [paired extraction pilot](docs/REBUILD_PROMPTS.md#prompt-6-extraction-v2-and-re-extraction)
on cached threads with the same model, verifier, cap and timeout in both arms.
The current 27B pilot uses a 12,288-token cap and a 600-second timeout. Check claims
against their cited posts and measure verification time separately from extraction.
Use a fresh held-out sample before promoting changes to bulk extraction.

## Sources

`xw discover` and `xw harvest` collect supported forum sources listed in
`config/sources.yaml`. For pages saved separately, use `xw ingest` with the original
URL and the generation-specific source. Check thread and chunk counts in `xw status`
to confirm intake. DOMinatrix is an experimental collection workflow with zero
usable pages in both recorded The New X attempts. See the [crawl and ingestion guide](docs/DOMINATRIX-INTEGRATION.md).

## Verification (the local model is not trusted)
1. Deterministic grounding: numbers (in values and in prose), part numbers, DTCs and links must appear in the source; a unit a value is given must be the unit the source puts on that number (only the value has to be right: the model's evidence quote is not checked); verbatim copying is dropped. Re-applied on every export.
2. Local verifier pass, covering prose, values, a completeness check on each procedure, and the metadata the wiki prints (years, trims, shared platform, difficulty, time). `supported` publishes; `partial` publishes marked `[Partial]` (needs more work, still queued; `verify.publish_partial`); anything else is withheld. Each call carries planted false claims (decoys); a call that accepts one is discarded. `xw status` shows the decoy accept rate.
3. Policy gate. A procedure publishes when every step passes. Partial steps or completeness carry a `[Partial]` mark. An applicable factory match, agreeing independent threads, a manufacturer source or a reviewer can confirm a safety specification. Unconfirmed values carry a warning and stay in the queue. The exporter shows every grounded version of a same-application dispute and places the applicable factory value beside a marked conflict. A safety value in prose needs a published specification or its unit in the source. Prose repeating an unconfirmed value carries `[Unverified value]`.
4. Optional Claude review (`/review-wiki` or `xw review-export` / `xw review-apply`): only the claim and a short excerpt are in the batch; you run it. Reports the verifier's false-accept rate. A reviewer may also `correct` a garbled step, summary, tip, mistake or symptom with its own wording, which must pass the same grounding checks; a Claude correction that changes a number waits for a person in `xw triage`, and after a step is corrected the procedure's completeness is judged again (`src/xw/corrections.py`).
5. Human triage (`xw triage`): you confirm or reject what is still low confidence (Claude was unsure, a safety value awaits a second source, the verifier answered partial). Your answer outranks Claude's and the verifier's, and is stored by claim content so it survives re-extraction and `verify --redo`. `xw triage --list` shows what is waiting; `--limit`, `--kind step,spec,...` and `--page` narrow it.
6. Export builds gated topic and report models under `data/model/` and renders the wiki from them. `xw qa` checks
   those models against source text and verifies the rendered files match; exit 1 on violation.

## Reference section (hand-curated)
The second generation's reference section, `wiki/second-gen/vehicle/` (each generation has its own `vehicle/`), holds pages written by hand rather than extracted: one page per model year (2005-2015) plus trims, paint codes, dimensions, engine and drivetrain, fuel economy, fluids, oil change, maintenance schedule, part numbers, recalls and VIN decoding. Sources are Nissan press kits, owner's manuals and maintenance schedules, EPA, NHTSA, and paint and parts catalogs. `xw export` leaves these pages alone and links their hub from the top of the section's `index.md`; `xw qa` fails if a line on them states a number without citing a source listed on that page or marking it `[Unverified]`.

## Commands
`init doctor status discover harvest extract ingest summarize verify export review-export review-apply triage qa run reset-source retry-errors`

`xw retry-errors` puts threads whose download failed back in the queue (`--dry-run` lists them, `--source` and `--limit` narrow it); the next `xw harvest` downloads them.

## Legal
Honors rate limits and never circumvents paywalls or blocks (401/402/403 hard stop). robots.txt checking is off by default (`respect_robots` in settings.yaml) — re-enable it before crawling a site that asks you not to. Forum text is others' content: the wiki publishes paraphrased facts with source links, not copies. Check each site's terms.

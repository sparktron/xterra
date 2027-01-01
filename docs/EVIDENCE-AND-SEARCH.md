# Evidence, collection and local search

The offline workflow starts with a read-only [coverage report](COVERAGE.md).
Use [search](SEARCH.md) against a validated release or an isolated preview.

```sh
.venv/bin/xw coverage
.venv/bin/xw reconcile --source xterranation
.venv/bin/xw census > data/census.json
```

Run the following on a disposable project root with its own SQLite backup, wiki,
config, facts, prompts, and manual references. Opening a writable database
applies migrations. Use a new directory for each preview.

```sh
.venv/bin/xw --root "$PROJECT_COPY" export --preview "$PREVIEW" --profile
.venv/bin/xw --root "$PROJECT_COPY" qa --preview "$PREVIEW" --profile
.venv/bin/xw --root "$PROJECT_COPY" search --preview "$PREVIEW" 'oil filter'
.venv/bin/xw --root "$PROJECT_COPY" manual check
```

## Evidence and decisions

- Schema 8 records decision events with evidence and application signatures.
  Undo and replacement retain history. Legacy decisions lack this binding.
  Keep the legacy table for audit and review those decisions before reuse.
- Schema 9 adds an archive path for manually saved pages. The original input path
  remains available. Fetched pages use the content hash of decoded UTF-8 text.
- Schemas 10 and 11 track the latest acquisition separately from extracted
  evidence and retain page hashes when a budget interrupts a reading.
- A revised thread keeps its extracted evidence pending deliberate re-extraction.
  Run `xw reconcile --detail` for a read-only JSON-lines audit of legacy
  chunks. Matching means the quoted post text, speakers and dates agree
  with the cache. Older chunkers may have omitted replies. A match cannot
  establish that the cache contains the original bytes.
- Community corroboration requires compatible stated limits and distinct
  author/thread pairs. Matching the same number alone is insufficient.
  An outcome verdict covers the reported action and procedure. Per-post
  citations retain respondent identities when the evidence supplies them.

## Collection and release

`crawl.thread_refresh_h` defaults to 168 hours. Zero disables scheduled
refreshes. New replies can trigger earlier checks. Budgets count physical
requests and are separate for listings and threads. The crawler checks
pagination and redirects against the configured site. Access refusals
stop the source. An incomplete reading blocks normal release.

A preview may include only part of the corpus. Search uses the preview's
own manifest and defaults to second generation. The public wiki can be
replaced only after resolving source failures and validating the release.
No historical attribution should be inferred for unmatched legacy material.

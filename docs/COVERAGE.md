# Source coverage

After registering `add_coverage_parser(subparsers)` in the CLI, run

```bash
xw --root . coverage
xw --root . coverage --json
```

The report reads the configured database in SQLite read-only mode and reads
the curated `facts/manual` YAML store. It does not crawl, initialize or
migrate a database, verify claims, or export pages. A missing database is
an error. Second-generation sources appear first. JSON includes per-source
and total counts, plus factory manual fact status counts.

## Reading the report

- Sources include configured and database-only entries. A configured source
  without a database row is marked `not-seeded`.
- `zero-yield` means no extracted facts are stored for a non-manual source.
  Check its status, thread and chunk counts before interpreting this as a
  completed collection. `blocked` preserves the stored reason. Manually saved
  pages use `manual-no-facts` or `manual-with-facts`.
- Revisions count all stored thread revisions, including incomplete ones.
  Facts count stored rows, and local verdicts count claim verdict rows by
  verdict. These counts do not establish publication eligibility or current
  verification consensus.
- Freshness timestamps are the latest recorded fetch, revision and local
  verdict per source. JSON also reports elapsed whole days in `age_days`.
  Missing or unparseable timestamps have unknown age. A recent timestamp
  does not imply all material was refreshed.
- Factory manual status counts come from the curated store, separately from
  manually saved forum pages. Status labels reflect the store and do not
  independently recheck cited pages. Invalid store data is reported as an
  error in the manual section.

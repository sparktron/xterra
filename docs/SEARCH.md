# Offline wiki search

Run `xw search` against a completed wiki export. Search defaults to the
second-generation Xterra. Use `--generation first-gen` for the first generation.

```sh
xw search front diff seal
xw search 'check engine light' --category diagnostics --year 2009
xw search P0420
xw search 38342EA000 --limit 5
xw --root /path/to/xterra search differential --generation first-gen
xw search differential --preview NEW_DIRECTORY
```

The query matches all its terms and recognizes common equivalents such as
*diff* and *differential* or *CEL* and *check engine light*. You can enter
Nissan five-plus-five part numbers and diagnostic trouble codes with or
without a dash. Results include a title, a path relative to the configured
wiki directory, and a snippet of the rendered text. Matches in Known facts
and factory references get extra weight.

Use `--category` with a topic directory slug. Use `--year` to require a model
year explicitly listed in the page's published applicability. A date mentioned
in the body or a year range is insufficient for that filter.

Search covers generation Markdown pages and diagnostic trouble code CSVs
listed in the completed export manifest. Generation indexes are navigation
pages and are skipped. Source caches, page models, private queues, and curated
pages outside the manifest are excluded.

Search checks the bytes of every wiki file listed in the manifest before
returning results. A missing or changed file, missing or invalid manifest, or
pending publication stops the search. Use a completed export and retry.
Pass the directory created by `xw export --preview NEW_DIRECTORY` to search
its wiki against its own manifest. Paths are relative to the preview's wiki
directory.
The index is rebuilt in memory for each query. Search needs Python's SQLite
library with FTS5 enabled and runs offline without writing to disk.

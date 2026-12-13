# Forum crawl and ingestion workflow

## What the trials established

DOMinatrix is an experimental browser-rendering and reporting path. The recorded
The New X trials produced zero usable pages.

| Trial | Result |
|---|---|
| [Three category seeds](../crawl_output/thenewx/crawl_report.json) | Zero pages. Playwright renderer unavailable. |
| [Focused electrical seed](../crawl_output/thenewx_focused/focused_crawl_results.json) | One fetch, zero usable pages. Navigation timed out. |

After installation, the diagnostic reported an HTTP 202 verification page. See
[the investigation](investigations/DOMINATRIX-THE-NEW-X-INVESTIGATION.md).

The local database snapshot reported zero threads for The New X, Nissan Frontier
Forum and ClubFrontier. A `done` status alone does not certify ingestion.
XterraNation held 1,051 second-generation threads and 1,299 first-generation
threads. Those are cumulative counts. DOMinatrix has no measured production
yield or speed improvement in this project.

## Current collection and import

- For supported sources, run `xw discover --source SOURCE` followed by
  `xw harvest --source SOURCE`. Check `xw status` for thread and chunk counts.
- Stop automated collection when a site refuses access or presents a browser
  verification challenge.
- For a forum page you saved yourself, ingest the HTML with its original thread
  URL. Select the source by vehicle generation.

```bash
.venv/bin/xw ingest --source manual --url 'ORIGINAL_THREAD_URL' /path/to/thread.html
```

Use `manual` for second-generation pages or `manual-gen1` for first-generation
pages. Confirm the resulting thread and pending chunk counts with `xw status`.
Keep raw HTML and experimental output under gitignored `data/`. See the
[extraction procedure](REBUILD_PROMPTS.md#prompt-6-extraction-v2-and-re-extraction)
for cached chunks.

## Experimental wrapper

The [wrapper](../scripts/dominatrix/crawl_and_import.py) can run a crawl on a
supported source, report results, and print manual ingestion instructions. A
short response or a browser status code alone does not establish that forum
posts were saved.

Before expanding the trial, record the seeds, request outcomes, distinct usable
threads, new threads and chunks after ingestion, and useful threads per minute
against the current collector on matched seeds.

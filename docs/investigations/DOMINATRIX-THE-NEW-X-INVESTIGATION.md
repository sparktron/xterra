# DOMinatrix trials for The New X

The recorded trials produced zero usable thread pages. In the initial trial the
browser renderer was unavailable. The focused trial logged a navigation timeout
and still produced no usable pages. After installing Playwright and Chromium,
the diagnostic report recorded an HTTP 202 browser verification response. These
observations do not establish successful automated collection.

| Trial | Evidence |
|---|---|
| Three category seeds | [Crawl report](../../crawl_output/thenewx/crawl_report.json) |
| Focused electrical seed | [Focused results](../../crawl_output/thenewx_focused/focused_crawl_results.json) |

Use the [collection and ingestion guide](../DOMINATRIX-INTEGRATION.md) for
supported sources and manually saved threads. If a site presents browser
verification, stop automated collection for that source. Before using
DOMinatrix for additional sources, record usable thread pages and confirm new
threads and chunks after import.

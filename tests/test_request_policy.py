import hashlib
from pathlib import Path

import httpx
import pytest

from xw.fetch import Blocked, BudgetExceeded, Fetcher, PolicyError


BASE = "https://www.thenewx.org"
SOURCE = "thenewx"


@pytest.fixture
def make_fetcher(cfg, conn):
    clients = []

    def make(respond):
        client = httpx.Client(transport=httpx.MockTransport(respond), follow_redirects=True)
        clients.append(client)
        return Fetcher(cfg, conn, client=client, sleep=lambda seconds: None)

    yield make
    for client in clients:
        client.close()


@pytest.mark.parametrize("url", ["https://other.invalid/page", "ftp://www.thenewx.org/page"])
def test_configured_boundary_rejects_initial_url_before_using_cache(make_fetcher, url):
    if url.startswith("https:"):
        fetcher = make_fetcher(lambda request: httpx.Response(200, text="cached"))
        fetcher.get(url, SOURCE)
    fetcher = make_fetcher(lambda request: pytest.fail(f"unexpected request to {request.url}"))
    with pytest.raises(PolicyError):
        fetcher.get(url, SOURCE, base_url=BASE)


@pytest.mark.parametrize("target", ["https://other.invalid/page", "ftp://www.thenewx.org/page"])
def test_configured_boundary_checks_every_hop_with_auto_redirect_client(make_fetcher, target):
    requested = []

    def respond(request):
        requested.append(request.url.path)
        location = "/middle" if request.url.path == "/start" else target
        return httpx.Response(302, headers={"Location": location})

    fetcher = make_fetcher(respond)
    with pytest.raises(Blocked):
        fetcher.get(f"{BASE}/start", SOURCE, base_url=BASE)
    assert requested == ["/start", "/middle"]


@pytest.mark.parametrize("outcome", [302, 429, 500, 503, None])
def test_budget_is_checked_before_every_physical_request(make_fetcher, conn, outcome):
    requested = []

    def respond(request):
        requested.append(request.url.path)
        if outcome is None:
            raise httpx.ReadTimeout("mock timeout")
        return httpx.Response(outcome, headers={"Location": "/next"})

    fetcher = make_fetcher(respond)
    with pytest.raises(BudgetExceeded):
        fetcher.get(f"{BASE}/start", SOURCE, budget=1)
    assert requested == ["/start"]
    assert fetcher.requests == {"www.thenewx.org": 1}
    assert conn.execute("SELECT fetch_count FROM sources WHERE id=?", (SOURCE,)).fetchone()[0] == 1


@pytest.mark.parametrize("budget, requested", [(0, []), (1, ["/robots.txt"])])
def test_optional_robots_request_counts_toward_physical_budget(make_fetcher, cfg, budget, requested):
    cfg.crawl.respect_robots = True
    hits = []

    def respond(request):
        hits.append(request.url.path)
        return httpx.Response(200, text="User-agent: *\nDisallow:\n")

    fetcher = make_fetcher(respond)
    with pytest.raises(BudgetExceeded):
        fetcher.get(f"{BASE}/thread", SOURCE, base_url=BASE, budget=budget)
    assert hits == requested


def test_refresh_preserves_prior_content_and_deduplicates_identical_pages(make_fetcher, conn):
    body = "first revision"
    fetcher = make_fetcher(lambda request: httpx.Response(200, text=body))
    first_url = f"{BASE}/first"
    second_url = f"{BASE}/second"

    def cache_path(url):
        return Path(conn.execute("SELECT path FROM fetches WHERE url=?", (url,)).fetchone()[0])

    fetcher.get(first_url, SOURCE)
    first_path = cache_path(first_url)
    fetcher.get(second_url, SOURCE)
    assert cache_path(second_url) == first_path

    body = "second revision"
    fetcher.get(first_url, SOURCE, refresh=True)
    second_path = cache_path(first_url)
    assert second_path.stem == hashlib.sha256(body.encode()).hexdigest()
    assert first_path.read_text(encoding="utf-8") == "first revision"
    assert second_path.read_text(encoding="utf-8") == body


def test_legacy_cache_entry_can_be_revalidated_and_replaced(make_fetcher, cfg, conn):
    url = f"{BASE}/legacy"
    legacy_path = cfg.cache_dir / (hashlib.sha256(url.encode()).hexdigest()[:32] + ".html")
    legacy_path.write_text("legacy copy", encoding="utf-8")
    conn.execute(
        "INSERT INTO fetches(url, source_id, status, path, fetched_at, etag) VALUES (?, ?, 200, ?, ?, ?)",
        (url, SOURCE, str(legacy_path), "2026-01-01T00:00:00Z", '"legacy"'),
    )
    conn.commit()
    responses = iter([httpx.Response(304), httpx.Response(200, text="updated")])

    def respond(request):
        assert request.headers["If-None-Match"] == '"legacy"'
        return next(responses)

    fetcher = make_fetcher(respond)
    assert fetcher.get(url, SOURCE, refresh=True).text == "legacy copy"
    assert fetcher.get(url, SOURCE, refresh=True).text == "updated"
    assert legacy_path.read_text(encoding="utf-8") == "legacy copy"

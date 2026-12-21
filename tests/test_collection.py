"""Task 09: one collection policy for every source and host (contact, validation, per-host throttle and backoff,
physical request counts, expiring listing and negative caches, conditional refresh, separate budgets, persistent
pagination state). The 401/402/403 hard stop and the challenge check stay as they are (tests/test_fetch.py)."""
from __future__ import annotations

import json

import httpx
import pytest

from xw.crawl import SourceInvalid, discover, validate_source
from xw.fetch import Blocked, BudgetExceeded, Fetcher, PolicyError

PAGE = "<html><body>" + "<p>Real forum content about control arms.</p>" * 40 + "</body></html>"


class Clock:
    def __init__(self):
        self.t = 1000.0
        self.slept: list[float] = []

    def __call__(self):
        return self.t

    def sleep(self, s):
        self.slept.append(s)
        self.t += s


def make(cfg, conn, handler, clock=None):
    client = httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=False)
    clock = clock or Clock()
    return Fetcher(cfg, conn, client=client, sleep=clock.sleep, clock=clock)


def test_live_collection_refuses_to_start_without_a_contact(cfg, conn):
    cfg.crawl.contact = ""
    calls = []
    f = make(cfg, conn, lambda req: calls.append(req) or httpx.Response(200, text=PAGE))
    with pytest.raises(PolicyError, match="contact"):
        f.get("https://www.thenewx.org/threads/1/", "thenewx")
    assert calls == []


def test_a_cached_page_needs_no_contact(cfg, conn):
    f = make(cfg, conn, lambda req: httpx.Response(200, text=PAGE))
    f.get("https://www.thenewx.org/threads/1/", "thenewx")
    cfg.crawl.contact = ""
    assert f.get("https://www.thenewx.org/threads/1/", "thenewx").from_cache


def test_each_host_has_its_own_throttle_and_backoff_and_every_request_is_counted(cfg, conn):
    """Three 429s on one host block that host; the next host's first 503 is its first, not the fourth."""
    cfg.crawl.min_delay_s, cfg.crawl.jitter_s = 5.0, 0.0
    hits = {"a.invalid": 0, "b.invalid": 0}

    def handler(req):
        hits[req.url.host] += 1
        if req.url.host == "a.invalid":
            return httpx.Response(429)
        return httpx.Response(503) if hits["b.invalid"] == 1 else httpx.Response(200, text=PAGE)

    clock = Clock()
    f = make(cfg, conn, handler, clock)
    with pytest.raises(Blocked):
        f.get("https://a.invalid/x", "thenewx")
    assert f.get("https://b.invalid/y", "nissan-frontier-forum").status == 200
    assert hits == {"a.invalid": 3, "b.invalid": 2}
    counts = dict(conn.execute("SELECT id, fetch_count FROM sources WHERE id IN ('thenewx','nissan-frontier-forum')"))
    assert counts == {"thenewx": 3, "nissan-frontier-forum": 2}
    assert f.requests == {"a.invalid": 3, "b.invalid": 2}


def test_the_throttle_waits_per_host_including_redirect_hops(cfg, conn):
    cfg.crawl.min_delay_s, cfg.crawl.jitter_s = 5.0, 0.0

    def handler(req):
        if req.url.path == "/old":
            return httpx.Response(301, headers={"location": "https://a.invalid/new"})
        return httpx.Response(200, text=PAGE)

    clock = Clock()
    f = make(cfg, conn, handler, clock)
    f.get("https://a.invalid/old", "thenewx")          # two requests to a.invalid: the hop waits its turn
    assert clock.slept == [5.0]
    f.get("https://b.invalid/z", "thenewx")            # another host does not wait for a.invalid
    assert clock.slept == [5.0]
    assert f.requests["a.invalid"] == 2
    assert conn.execute("SELECT fetch_count FROM sources WHERE id='thenewx'").fetchone()[0] == 3


@pytest.mark.parametrize("status", [401, 402, 403])
def test_a_refusal_stops_after_one_request(cfg, conn, status):
    calls = []
    f = make(cfg, conn, lambda req: calls.append(1) or httpx.Response(status))
    with pytest.raises(Blocked):
        f.get("https://a.invalid/x", "thenewx")
    assert len(calls) == 1


def _age(conn, url, hours):
    conn.execute("UPDATE fetches SET fetched_at=strftime('%Y-%m-%dT%H:%M:%SZ','now',?) WHERE url=?", (f"-{hours} hours", url))
    conn.commit()


def test_a_stale_listing_is_refreshed_conditionally_and_a_thread_page_is_not(cfg, conn):
    seen = []

    def handler(req):
        seen.append((req.url.path, req.headers.get("if-none-match")))
        if req.headers.get("if-none-match") == '"v1"':
            return httpx.Response(304)
        return httpx.Response(200, text=PAGE, headers={"etag": '"v1"'})

    f = make(cfg, conn, handler)
    ttl = cfg.crawl.listing_ttl_h * 3600
    f.get("https://a.invalid/forums/x/", "thenewx", kind="listing", max_age=ttl)
    assert f.get("https://a.invalid/forums/x/", "thenewx", kind="listing", max_age=ttl).from_cache
    f.get("https://a.invalid/threads/1/", "thenewx")
    _age(conn, "https://a.invalid/forums/x/", cfg.crawl.listing_ttl_h + 1)
    _age(conn, "https://a.invalid/threads/1/", 10_000)
    res = f.get("https://a.invalid/forums/x/", "thenewx", kind="listing", max_age=ttl)
    assert res.text == PAGE and res.status == 200
    assert f.get("https://a.invalid/threads/1/", "thenewx").from_cache
    assert seen == [("/forums/x/", None), ("/threads/1/", None), ("/forums/x/", '"v1"')]
    fresh = conn.execute("SELECT fetched_at > strftime('%Y-%m-%dT%H:%M:%SZ','now','-1 hours') FROM fetches WHERE url=?",
                         ("https://a.invalid/forums/x/",)).fetchone()[0]
    assert fresh == 1


def test_a_negative_result_expires(cfg, conn):
    calls = []

    def handler(req):
        calls.append(1)
        return httpx.Response(404) if len(calls) == 1 else httpx.Response(200, text=PAGE)

    f = make(cfg, conn, handler)
    assert f.get("https://a.invalid/t/", "thenewx").status == 404
    assert f.get("https://a.invalid/t/", "thenewx").from_cache
    _age(conn, "https://a.invalid/t/", cfg.crawl.negative_ttl_h + 1)
    assert f.get("https://a.invalid/t/", "thenewx").status == 200
    assert len(calls) == 2


def test_a_missing_cache_file_is_fetched_again(cfg, conn):
    calls = []
    f = make(cfg, conn, lambda req: calls.append(1) or httpx.Response(200, text=PAGE))
    f.get("https://a.invalid/t/", "thenewx")
    path = conn.execute("SELECT path FROM fetches").fetchone()[0]
    __import__("os").remove(path)
    assert f.get("https://a.invalid/t/", "thenewx").text == PAGE
    assert len(calls) == 2


def test_listing_and_thread_budgets_are_separate_and_per_run(cfg, conn):
    f = make(cfg, conn, lambda req: httpx.Response(200, text=PAGE))
    f.get("https://a.invalid/forums/1/", "thenewx", kind="listing", budget=1)
    with pytest.raises(BudgetExceeded, match="listing"):
        f.get("https://a.invalid/forums/2/", "thenewx", kind="listing", budget=1)
    f.get("https://a.invalid/threads/1/", "thenewx", budget=1)
    again = make(cfg, conn, lambda req: httpx.Response(200, text=PAGE))   # a new run starts a new budget
    again.get("https://a.invalid/forums/3/", "thenewx", kind="listing", budget=1)
    assert conn.execute("SELECT listing_count, fetch_count FROM sources WHERE id='thenewx'").fetchone()[:] == (2, 1)


def _forum(threads, next_url=""):
    items = "".join(
        f'<div class="structItem structItem--thread" data-author="a"><div class="structItem-title">'
        f'<a href="{u}" data-tp-primary="on">{t}</a></div></div>' for u, t in threads)
    nav = f'<a class="pageNav-jump pageNav-jump--next" href="{next_url}">Next</a>' if next_url else ""
    return f"<html><body>{items}{nav}</body></html>"


def _seed(conn, sid, **cfg_json):
    conn.execute("UPDATE sources SET config_json=? WHERE id=?", (json.dumps(cfg_json), sid))
    conn.commit()
    return conn.execute("SELECT * FROM sources WHERE id=?", (sid,)).fetchone()


BASE = "https://www.thenewx.org"


def test_discovery_stays_on_the_sources_site(cfg, conn):
    pages = {
        "/forums/a.1/": _forum([(f"{BASE}/threads/ok.1/", "How to fix a CV boot"),
                                ("https://evil.invalid/threads/x.2/", "How to install a lift")],
                               next_url="https://evil.invalid/forums/a.1/page-2"),
    }
    requested = []

    def handler(req):
        requested.append(str(req.url))
        return httpx.Response(200, text=pages.get(req.url.path, "<html></html>"))

    src = _seed(conn, "thenewx", seeds=[f"{BASE}/forums/a.1/"])
    discover(cfg, conn, make(cfg, conn, handler), src, log=lambda m: None)
    urls = [r[0] for r in conn.execute("SELECT url FROM threads")]
    assert urls == [f"{BASE}/threads/ok.1/"]
    assert all("evil" not in u for u in requested)


def test_pagination_state_persists_and_a_cycle_ends_the_walk(cfg, conn):
    p1, p2 = f"{BASE}/forums/a.1/", f"{BASE}/forums/a.1/page-2"
    pages = {"/forums/a.1/": _forum([(f"{BASE}/threads/one.1/", "How to one")], next_url=p2),
             "/forums/a.1/page-2": _forum([(f"{BASE}/threads/two.2/", "How to two")], next_url=p1)}
    calls = []

    def handler(req):
        calls.append(req.url.path)
        return httpx.Response(200, text=pages[req.url.path])

    cfg.crawl.max_listing_fetches = 1
    src = _seed(conn, "thenewx", seeds=[p1])
    with pytest.raises(BudgetExceeded):
        discover(cfg, conn, make(cfg, conn, handler), src, log=lambda m: None)
    assert dict(conn.execute("SELECT url, state FROM frontier")) == {p1: "done", p2: "queued"}
    cfg.crawl.max_listing_fetches = 10
    discover(cfg, conn, make(cfg, conn, handler), src, log=lambda m: None)
    assert calls == ["/forums/a.1/", "/forums/a.1/page-2"]                   # page 1 is not walked again
    assert {r[0] for r in conn.execute("SELECT url FROM threads")} == {f"{BASE}/threads/one.1/", f"{BASE}/threads/two.2/"}
    # the next pass starts over from the seeds; fresh listings come from the cache
    discover(cfg, conn, make(cfg, conn, handler), src, log=lambda m: None)
    assert len(calls) == 2


def test_source_inputs_are_validated_before_any_request(cfg, conn):
    src = _seed(conn, "thenewx", seeds=["https://elsewhere.invalid/forums/x/"], thread_urls=["ftp://www.thenewx.org/t"])
    problems = validate_source(src)
    assert any("elsewhere.invalid" in p for p in problems) and any("ftp://" in p for p in problems)
    calls = []
    with pytest.raises(SourceInvalid):
        discover(cfg, conn, make(cfg, conn, lambda r: calls.append(1) or httpx.Response(200)), src, log=lambda m: None)
    assert calls == []


def test_a_source_with_no_inputs_is_zero_yield_not_done(cfg, conn):
    from xw.stages import State, inspect_source
    src = _seed(conn, "clubfrontier")
    assert validate_source(src) == []
    assert discover(cfg, conn, make(cfg, conn, lambda r: httpx.Response(200)), src, log=lambda m: None) == 0
    result = inspect_source(cfg, conn, "clubfrontier", crawl_only=True)
    assert result.state == State.EMPTY and "no seeds or thread_urls" in result.reason

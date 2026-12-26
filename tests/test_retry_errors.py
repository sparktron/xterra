"""`xw retry-errors`: threads whose download failed go back in the queue, and nothing else does."""
from __future__ import annotations

import httpx
import pytest

from xw.cli import main
from xw.crawl import harvest, requeue_failed
from xw.fetch import Fetcher

DROPPED = "RemoteProtocolError: Server disconnected without sending a response."


def _thread(conn, n, status="error", error=DROPPED, source="thenewx", priority=2, views=0):
    conn.execute("INSERT INTO threads(id, source_id, url, title, status, error, priority, views) VALUES(?,?,?,?,?,?,?,?)",
                 (n, source, f"https://www.thenewx.org/threads/t.{n}/", f"Thread {n}", status, error, priority, views))
    conn.commit()


def _state(conn):
    return {r["id"]: (r["status"], r["error"]) for r in conn.execute("SELECT id, status, error FROM threads")}


def test_only_failed_downloads_are_requeued(conn):
    _thread(conn, 1)
    _thread(conn, 2, error="transient: HTTP 502 on https://www.thenewx.org/threads/t.2/ after 3 attempts")
    _thread(conn, 3, error="extraction failed: invalid JSON")
    _thread(conn, 4)            # text was stored: this is not a download that never arrived
    conn.execute("INSERT INTO chunks(thread_id, idx, text) VALUES(4, 0, 'text')")
    _thread(conn, 5, status="skipped", error="robots.txt")
    _thread(conn, 6, status="fetched", error="")
    _thread(conn, 7, status="extracted", error="")
    before = _state(conn)
    assert [r["id"] for r in requeue_failed(conn)] == [1, 2]
    after = _state(conn)
    assert after[1] == after[2] == ("queued", "")
    assert {k: v for k, v in after.items() if k > 2} == {k: v for k, v in before.items() if k > 2}


def test_a_blocked_or_disabled_source_is_never_requeued(conn):
    _thread(conn, 1)
    _thread(conn, 2, source="clubfrontier")
    conn.execute("UPDATE sources SET status='blocked' WHERE id='thenewx'")
    conn.execute("UPDATE sources SET enabled=0 WHERE id='clubfrontier'")
    before = _state(conn)
    assert requeue_failed(conn) == []
    assert _state(conn) == before


def test_source_and_limit_narrow_the_retry_in_harvest_order(conn):
    _thread(conn, 1, views=10)
    _thread(conn, 2, views=99)
    _thread(conn, 3, priority=1)
    _thread(conn, 4, source="clubfrontier")
    assert [r["id"] for r in requeue_failed(conn, source="thenewx", limit=2)] == [3, 2]
    assert {k for k, v in _state(conn).items() if v[0] == "queued"} == {2, 3}


def test_dry_run_lists_the_threads_and_changes_nothing(root, conn, capsys):
    _thread(conn, 1)
    before = _state(conn)
    assert main(["--root", str(root), "retry-errors", "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "Thread 1" in out and "would requeue 1 thread(s)" in out
    assert _state(conn) == before
    assert main(["--root", str(root), "retry-errors"]) == 0
    assert "requeued 1 thread(s)" in capsys.readouterr().out
    assert _state(conn)[1] == ("queued", "")


@pytest.mark.parametrize("limit", ["0", "-1"])
def test_a_limit_below_one_is_refused(root, conn, limit):
    _thread(conn, 1)
    with pytest.raises(SystemExit):
        main(["--root", str(root), "retry-errors", "--limit", limit])
    assert _state(conn)[1] == ("error", DROPPED)


def test_an_unknown_source_is_refused(root, conn, capsys):
    _thread(conn, 1)
    assert main(["--root", str(root), "retry-errors", "--source", "no-such-source"]) == 1
    assert "no-such-source" in capsys.readouterr().out
    assert _state(conn)[1] == ("error", DROPPED)


def test_a_requeued_thread_is_harvested_and_a_dropped_connection_is_retried(cfg, conn, fixtures):
    """End to end: the thread that failed on one dropped connection reads normally when the first retry drops too."""
    _thread(conn, 1)
    page = (fixtures / "xenforo_thread.html").read_text(encoding="utf-8")
    calls = []

    def handler(req):
        calls.append(str(req.url))
        if len(calls) == 1:
            raise httpx.RemoteProtocolError("Server disconnected without sending a response.")
        return httpx.Response(200, text=page)

    client = httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=False)
    fetcher = Fetcher(cfg, conn, client=client, sleep=lambda s: None)
    source = conn.execute("SELECT * FROM sources WHERE id='thenewx'").fetchone()
    cfg.crawl.max_thread_pages = 1
    assert harvest(cfg, conn, fetcher, source, log=lambda m: None) == 0 and calls == []   # an error is not picked up
    requeue_failed(conn)
    assert harvest(cfg, conn, fetcher, source, log=lambda m: None) == 1
    assert len(calls) == 2
    assert _state(conn)[1] == ("fetched", "")
    assert conn.execute("SELECT COUNT(*) FROM chunks WHERE thread_id=1").fetchone()[0] >= 1

"""Task 10: page snapshots, thread revisions and normalized posts, one path for saved files and fetched pages,
bounded retries for transient failures and a named reason for every partial thread."""
from __future__ import annotations

import json

import httpx
import pytest

from xw.cli import main
from xw.crawl import harvest
from xw.fetch import Blocked, Fetcher
from xw.ingest import ingest_file
from xw.stages import State, inspect_source

BASE = "https://www.thenewx.org"
BODY = "Remove the two 14mm bolts on the lower control arm bracket and swap the bushing before torquing. " * 6


def post(pid, author, text, date="2014-05-01T10:00:00+0000"):
    return (f'<article class="message message--post js-post" id="js-post-{pid}" data-author="{author}">'
            f'<div class="message-attribution-main"><a href="/threads/t.1/post-{pid}"><time class="u-dt" '
            f'datetime="{date}">x</time></a></div><div class="bbWrapper">{text}</div></article>')


def page(title, posts, next_url=""):
    nav = f'<a class="pageNav-jump pageNav-jump--next" href="{next_url}">Next</a>' if next_url else ""
    return f'<html><body><h1 class="p-title-value">{title}</h1>{"".join(posts)}{nav}</body></html>'


def fetcher(cfg, conn, handler, slept=None):
    client = httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=False)
    return Fetcher(cfg, conn, client=client, sleep=(slept.append if slept is not None else (lambda s: None)))


def queue(conn, url=f"{BASE}/threads/t.1/"):
    conn.execute("INSERT INTO threads(source_id, url, title, status) VALUES('thenewx', ?, 'How to swap arms', 'queued')", (url,))
    conn.commit()
    return conn.execute("SELECT id FROM threads WHERE url=?", (url,)).fetchone()[0]


def src(conn):
    return conn.execute("SELECT * FROM sources WHERE id='thenewx'").fetchone()


def revisions(conn, tid):
    return conn.execute("SELECT * FROM thread_revisions WHERE thread_id=? ORDER BY id", (tid,)).fetchall()


# --- saved files ---------------------------------------------------------------------------------------------

def test_replaying_the_same_file_is_idempotent(cfg, conn, tmp_path):
    f = tmp_path / "arms.md"
    f.write_text(BODY)
    tid = ingest_file(cfg, conn, f, url="https://forum.invalid/t/1", title="arms", author="dan")
    chunk_ids = [r[0] for r in conn.execute("SELECT id FROM chunks WHERE thread_id=?", (tid,))]
    assert ingest_file(cfg, conn, f, url="https://forum.invalid/t/1", title="arms", author="dan") == tid
    assert [r[0] for r in conn.execute("SELECT id FROM chunks WHERE thread_id=?", (tid,))] == chunk_ids
    (rev,) = revisions(conn, tid)
    assert rev["complete"] == 1 and rev["origin"] == "file"
    assert conn.execute("SELECT revision_id FROM threads WHERE id=?", (tid,)).fetchone()[0] == rev["id"]
    snap = conn.execute("SELECT * FROM page_snapshots WHERE revision_id=?", (rev["id"],)).fetchall()
    assert len(snap) == 1 and snap[0]["path"] == str(f.resolve())


def test_a_changed_file_before_extraction_replaces_the_pending_chunks(cfg, conn, tmp_path):
    f = tmp_path / "arms.md"
    f.write_text(BODY)
    tid = ingest_file(cfg, conn, f, url="https://forum.invalid/t/1", title="arms", author="dan")
    f.write_text(BODY + " Torque the bracket bolts to 80 ft-lb.")
    ingest_file(cfg, conn, f, url="https://forum.invalid/t/1", title="arms", author="dan")
    old, new = revisions(conn, tid)
    rows = conn.execute("SELECT revision_id, text FROM chunks WHERE thread_id=?", (tid,)).fetchall()
    assert {r["revision_id"] for r in rows} == {new["id"]} and "80 ft-lb" in rows[0]["text"]


def test_a_changed_file_after_extraction_is_a_new_revision_and_never_mixed(cfg, conn, tmp_path):
    f = tmp_path / "arms.md"
    f.write_text(BODY)
    tid = ingest_file(cfg, conn, f, url="https://forum.invalid/t/1", title="arms", author="dan")
    conn.execute("UPDATE chunks SET status='done' WHERE thread_id=?", (tid,))
    conn.execute("UPDATE threads SET status='extracted' WHERE id=?", (tid,))
    conn.commit()
    before = conn.execute("SELECT id, text, revision_id FROM chunks WHERE thread_id=?", (tid,)).fetchall()
    f.write_text(BODY + " Torque the bracket bolts to 80 ft-lb.")
    assert ingest_file(cfg, conn, f, url="https://forum.invalid/t/1", title="arms", author="dan") == tid
    old, new = revisions(conn, tid)
    after = conn.execute("SELECT id, text, revision_id FROM chunks WHERE thread_id=?", (tid,)).fetchall()
    assert [tuple(r) for r in after] == [tuple(r) for r in before]          # extracted chunks untouched
    t = conn.execute("SELECT status, revision_id, error FROM threads WHERE id=?", (tid,)).fetchone()
    assert t["status"] == "revised" and t["revision_id"] == old["id"] and f"r{new['id']}" in t["error"]
    assert conn.execute("SELECT count(*) FROM posts WHERE revision_id=?", (new["id"],)).fetchone()[0] == 1
    res = inspect_source(cfg, conn, "manual", crawl_only=True)
    assert res.state == State.INCOMPLETE and "revised" in res.reason


def test_two_files_cannot_share_one_url(cfg, conn, tmp_path):
    a, b = tmp_path / "a.md", tmp_path / "b.md"
    a.write_text(BODY)
    b.write_text(BODY + " other")
    assert main(["--root", str(cfg.root), "ingest", str(a), str(b), "--url", "https://forum.invalid/t/9"]) != 0
    assert conn.execute("SELECT count(*) FROM threads WHERE url='https://forum.invalid/t/9'").fetchone()[0] == 0


# --- fetched pages ---------------------------------------------------------------------------------------------

def test_posts_are_normalized_with_ids_permalinks_and_hashes_and_duplicates_are_dropped(cfg, conn):
    p2 = f"{BASE}/threads/t.1/page-2"
    pages = {"/threads/t.1/": page("How to swap arms", [post(1, "op", BODY), post(2, "bob", "Did this too, 80 ft-lb on mine.")], p2),
             "/threads/t.1/page-2": page("How to swap arms", [post(2, "bob", "Did this too, 80 ft-lb on mine."),
                                                              post(3, "cy", "It did not fix the clunk for me.")])}
    tid = queue(conn)
    harvest(cfg, conn, fetcher(cfg, conn, lambda r: httpx.Response(200, text=pages[r.url.path])), src(conn), log=lambda m: None)
    (rev,) = revisions(conn, tid)
    rows = conn.execute("SELECT * FROM posts WHERE revision_id=? ORDER BY ordinal", (rev["id"],)).fetchall()
    assert [(r["ordinal"], r["original_id"], r["author"]) for r in rows] == [(1, "js-post-1", "op"), (2, "js-post-2", "bob"),
                                                                            (3, "js-post-3", "cy")]
    assert rows[1]["permalink"] == f"{BASE}/threads/t.1/post-2" and rows[1]["posted"].startswith("2014-05-01")
    assert len(rows[0]["body_hash"]) == 64 and rev["duplicates"] == 1 and rev["complete"] == 1 and rev["pages"] == 2
    assert conn.execute("SELECT count(*) FROM page_snapshots WHERE revision_id=?", (rev["id"],)).fetchone()[0] == 2
    assert {r[0] for r in conn.execute("SELECT revision_id FROM chunks WHERE thread_id=?", (tid,))} == {rev["id"]}


def test_a_missing_middle_page_stores_nothing_and_names_the_page(cfg, conn):
    p2, p3 = f"{BASE}/threads/t.1/page-2", f"{BASE}/threads/t.1/page-3"
    pages = {"/threads/t.1/": httpx.Response(200, text=page("T", [post(1, "op", BODY)], p2)),
             "/threads/t.1/page-2": httpx.Response(404)}
    tid = queue(conn)
    harvest(cfg, conn, fetcher(cfg, conn, lambda r: pages[r.url.path]), src(conn), log=lambda m: None)
    t = conn.execute("SELECT status, error FROM threads WHERE id=?", (tid,)).fetchone()
    assert t["status"] == "error" and "page 2" in t["error"] and "404" in t["error"]
    assert revisions(conn, tid) == [] and conn.execute("SELECT count(*) FROM chunks").fetchone()[0] == 0


def test_the_page_limit_keeps_what_was_read_as_an_incomplete_revision(cfg, conn):
    cfg.crawl.max_thread_pages = 15

    def handler(r):
        n = int(r.url.path.rsplit("-", 1)[1]) if "page-" in r.url.path else 1
        return httpx.Response(200, text=page("T", [post(n, f"u{n}", f"Reply {n}: " + BODY)], f"{BASE}/threads/t.1/page-{n + 1}"))

    tid = queue(conn)
    harvest(cfg, conn, fetcher(cfg, conn, handler), src(conn), log=lambda m: None)
    (rev,) = revisions(conn, tid)
    assert rev["complete"] == 0 and "page limit 15" in rev["reason"] and rev["pages"] == 15
    assert conn.execute("SELECT count(*) FROM posts WHERE revision_id=?", (rev["id"],)).fetchone()[0] == 15
    assert conn.execute("SELECT status FROM threads WHERE id=?", (tid,)).fetchone()[0] == "fetched"


def test_a_pagination_cycle_ends_the_thread_with_a_reason(cfg, conn):
    p1, p2 = f"{BASE}/threads/t.1/", f"{BASE}/threads/t.1/page-2"
    pages = {"/threads/t.1/": page("T", [post(1, "op", BODY)], p2), "/threads/t.1/page-2": page("T", [post(2, "b", BODY)], p1)}
    calls = []
    tid = queue(conn)
    harvest(cfg, conn, fetcher(cfg, conn, lambda r: calls.append(1) or httpx.Response(200, text=pages[r.url.path])),
            src(conn), log=lambda m: None)
    (rev,) = revisions(conn, tid)
    assert len(calls) == 2 and "pagination" in rev["reason"]


def test_transient_failures_are_retried_with_a_bounded_delay(cfg, conn):
    seq = [httpx.Response(502), httpx.Response(200, text=page("T", [post(1, "op", BODY)]))]
    slept: list[float] = []
    tid = queue(conn)
    harvest(cfg, conn, fetcher(cfg, conn, lambda r: seq.pop(0), slept), src(conn), log=lambda m: None)
    assert conn.execute("SELECT status FROM threads WHERE id=?", (tid,)).fetchone()[0] == "fetched"
    assert slept and max(slept) <= cfg.crawl.max_retry_delay_s


def test_a_persistent_transient_failure_is_a_named_terminal_error(cfg, conn):
    calls = []

    def handler(r):
        calls.append(1)
        raise httpx.ConnectTimeout("timed out")

    tid = queue(conn)
    harvest(cfg, conn, fetcher(cfg, conn, handler), src(conn), log=lambda m: None)
    t = conn.execute("SELECT status, error FROM threads WHERE id=?", (tid,)).fetchone()
    assert t["status"] == "error" and t["error"].startswith("transient:") and len(calls) == 3


def test_a_refusal_is_not_a_thread_error(cfg, conn):
    p2 = f"{BASE}/threads/t.1/page-2"
    pages = {"/threads/t.1/": httpx.Response(200, text=page("T", [post(1, "op", BODY)], p2)), "/threads/t.1/page-2": httpx.Response(403)}
    tid = queue(conn)
    with pytest.raises(Blocked):
        harvest(cfg, conn, fetcher(cfg, conn, lambda r: pages[r.url.path]), src(conn), log=lambda m: None)
    assert conn.execute("SELECT status, error FROM threads WHERE id=?", (tid,)).fetchone()[:] == ("queued", "")
    assert revisions(conn, tid) == []


def test_an_unchanged_reread_of_an_extracted_thread_from_before_revisions_is_adopted(cfg, conn):
    pages = {"/threads/t.1/": page("How to swap arms", [post(1, "op", BODY), post(2, "bob", "Same here, 80 ft-lb on mine. " * 3)])}
    tid = queue(conn)
    handler = lambda r: httpx.Response(200, text=pages[r.url.path])
    harvest(cfg, conn, fetcher(cfg, conn, handler), src(conn), log=lambda m: None)
    # make it look like a thread extracted before Task 10, then queue it again
    conn.execute("DELETE FROM thread_revisions"); conn.execute("DELETE FROM posts"); conn.execute("DELETE FROM page_snapshots")
    conn.execute("UPDATE chunks SET status='done', revision_id=NULL")
    conn.execute("UPDATE threads SET status='queued', revision_id=NULL")
    conn.commit()
    harvest(cfg, conn, fetcher(cfg, conn, handler), src(conn), log=lambda m: None)
    (rev,) = revisions(conn, tid)
    assert conn.execute("SELECT status, revision_id FROM threads WHERE id=?", (tid,)).fetchone()[:] == ("extracted", rev["id"])
    assert {r[0] for r in conn.execute("SELECT revision_id FROM chunks")} == {rev["id"]}

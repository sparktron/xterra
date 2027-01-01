"""Offline regressions for thread acquisition and revision refresh."""
import hashlib
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from test_revisions import BASE, BODY, fetcher, page, post, queue, revisions, src
from xw.crawl import _same_posts, discover, harvest, requeue_failed
from xw.ingest import ingest_file
from xw.parse.base import Post
from xw.stages import State, inspect_source

URL = f"{BASE}/threads/t.1/"
SECOND = f"{URL}page-2"


def test_harvest_refuses_offsite_pagination_even_with_a_mock_fetcher(cfg, conn):
    tid = queue(conn)
    calls = []

    def get(url, *args, **kwargs):
        calls.append(url)
        return SimpleNamespace(status=200, text=page("Arms", [post(1, "op", BODY)], "https://offsite.invalid/next"))

    harvest(cfg, conn, SimpleNamespace(get=get), src(conn))
    assert calls == [URL]
    (revision,) = revisions(conn, tid)
    assert not revision["complete"] and "off-site" in revision["reason"]
    assert inspect_source(cfg, conn, "thenewx", crawl_only=True).state == State.INCOMPLETE


def test_incomplete_reading_is_retryable_and_records_a_complete_reading_with_identical_posts(cfg, conn):
    tid = queue(conn)
    cyclic = True

    def handler(req):
        body = page("Arms", [post(1, "op", BODY)], URL if cyclic else "")
        return httpx.Response(200, text=body)

    harvest(cfg, conn, fetcher(cfg, conn, handler), src(conn))
    assert inspect_source(cfg, conn, "thenewx", crawl_only=True).state == State.INCOMPLETE
    assert [row["id"] for row in requeue_failed(conn, "thenewx")] == [tid]
    cyclic = False
    harvest(cfg, conn, fetcher(cfg, conn, handler), src(conn))
    before, after = revisions(conn, tid)
    assert before["complete"] == 0 and after["complete"] == 1
    assert inspect_source(cfg, conn, "thenewx", crawl_only=True).state == State.COMPLETE


def test_due_refresh_revalidates_all_pages_and_keeps_extracted_evidence(cfg, conn):
    cfg.crawl.thread_refresh_h = 24
    tid = queue(conn)
    calls = []
    edited = False
    new_reply = False

    def handler(req):
        path = req.url.path
        validator = req.headers.get("if-none-match")
        calls.append((path, validator))
        if path == "/threads/t.1/":
            if validator == '"op"' and not edited:
                return httpx.Response(304)
            return httpx.Response(200, headers={"etag": '"op2"' if edited else '"op"'},
                                  text=page("Arms", [post(1, "op", BODY + (" edited" if edited else ""))], SECOND))
        etag = '"reply2"' if new_reply else '"reply"'
        if validator == etag:
            return httpx.Response(304)
        posts = [post(2, "reply", BODY)]
        if new_reply:
            posts.append(post(3, "new", "The bushing did not solve the clunk."))
        return httpx.Response(200, headers={"etag": etag}, text=page("Arms", posts))

    def harvest_once():
        return harvest(cfg, conn, fetcher(cfg, conn, handler), src(conn))

    harvest_once()
    conn.execute("UPDATE chunks SET status='done' WHERE thread_id=?", (tid,))
    conn.execute("UPDATE threads SET status='extracted' WHERE id=?", (tid,))
    conn.commit()
    chunks_before = [tuple(row) for row in conn.execute("SELECT * FROM chunks WHERE thread_id=?", (tid,))]
    assert harvest_once() == 0
    assert len(calls) == 2

    def age():
        conn.execute("UPDATE thread_acquisitions SET checked_at='2000-01-01T00:00:00Z' WHERE thread_id=?", (tid,))
        conn.commit()

    age()
    harvest_once()
    assert calls[-2:] == [("/threads/t.1/", '"op"'), ("/threads/t.1/page-2", '"reply"')]
    assert len(revisions(conn, tid)) == 1

    age()
    new_reply = True
    harvest_once()
    assert calls[-2:] == [("/threads/t.1/", '"op"'), ("/threads/t.1/page-2", '"reply"')]
    original, appended = revisions(conn, tid)
    assert conn.execute("SELECT count(*) FROM posts WHERE revision_id=?", (appended["id"],)).fetchone()[0] == 3

    age()
    edited = True
    harvest_once()
    assert calls[-2:] == [("/threads/t.1/", '"op"'), ("/threads/t.1/page-2", '"reply2"')]
    latest = revisions(conn, tid)[-1]
    assert latest["id"] > appended["id"]
    assert conn.execute("SELECT text FROM posts WHERE revision_id=? AND ordinal=1", (latest["id"],)).fetchone()[0].endswith("edited")
    assert [tuple(row) for row in conn.execute("SELECT * FROM chunks WHERE thread_id=?", (tid,))] == chunks_before
    status, revision_id = conn.execute("SELECT status, revision_id FROM threads WHERE id=?", (tid,)).fetchone()
    assert (status, revision_id) == ("revised", original["id"])


@pytest.mark.parametrize("legacy", [False, True])
def test_new_listing_reply_count_refreshes_before_the_interval(cfg, conn, legacy):
    cfg.crawl.thread_refresh_h = 24
    tid = queue(conn)
    visits = []
    reply_count = 0

    def get(url, *args, **kwargs):
        if kwargs.get("kind") == "listing":
            listing = (f'<div class="structItem--thread"><div class="structItem-title"><a href="{URL}">Arms</a></div>'
                       f'<div class="structItem-cell--meta"><dl class="pairs"><dt>Replies</dt><dd>{reply_count}</dd></dl></div></div>')
            return SimpleNamespace(status=200, text=listing)
        visits.append(kwargs.get("refresh", False))
        return SimpleNamespace(status=200, text=page("Arms", [post(1, "op", BODY)]))

    conn.execute("UPDATE sources SET config_json=? WHERE id='thenewx'", ('{"seeds":["' + BASE + '/forums/arms/"]}',))
    conn.commit()
    fake = SimpleNamespace(get=get)
    discover(cfg, conn, fake, src(conn))
    harvest(cfg, conn, fake, src(conn))
    if legacy:
        conn.execute("DELETE FROM thread_acquisitions")
        conn.commit()
    reply_count = 1
    discover(cfg, conn, fake, src(conn))
    assert conn.execute("SELECT replies FROM threads WHERE id=?", (tid,)).fetchone()[0] == 1
    harvest(cfg, conn, fake, src(conn))
    assert visits == [False, True]


def test_manual_revision_keeps_the_original_file_bytes_after_edit(cfg, conn, tmp_path):
    saved = tmp_path / "arms.md"
    original = BODY.encode() + b"\r\n"
    saved.write_bytes(original)
    tid = ingest_file(cfg, conn, saved, url="https://saved.invalid/arms")
    saved.write_text(BODY + "Edited")
    ingest_file(cfg, conn, saved, url="https://saved.invalid/arms")

    old, new = revisions(conn, tid)
    old_snapshot, new_snapshot = conn.execute(
        "SELECT * FROM page_snapshots WHERE revision_id IN (?, ?) ORDER BY revision_id", (old["id"], new["id"])
    ).fetchall()
    assert old_snapshot["path"] == new_snapshot["path"] == str(saved)
    assert old_snapshot["body_hash"] == hashlib.sha256(original).hexdigest()
    assert Path(old_snapshot["archive_path"]).read_bytes() == original
    assert Path(new_snapshot["archive_path"]).read_bytes() == saved.read_bytes()


def test_legacy_chunk_matching_checks_attribution_headers_and_word_boundaries():
    posts = [Post(author="op", posted="2014-05-01T10:00:00+0000", text="Use a lock nut.")]
    chunk = "THREAD: Arms\n\n### Post 1 by op (2014-05-01)\nUse a lock\n nut."
    assert _same_posts([chunk], posts)
    assert not _same_posts([chunk.replace("by op", "by other")], posts)
    assert not _same_posts([chunk.replace("2014-05-01", "2014-05-02")], posts)
    assert not _same_posts([chunk, "A chunk with no post headers"], posts)
    assert not _same_posts([chunk.replace("lock\n nut", "locknut")], posts)


def test_refresh_with_an_empty_middle_page_keeps_active_revision_and_can_retry(cfg, conn):
    tid = queue(conn)
    empty = False

    def handler(req):
        if req.url.path == "/threads/t.1/":
            return httpx.Response(200, text=page("Arms", [post(1, "op", BODY)], SECOND))
        posts = [] if empty else [post(2, "reply", BODY)]
        return httpx.Response(200, text=page("Arms", posts))

    def harvest_once():
        harvest(cfg, conn, fetcher(cfg, conn, handler), src(conn))

    harvest_once()
    (old,) = revisions(conn, tid)
    conn.execute("UPDATE thread_acquisitions SET checked_at='2000-01-01T00:00:00Z' WHERE thread_id=?", (tid,))
    conn.commit()
    empty = True
    harvest_once()
    assert [row["id"] for row in revisions(conn, tid)] == [old["id"]]
    assert conn.execute("SELECT status, revision_id FROM threads WHERE id=?", (tid,)).fetchone()[:] == ("fetched", old["id"])
    assert inspect_source(cfg, conn, "thenewx", crawl_only=True).state == State.INCOMPLETE
    (retry,) = requeue_failed(conn, "thenewx")
    assert "page 2" in retry["error"] and "no posts parsed" in retry["error"]
    empty = False
    harvest_once()
    assert [row["id"] for row in revisions(conn, tid)] == [old["id"]]
    assert inspect_source(cfg, conn, "thenewx", crawl_only=True).state == State.COMPLETE

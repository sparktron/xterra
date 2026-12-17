"""Discovery (forum listings -> thread queue) and harvest (thread pages -> text chunks)."""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from dataclasses import dataclass
from typing import Callable

from .config import Config
from .db import now
from .fetch import BudgetExceeded, Disallowed, FetchError, Fetcher
from .parse import get_adapter
from .parse.base import Post, same_site

DEFAULT_HINTS = ["how to", "how-to", "diy", "write-up", "writeup", "faq", "guide", "tutorial", "install", "swap", "replace", "fix"]
DEFAULT_SKIP = ["for sale", "classified", "marketplace", "off topic", "off-topic", "introduc", "meet", "event", "vendor", "giveaway"]
JUNK_TITLE = re.compile(r"\b(wtb|wts|fs:|f/s|for sale|wanted|meet ?up|introduc\w*|welcome|new member|hello from|raffle|giveaway)\b", re.I)

Log = Callable[[str], None]


class SourceInvalid(Exception):
    """A source's configured inputs break the collection policy. Nothing was requested."""


def source_budget(cfg: Config, source: sqlite3.Row) -> int:
    return cfg.crawl.max_fetches_primary if source["is_primary"] else cfg.crawl.max_fetches_per_source


def source_inputs(source: sqlite3.Row) -> tuple[list[str], list[str]]:
    scfg = json.loads(source["config_json"] or "{}")
    return list(scfg.get("seeds") or []), list(scfg.get("thread_urls") or [])


def validate_source(source: sqlite3.Row) -> list[str]:
    """Problems with a source's configured inputs: an unknown adapter, a missing base URL, or a seed or thread URL that
    is not http(s) on the source's own site. A source with no inputs is valid and simply yields nothing."""
    problems: list[str] = []
    try:
        get_adapter(source["adapter"])
    except ValueError as exc:
        problems.append(str(exc))
    base = source["base_url"] or ""
    seeds, thread_urls = source_inputs(source)
    if (seeds or thread_urls) and not base.startswith(("http://", "https://")):
        problems.append(f"base_url {base!r} is not an http(s) URL")
    for label, urls in (("seed", seeds), ("thread_url", thread_urls)):
        for u in urls:
            if not str(u).startswith(("http://", "https://")):
                problems.append(f"{label} {u} is not an http(s) URL")
            elif base and not same_site(u, base):
                problems.append(f"{label} {u} is not on {base}")
    return problems


def _add_thread(conn: sqlite3.Connection, source_id: str, url: str, title: str, kind: str, priority: float,
                author: str = "", views: int = 0, replies: int = 0) -> bool:
    cur = conn.execute(
        "INSERT OR IGNORE INTO threads(source_id, url, title, author, kind, priority, views, replies) VALUES(?,?,?,?,?,?,?,?)",
        (source_id, url, title, author, kind, priority, views, replies),
    )
    return cur.rowcount > 0


def _enqueue(conn: sqlite3.Connection, sid: str, url: str, depth: int, page_no: int) -> bool:
    """Queue a listing for this pass. False if it is already queued or was walked in this pass (a pagination cycle)."""
    return conn.execute("INSERT OR IGNORE INTO frontier(source_id, url, depth, page_no, state, updated_at) "
                        "VALUES(?,?,?,?, 'queued', ?)", (sid, url, depth, page_no, now())).rowcount > 0


def discover(cfg: Config, conn: sqlite3.Connection, fetcher: Fetcher, source: sqlite3.Row, log: Log = print) -> int:
    """Walk forum listings from the seeds, queue threads (pinned first, then how-to-looking titles).

    The walk's frontier is stored (`frontier`), so a run stopped by its budget resumes where it stopped. When a pass
    has finished, the next one starts again from the seeds: listings younger than `crawl.listing_ttl_h` come from the
    cache, older ones are re-requested conditionally. Thread links, subforums and next pages leave the source's site
    never."""
    problems = validate_source(source)
    if problems:
        raise SourceInvalid("; ".join(problems))
    scfg = json.loads(source["config_json"] or "{}")
    adapter = get_adapter(source["adapter"])
    hints = [h.lower() for h in scfg.get("howto_hints", DEFAULT_HINTS)]
    skip = [s.lower() for s in scfg.get("skip_forums", DEFAULT_SKIP)]
    sid = source["id"]
    budget = cfg.crawl.max_listing_fetches
    ttl = cfg.crawl.listing_ttl_h * 3600
    base = source["base_url"]
    added = 0
    seeds, thread_urls = source_inputs(source)

    for url in thread_urls:
        added += _add_thread(conn, sid, url, "", "howto", 1.0)
    if not seeds:
        conn.commit()
        if not thread_urls:
            log("  no seeds or thread_urls configured: nothing to discover")
        return added

    if not conn.execute("SELECT 1 FROM frontier WHERE source_id=? AND state='queued'", (sid,)).fetchone():
        conn.execute("DELETE FROM frontier WHERE source_id=?", (sid,))     # a finished pass: start a new one
        for u in seeds:
            _enqueue(conn, sid, u, 0, 1)
        conn.commit()

    while True:
        row = conn.execute("SELECT url, depth, page_no FROM frontier WHERE source_id=? AND state='queued' "
                           "ORDER BY rowid LIMIT 1", (sid,)).fetchone()
        if row is None:
            break
        url, depth, page_no = row["url"], row["depth"], row["page_no"]
        try:
            res = fetcher.get(url, sid, budget=budget, kind="listing", max_age=ttl)
        except Disallowed:
            log(f"  skip (robots): {url}")
            conn.execute("UPDATE frontier SET state='done', updated_at=? WHERE source_id=? AND url=?", (now(), sid, url))
            conn.commit()
            continue
        except (BudgetExceeded, FetchError):
            conn.commit()
            raise
        if res.status != 200:
            raise FetchError(f"listing HTTP {res.status}: {url}")
        page = adapter.parse_forum(res.text, url)
        for t in page.threads:
            if not same_site(t.url, base):
                continue
            if JUNK_TITLE.search(t.title):
                continue
            if t.pinned:
                kind, prio = "pinned", 0.0
            elif any(h in t.title.lower() for h in hints):
                kind, prio = "howto", 1.0
            else:
                kind, prio = "discussion", 2.0
            added += _add_thread(conn, sid, t.url, t.title, kind, prio, t.author, t.views, t.replies)
        for title, sub in page.subforums:
            if depth < cfg.crawl.max_forum_depth and same_site(sub, base) and not any(w in title.lower() for w in skip):
                _enqueue(conn, sid, sub, depth + 1, 1)
        nxt = page.next_url
        if nxt and same_site(nxt, base) and page_no < cfg.crawl.max_forum_pages:
            if not _enqueue(conn, sid, nxt, depth, page_no + 1):
                log(f"  pagination returns to a walked page, stopping that forum: {nxt}")
        conn.execute("UPDATE frontier SET state='done', updated_at=? WHERE source_id=? AND url=?", (now(), sid, url))
        conn.commit()
    conn.commit()
    log(f"  discovered {added} new threads")
    return added


# A thread titled as a write-up opens with its author's guide. Mixed into one chunk with twenty replies, the small
# model returns that guide as several two-step fragments, so the author's opening posts get chunks of their own,
# marked with GUIDE_MARK on the second line (extract.py then asks for the guide's whole step list in one call).
GUIDE_TITLE = re.compile(r"\b(how[\s-]?to|diy|write[\s-]?up|walk[\s-]?through|step[\s-]by[\s-]step|pictorial|tutorial|procedure)\b", re.I)
GUIDE_MARK = "GUIDE: the thread author's own write-up, without the replies"


def is_guide_title(title: str) -> bool:
    t = title.strip()
    return bool(GUIDE_TITLE.search(t)) and not t.endswith("?")   # "How to remove the rear seat?" is a question


def is_guide_chunk(text: str) -> bool:
    lines = text.split("\n", 2)
    return len(lines) > 1 and lines[1] == GUIDE_MARK


def build_chunks(title: str, posts: list[Post], max_chars: int, min_chars: int, min_post_chars: int,
                 guide_first: bool = False) -> list[str]:
    """Group posts into LLM-sized chunks at post boundaries; split oversized posts at paragraphs. With `guide_first`,
    the opening run of posts by the thread's author is chunked on its own when it holds at least `min_chars`."""
    lead = 0
    if guide_first and posts and posts[0].author:
        while lead < len(posts) and posts[lead].author == posts[0].author:
            lead += 1
    blocks: list[str] = []
    n_guide = 0   # blocks that come from the author's opening posts
    for i, p in enumerate(posts):
        if i > 0 and len(p.text) < min_post_chars:
            continue  # "bump", "thanks", "subscribed"
        header = f"### Post {i + 1}" + (f" by {p.author}" if p.author else "") + (f" ({p.posted[:10]})" if p.posted else "")
        body = p.text
        before = len(blocks)
        if len(body) + len(header) > max_chars:
            room = max(200, max_chars - len(header) - 12)
            paras, cur = body.split("\n\n"), ""
            for para in paras:
                while len(para) > room:  # a single oversized paragraph is split, never truncated
                    if cur:
                        blocks.append(f"{header} (part)\n{cur}")
                        cur = ""
                    blocks.append(f"{header} (part)\n{para[:room]}")
                    para = para[room:]
                if len(cur) + len(para) + 2 > room and cur:
                    blocks.append(f"{header} (part)\n{cur}")
                    cur = ""
                cur += ("\n\n" if cur and para else "") + para
            if cur:
                blocks.append(f"{header} (part)\n{cur}")
        else:
            blocks.append(f"{header}\n{body}")
        if i < lead:
            n_guide += len(blocks) - before

    def pack(bs: list[str]) -> list[str]:
        chunks: list[str] = []
        cur = ""
        for b in bs:
            if cur and len(cur) + len(b) + 2 > max_chars:
                chunks.append(cur)
                cur = ""
            cur += ("\n\n" if cur else "") + b
        if cur:
            chunks.append(cur)
        return chunks

    guide = pack(blocks[:n_guide])
    if sum(map(len, guide)) < min_chars:   # no real write-up up front (a one-line opener): chunk as a discussion
        guide, n_guide = [], 0
    rest = pack(blocks[n_guide:])
    rest = [c for c in rest if len(c) >= min_chars] or rest[:1]   # keep short replies: one may correct a step
    heads = [GUIDE_MARK] * len(guide) + [""] * len(rest)
    return [f"THREAD: {title}" + ("" if i == 0 else " (continued)") + (f"\n{h}" if h else "") + "\n\n" + c
            for i, (c, h) in enumerate(zip(guide + rest, heads))]


@dataclass
class Snapshot:
    """One page (or saved file) as read: where it came from and the hash of its bytes."""
    page_no: int
    url: str
    body_hash: str
    path: str = ""


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def normalize_posts(posts: list[Post]) -> tuple[list[Post], int]:
    """Drop repeats of an earlier post (some forums repeat the opening post on every page, and a page read twice repeats
    all of them): same forum post id, or, without ids, the same author, date and body. Returns (posts, repeats)."""
    seen: set[tuple[str, ...]] = set()
    kept: list[Post] = []
    for p in posts:
        key = ("id", p.post_id) if p.post_id else ("body", p.author, p.posted, _sha(p.text))
        if key in seen:
            continue
        seen.add(key)
        kept.append(p)
    return kept, len(posts) - len(kept)


def _settle(conn: sqlite3.Connection, thread_id: int) -> None:
    """A re-read that changed nothing puts a re-queued thread back where its chunks say it is."""
    conn.execute("UPDATE threads SET status=CASE WHEN EXISTS(SELECT 1 FROM chunks WHERE thread_id=? AND status IN "
                 "('pending','error')) THEN 'fetched' ELSE 'extracted' END, error='' "
                 "WHERE id=? AND status IN ('queued','fetched','skipped','error')", (thread_id, thread_id))
    conn.commit()


def store_thread(cfg: Config, conn: sqlite3.Connection, thread_id: int, title: str, posts: list[Post], pages: int, *,
                 snapshots: list[Snapshot] | None = None, complete: bool = True, reason: str = "",
                 origin: str = "fetch") -> int:
    """Record one reading of a thread as a revision and chunk it. The one path for fetched pages and saved files.

    The same posts again change nothing. Different posts become a new revision: if no chunk of the thread has been
    extracted yet, its pending chunks are replaced by the new revision's; otherwise the thread is marked `revised` and
    keeps its extracted chunks, so chunks of two readings are never mixed. Returns the number of chunks built."""
    posts, repeats = normalize_posts(posts)
    content = _sha(json.dumps([[p.post_id, p.author, p.posted, _sha(p.text)] for p in posts]))
    t = conn.execute("SELECT url, title, revision_id FROM threads WHERE id=?", (thread_id,)).fetchone()
    row = conn.execute("SELECT id FROM thread_revisions WHERE thread_id=? AND content_hash=?", (thread_id, content)).fetchone()
    if row and row["id"] == t["revision_id"]:
        _settle(conn, thread_id)
        return conn.execute("SELECT count(*) FROM chunks WHERE thread_id=? AND revision_id=?", (thread_id, row["id"])).fetchone()[0]
    if row:
        rid = row["id"]
    else:
        rid = conn.execute(
            "INSERT INTO thread_revisions(thread_id, content_hash, origin, pages, complete, reason, duplicates, created_at) "
            "VALUES(?,?,?,?,?,?,?,?)", (thread_id, content, origin, pages, int(complete), reason, repeats, now())).lastrowid
        for s_ in snapshots or []:
            conn.execute("INSERT OR REPLACE INTO page_snapshots(revision_id, page_no, url, body_hash, path) VALUES(?,?,?,?,?)",
                         (rid, s_.page_no, s_.url, s_.body_hash, s_.path))
        for i, p in enumerate(posts, 1):
            conn.execute("INSERT INTO posts(revision_id, ordinal, original_id, author, permalink, posted, body_hash, text) "
                         "VALUES(?,?,?,?,?,?,?,?)", (rid, i, p.post_id, p.author, p.permalink, p.posted, _sha(p.text), p.text))
    chunks = build_chunks(
        title, posts, cfg.extract.max_chunk_chars, cfg.extract.min_chunk_chars, cfg.crawl.min_post_chars,
        guide_first=is_guide_title(t["title"] or title),
    )
    used = conn.execute("SELECT idx, text FROM chunks WHERE thread_id=? AND status != 'pending' ORDER BY idx",
                        (thread_id,)).fetchall()
    if used:
        current = [r["text"] for r in conn.execute("SELECT text FROM chunks WHERE thread_id=? ORDER BY idx", (thread_id,))]
        if t["revision_id"] is None and current == chunks:
            # a thread read before revisions existed, read again unchanged: adopt the reading, change nothing else
            conn.execute("UPDATE threads SET revision_id=? WHERE id=?", (rid, thread_id))
            conn.execute("UPDATE chunks SET revision_id=? WHERE thread_id=?", (rid, thread_id))
            _settle(conn, thread_id)
            return len(chunks)
        conn.execute("UPDATE threads SET status='revised', error=? WHERE id=?",
                     (f"revision r{rid} differs from the extracted reading"
                      f"{' r' + str(t['revision_id']) if t['revision_id'] else ''}; its facts are kept until it is "
                      f"re-extracted", thread_id))
        conn.commit()
        return 0
    first = posts[0] if posts else None
    conn.execute(
        "UPDATE threads SET title=COALESCE(NULLIF(?, ''), title), author=COALESCE(NULLIF(?, ''), author), posted=?, "
        "pages_fetched=?, status='fetched', error='', revision_id=? WHERE id=?",
        (title, first.author if first else "", first.posted if first else "", pages, rid, thread_id),
    )
    pending = [r[0] for r in conn.execute("SELECT text FROM chunks WHERE thread_id=? ORDER BY idx", (thread_id,))]
    if pending == chunks:     # the same chunks again: keep their rows (and ids), only name the revision
        conn.execute("UPDATE chunks SET revision_id=? WHERE thread_id=?", (rid, thread_id))
    else:
        conn.execute("DELETE FROM chunks WHERE thread_id=? AND status='pending'", (thread_id,))
        for idx, text in enumerate(chunks):
            conn.execute("INSERT INTO chunks(thread_id, idx, text, revision_id) VALUES(?,?,?,?)", (thread_id, idx, text, rid))
    conn.commit()
    return len(chunks)


def harvest(cfg: Config, conn: sqlite3.Connection, fetcher: Fetcher, source: sqlite3.Row, limit: int | None = None,
            log: Log = print) -> int:
    """Read queued threads page by page. A thread is stored only as a whole reading: a page that fails after the
    first one stores nothing and names the page (`partial fetch: ...`); a transient failure that outlasts its retries
    is `transient: ...`; a refusal (401/402/403) stops the source and leaves the thread queued. Stopping at the page
    limit or at a page already read keeps what was read as an incomplete revision with the reason."""
    adapter = get_adapter(source["adapter"])
    sid = source["id"]
    budget = source_budget(cfg, source)
    rows = conn.execute(
        "SELECT * FROM threads WHERE source_id=? AND status='queued' ORDER BY priority, views DESC, id", (sid,)
    ).fetchall()
    done = 0
    limit_pages = cfg.crawl.max_thread_pages
    for t in rows[: limit or None]:
        url, posts, title = t["url"], [], t["title"]
        snaps: list[Snapshot] = []
        visited: set[str] = set()
        failure, incomplete = "", ""
        try:
            while url:
                if url in visited:
                    incomplete = f"pagination returned to page already read: {url}"
                    break
                if len(snaps) >= limit_pages:
                    incomplete = f"page limit {limit_pages} reached; later pages not read (next: {url})"
                    break
                visited.add(url)
                res = fetcher.get(url, sid, budget=budget)
                if res.status != 200:
                    failure = (f"HTTP {res.status}" if not snaps else
                               f"partial fetch: HTTP {res.status} on page {len(snaps) + 1} ({url})")
                    break
                tp = adapter.parse_thread(res.text, url)
                if not snaps:
                    title = tp.title or title  # later pages must not overwrite the title
                path = conn.execute("SELECT path FROM fetches WHERE url=?", (url,)).fetchone()
                snaps.append(Snapshot(len(snaps) + 1, url, _sha(res.text), (path[0] or "") if path else ""))
                posts.extend(tp.posts)
                url = tp.next_url or ""
        except Disallowed:
            conn.execute("UPDATE threads SET status='skipped', error='robots.txt' WHERE id=?", (t["id"],))
            conn.commit()
            continue
        except FetchError as exc:
            msg = str(exc)
            if snaps and not msg.startswith("transient:"):
                msg = f"partial fetch: page {len(snaps) + 1}: {msg}"
            conn.execute("UPDATE threads SET status='error', error=? WHERE id=?", (msg[:300], t["id"]))
            conn.commit()
            continue
        except BudgetExceeded:
            log("  fetch budget reached; remaining threads stay queued")
            break
        if failure and snaps:
            conn.execute("UPDATE threads SET status='error', error=? WHERE id=?", (failure[:300], t["id"]))
            conn.commit()
            continue
        if not posts:
            conn.execute("UPDATE threads SET status='skipped', error=? WHERE id=?", (failure or "no posts parsed", t["id"]))
            conn.commit()
            continue
        n = store_thread(cfg, conn, t["id"], title, posts, len(snaps), snapshots=snaps, complete=not incomplete,
                         reason=incomplete, origin="fetch")
        done += 1
        if incomplete:
            log(f"  incomplete: {incomplete}")
        log(f"  harvested: {title[:70]} ({len(snaps)} page(s), {n} chunk(s))")
    return done

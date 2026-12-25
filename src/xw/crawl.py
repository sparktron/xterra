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


# A short reply is kept when it can carry evidence: a number or code, a negation, an outcome or correction, or advice
# that names a check, an action or a part. Labelled on the 200-thread replay (docs/PHASE-2-IMPLEMENTATION.md, Task 11).
_SHORT_EVIDENCE = re.compile(
    r"\d|n't\b|\b(?:"
    r"no|not|never|nope|none|nothing|without|wrong|actually|instead|correction|"                      # negation
    r"fix\w*|work(?:s|ed|ing)?|solved|resolved|cured|gone|still|again|fail\w*|broke\w*|leak\w*|update\w*|"
    r"turned out|good now|complete|did the trick|helped|"                                              # outcome
    r"check\w*|replace\w*|adjust\w*|torque\w*|align\w*|bleed\w*|burp\w*|relearn|reset|swap\w*|install\w*|"
    r"clean\w*|tight\w*|loosen\w*|connect\w*|lift\w*|wore|wear\w*|noise|noisy|loud\w*|bend\w*|fit\w*|remove\w*|pull\w*|test\w*|measure\w*|sounds like|likely|probably|"  # advice
    r"fuse\w*|fusable|fusible|link\w*|relay\w*|sensor\w*|connector\w*|ground\w*|wir\w*|harness|switch\w*|"
    r"bearing\w*|joint\w*|rod\w*|rack\w*|axle\w*|pinion|diff\w*|locker|coil\w*|spring\w*|shock\w*|strut\w*|"
    r"spacer\w*|bushing\w*|bolt\w*|nut\w*|hose\w*|bulb\w*|resistor|throttle|cat|exhaust|manual|fsm|"
    r"continuity|volt\w*|ohm\w*|code\w*|cel|abs|vdc|oem"                                            # parts
    r")\b",
    re.I)


def short_post_exclusion(text: str) -> str:
    """Why a short post is left out of the chunks, or "" when it may carry evidence and is kept."""
    if not text.strip():
        return "empty post"
    if re.fullmatch(r"\W*\+\s*1\W*", text):
        return "short post without a number, code, negation or outcome"   # "+1" is agreement, not a value
    if _SHORT_EVIDENCE.search(text):
        return ""
    return "short post without a number, code, negation or outcome"


@dataclass(frozen=True)
class Span:
    """One chunk and the posts it holds (1-based ordinals, as in the "### Post N" headers)."""
    text: str
    first: int
    last: int


def build_spans(title: str, posts: list[Post], max_chars: int, min_chars: int, min_post_chars: int,
                guide_first: bool = False, excluded: list[tuple[int, str]] | None = None) -> list[Span]:
    """Group posts into LLM-sized chunks at post boundaries; split oversized posts at paragraphs into numbered parts.
    A short post is left out only when it cannot carry evidence (`short_post_exclusion`), and each one left out is
    appended to `excluded` with its reason. No chunk is dropped: a short last group joins the chunk before it when it
    fits, or stays a chunk of its own. Packing runs from the first post, so posts added later move no earlier chunk.
    With `guide_first`, the opening run of posts by the thread's author is chunked on its own when it holds at least
    `min_chars`; a later post by that author is headed "(thread author)"."""
    lead = 0
    opener = posts[0].author if posts else ""
    if guide_first and opener:
        while lead < len(posts) and posts[lead].author == opener:
            lead += 1
    blocks: list[tuple[int, str]] = []
    n_guide = 0   # blocks that come from the author's opening posts
    for i, p in enumerate(posts):
        n = i + 1
        if i > 0 and len(p.text) < min_post_chars and (why := short_post_exclusion(p.text)):
            if excluded is not None:
                excluded.append((n, why))
            continue
        header = f"### Post {n}" + (f" by {p.author}" if p.author else "") + (f" ({p.posted[:10]})" if p.posted else "")
        if i > 0 and opener and p.author == opener and i >= lead:
            header += " (thread author)"
        body = p.text
        before = len(blocks)
        if len(body) + len(header) > max_chars:
            room = max(200, max_chars - len(header) - 20)
            parts: list[str] = []
            cur = ""
            for para in body.split("\n\n"):
                while len(para) > room:  # a single oversized paragraph is split, never truncated
                    if cur:
                        parts.append(cur)
                        cur = ""
                    parts.append(para[:room])
                    para = para[room:]
                if len(cur) + len(para) + 2 > room and cur:
                    parts.append(cur)
                    cur = ""
                cur += ("\n\n" if cur and para else "") + para
            if cur:
                parts.append(cur)
            blocks += [(n, f"{header} (part {k} of {len(parts)})\n{part}") for k, part in enumerate(parts, 1)]
        else:
            blocks.append((n, f"{header}\n{body}"))
        if i < lead:
            n_guide += len(blocks) - before

    def pack(bs: list[tuple[int, str]]) -> list[tuple[str, int, int]]:
        out: list[tuple[str, int, int]] = []
        cur, first, last = "", 0, 0
        for n, b in bs:
            if cur and len(cur) + len(b) + 2 > max_chars:
                out.append((cur, first, last))
                cur = ""
            if not cur:
                first = n
            cur += ("\n\n" if cur else "") + b
            last = n
        if cur:
            out.append((cur, first, last))
        # a short last group may hold the answer: join it to the chunk before when it fits, never drop it
        if len(out) > 1 and len(out[-1][0]) < min_chars and len(out[-2][0]) + len(out[-1][0]) + 2 <= max_chars:
            (a, f, _), (b, _, l) = out[-2], out[-1]
            out[-2:] = [(a + "\n\n" + b, f, l)]
        return out

    guide = pack(blocks[:n_guide])
    if sum(len(c) for c, _, _ in guide) < min_chars:   # no real write-up up front (a one-line opener): a discussion
        guide, n_guide = [], 0
    rest = pack(blocks[n_guide:])
    heads = [GUIDE_MARK] * len(guide) + [""] * len(rest)
    return [Span(f"THREAD: {title}" + ("" if i == 0 else " (continued)") + (f"\n{h}" if h else "") + "\n\n" + c, f, l)
            for i, ((c, f, l), h) in enumerate(zip(guide + rest, heads))]


def build_chunks(title: str, posts: list[Post], max_chars: int, min_chars: int, min_post_chars: int,
                 guide_first: bool = False, excluded: list[tuple[int, str]] | None = None) -> list[str]:
    """The chunk texts of `build_spans`."""
    return [s.text for s in build_spans(title, posts, max_chars, min_chars, min_post_chars, guide_first, excluded)]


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


_HEADER_NO = re.compile(r"^### Post (\d+)\b[^\n]*$", re.M)


def _same_posts(chunks: list[str], posts: list[Post]) -> bool:
    """Whether every post the stored chunks quote is, word for word, the same post in this reading (whitespace and
    how a long post was cut into parts aside). Chunks made by an older chunker that left some posts out still match."""
    seen: dict[int, list[str]] = {}
    for text in chunks:
        heads = list(_HEADER_NO.finditer(text))
        for i, h in enumerate(heads):
            end = heads[i + 1].start() if i + 1 < len(heads) else len(text)
            seen.setdefault(int(h[1]), []).append(text[h.end():end])
    squash = lambda x: re.sub(r"\s+", "", x)
    return bool(seen) and all(0 < n <= len(posts) and squash("".join(parts)) == squash(posts[n - 1].text)
                              for n, parts in seen.items())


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
    excluded: list[tuple[int, str]] = []
    spans = build_spans(
        title, posts, cfg.extract.max_chunk_chars, cfg.extract.min_chunk_chars, cfg.crawl.min_post_chars,
        guide_first=is_guide_title(t["title"] or title), excluded=excluded,
    )
    chunks = [s_.text for s_ in spans]
    if not row:
        why = dict(excluded)
        for i, p in enumerate(posts, 1):
            conn.execute("INSERT INTO posts(revision_id, ordinal, original_id, author, permalink, posted, body_hash, text, "
                         "excluded) VALUES(?,?,?,?,?,?,?,?,?)",
                         (rid, i, p.post_id, p.author, p.permalink, p.posted, _sha(p.text), p.text, why.get(i, "")))
    used = conn.execute("SELECT idx, text FROM chunks WHERE thread_id=? AND status != 'pending' ORDER BY idx",
                        (thread_id,)).fetchall()
    if used:
        current = [r["text"] for r in conn.execute("SELECT text FROM chunks WHERE thread_id=? ORDER BY idx", (thread_id,))]
        if t["revision_id"] is None and (current == chunks or _same_posts(current, posts)):
            # a thread read before revisions existed, read again unchanged: adopt the reading and keep its chunks,
            # even when today's chunker would cut them differently (re-chunking is a re-extraction decision)
            conn.execute("UPDATE threads SET revision_id=? WHERE id=?", (rid, thread_id))
            conn.execute("UPDATE chunks SET revision_id=? WHERE thread_id=?", (rid, thread_id))
            for r_ in conn.execute("SELECT id, text FROM chunks WHERE thread_id=?", (thread_id,)).fetchall():
                ns = [int(n) for n in _HEADER_NO.findall(r_["text"])]
                if ns:
                    conn.execute("UPDATE chunks SET first_post=?, last_post=? WHERE id=?", (min(ns), max(ns), r_["id"]))
            _settle(conn, thread_id)
            return len(current)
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
    if pending == chunks:     # the same chunks again: keep their rows (and ids), only name the revision and spans
        for idx, s_ in enumerate(spans):
            conn.execute("UPDATE chunks SET revision_id=?, first_post=?, last_post=? WHERE thread_id=? AND idx=?",
                         (rid, s_.first, s_.last, thread_id, idx))
    else:
        conn.execute("DELETE FROM chunks WHERE thread_id=? AND status='pending'", (thread_id,))
        for idx, s_ in enumerate(spans):
            conn.execute("INSERT INTO chunks(thread_id, idx, text, revision_id, first_post, last_post) VALUES(?,?,?,?,?,?)",
                         (thread_id, idx, s_.text, rid, s_.first, s_.last))
    conn.commit()
    return len(chunks)


def requeue_failed(conn: sqlite3.Connection, source: str | None = None, limit: int | None = None,
                   dry_run: bool = False) -> list[sqlite3.Row]:
    """Put threads whose download failed back in the queue, in harvest order, and return them as they were. `harvest`
    reads only queued threads, so without this a failed download is never tried again. A thread that stored text, one
    that failed in extraction, a skipped one, and a blocked or disabled source are left alone. Makes no request."""
    rows = conn.execute(
        "SELECT t.* FROM threads t JOIN sources s ON s.id=t.source_id WHERE t.status='error' "
        "AND t.error NOT LIKE 'extraction failed%' AND s.enabled=1 AND s.status != 'blocked' "
        "AND NOT EXISTS (SELECT 1 FROM chunks c WHERE c.thread_id=t.id) AND (? IS NULL OR t.source_id=?) "
        "ORDER BY s.rank, t.priority, t.views DESC, t.id LIMIT ?",
        (source, source, -1 if limit is None else limit)).fetchall()
    if not dry_run:
        conn.executemany("UPDATE threads SET status='queued', error='' WHERE id=? AND status='error'",
                         [(r["id"],) for r in rows])
        conn.commit()
    return rows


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

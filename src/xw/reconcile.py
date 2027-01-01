"""Offline reconciliation of historical chunks against the local forum cache."""
from __future__ import annotations

import hashlib
import json
import sqlite3
from collections import Counter
from contextlib import closing
from pathlib import Path

from .config import Config
from .crawl import _same_posts, normalize_posts
from .parse import get_adapter
from .parse.base import same_site


def audit_thread(cfg, conn, thread):
    """A cache match is a candidate for review. Never infer a historical revision ID."""
    result = {"thread_id": thread["id"], "source": thread["source_id"], "page_hashes": []}

    def finish(reason):
        return dict(result, reason=reason)

    url = thread["url"]
    seen = set()
    posts = []
    adapter = get_adapter(thread["adapter"])
    while url:
        if url in seen or len(seen) >= thread["pages_fetched"] or not same_site(thread["url"], url):
            return finish("incomplete pagination")
        seen.add(url)
        row = conn.execute("SELECT path FROM fetches WHERE url=? AND source_id=? AND status=200",
                           (url, thread["source_id"])).fetchone()
        if not row or not row[0]:
            return finish("no cached page")
        path = Path(row[0]).resolve()
        if not path.is_relative_to(cfg.cache_dir.resolve()):
            return finish("outside cache")
        try:
            data = path.read_bytes()
        except OSError:
            return finish("missing file")
        result["page_hashes"].append(hashlib.sha256(data).hexdigest())
        page = adapter.parse_thread(data.decode("utf-8", errors="replace"), url)
        if not page.posts:
            return finish("empty parse")
        posts.extend(page.posts)
        url = page.next_url

    if len(seen) != thread["pages_fetched"]:
        return finish("incomplete pagination")
    chunks = [row[0] for row in conn.execute("SELECT text FROM chunks WHERE thread_id=? ORDER BY idx",
                                             (thread["id"],))]
    normalized, _ = normalize_posts(posts)
    return finish("matching evidence" if _same_posts(chunks, normalized) else "different evidence")


def command(args):
    cfg = Config.load(args.root)
    counts = Counter()
    with closing(sqlite3.connect(cfg.db_path.resolve().as_uri() + "?mode=ro", uri=True)) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute("BEGIN")
        for thread in conn.execute(
            "SELECT t.id,t.url,t.source_id,t.pages_fetched,s.adapter,s.type FROM threads t "
            "JOIN sources s ON s.id=t.source_id WHERE t.revision_id IS NULL AND (? IS NULL OR t.source_id=?) "
            "ORDER BY t.id", (args.source, args.source)
        ):
            if thread["type"] == "manual":
                result = {"thread_id": thread["id"], "source": thread["source_id"], "reason": "manual file required"}
            else:
                result = audit_thread(cfg, conn, thread)
            counts[result["reason"]] += 1
            if args.detail:
                print(json.dumps(result))
    print(json.dumps({"legacy_threads": sum(counts.values()), "by_reason": counts}, sort_keys=True))
    return 0

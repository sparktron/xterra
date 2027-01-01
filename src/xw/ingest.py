"""Ingest pages or notes you saved yourself (HTML, text or markdown) as threads of the `manual` source.

Use this for content you are entitled to read but that a site does not let bots fetch. Respecting a
site's terms for how you save and use that content is up to you; the wiki rewrites facts in original
wording and attributes the original URL.
"""
from __future__ import annotations

import hashlib
import sqlite3
from pathlib import Path
from tempfile import NamedTemporaryFile

from .config import Config
from .crawl import Snapshot, store_thread
from .parse import generic, xenforo
from .parse.base import Post, ThreadPage
from .generations import source_generation

MANUAL_SOURCE = "manual"


def _parse_html(html: str, url: str) -> ThreadPage:
    page = xenforo.parse_thread(html, url)
    if page.posts:
        return page
    return generic.parse_thread(html, url)


def ingest_file(cfg: Config, conn: sqlite3.Connection, path: Path, *, url: str = "", title: str = "", author: str = "",
                posted: str = "", kind: str = "manual", source: str = MANUAL_SOURCE) -> int | None:
    """Create/refresh a manual thread from a local file. Returns the thread id, or None if nothing usable. `source`
    picks the manual source, and with it the wiki generation (`manual` is second-gen, `manual-gen1` first-gen)."""
    suffix = path.suffix.lower()
    raw = path.read_bytes()
    text = raw.decode("utf-8", errors="replace").replace("\r\n", "\n").replace("\r", "\n")
    key = url or f"file://{path.resolve()}"
    if suffix in (".html", ".htm", ".xhtml"):
        page = _parse_html(text, key)
        posts, ttl = page.posts, page.title
    else:
        posts, ttl = [Post(author=author, posted=posted, text=text.strip())], path.stem.replace("_", " ")
    if not posts or not any(p.text for p in posts):
        return None
    if title:
        ttl = title
    conn.execute(
        "INSERT OR IGNORE INTO threads(source_id, url, title, author, kind, priority, status) VALUES(?,?,?,?,?,?, 'queued')",
        (source, key, ttl, author, kind, 1.0),
    )
    row = conn.execute("SELECT id, status, source_id FROM threads WHERE url=?", (key,)).fetchone()
    old_gen, new_gen = source_generation(cfg, row["source_id"]), source_generation(cfg, source)
    if row["source_id"] != source and old_gen != new_gen:
        # the thread keeps its first source, so its facts would go to the old source's generation: refuse, don't hide it
        raise ValueError(f"{key} is already ingested under source `{row['source_id']}` ({old_gen or 'no generation'}); "
                         f"it cannot also be `{source}` ({new_gen or 'no generation'}). Use a different --url, or reset the "
                         f"thread first.")
    if author or posted:
        posts[0].author = posts[0].author or author
        posts[0].posted = posts[0].posted or posted
    # the same path as fetched pages: an unchanged file changes nothing; a changed file is a new revision, which
    # replaces pending chunks or, once the thread has been extracted, waits as `revised` (chunks are never mixed)
    digest = hashlib.sha256(raw).hexdigest()
    archive = cfg.cache_dir / "manual" / digest
    with conn:
        if not archive.exists():
            archive.parent.mkdir(parents=True, exist_ok=True)
            with NamedTemporaryFile(dir=archive.parent, delete=False) as staged:
                staged_path = Path(staged.name)
                try:
                    staged.write(raw)
                    staged.close()
                    staged_path.replace(archive)
                finally:
                    staged_path.unlink(missing_ok=True)
        snap = Snapshot(1, key, digest, str(path.resolve()), str(archive))
        conn.execute("DELETE FROM thread_acquisitions WHERE thread_id=?", (row["id"],))
        store_thread(cfg, conn, row["id"], ttl, posts, 1, snapshots=[snap], origin="file")
    return int(row["id"])

"""Read-only source coverage reporting."""
from __future__ import annotations

import json
import sqlite3
import sys
from collections import Counter
from contextlib import closing
from datetime import datetime, timezone

import yaml

from .config import Config
from .manual import load_store


def age_days(value, now):
    """Return elapsed whole days for an ISO timestamp, or None if unknown."""
    if not value:
        return None
    try:
        stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=timezone.utc)
    return max(0, (now - stamp).days)


def build_dashboard(cfg, *, now=None) -> dict:
    """Read a consistent SQLite snapshot and the curated factory fact store."""
    now = now or datetime.now(timezone.utc)
    path = cfg.db_path.resolve()
    if not path.is_file():
        raise FileNotFoundError(f"Database not found: {path}")
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA query_only=ON")
        conn.execute("BEGIN")
        stored = {r["id"]: dict(r) for r in conn.execute(
            "SELECT id, name, type, enabled, status, reason FROM sources")}
        configured = {s["id"]: s for s in cfg.sources}
        ids = set(configured) | set(stored)
        rows = []
        for sid in ids:
            state = stored.get(sid, {})
            spec = configured.get(sid, state)
            thread = conn.execute(
                "SELECT count(*) AS n FROM threads WHERE source_id=?", (sid,)).fetchone()
            revisions = conn.execute(
                "SELECT count(*) AS n, coalesce(sum(r.complete=0),0) AS incomplete, "
                "max(r.created_at) AS latest FROM thread_revisions r "
                "JOIN threads t ON t.id=r.thread_id WHERE t.source_id=?", (sid,)).fetchone()
            chunks = conn.execute(
                "SELECT count(*) AS n, coalesce(sum(c.status='pending'),0) AS pending "
                "FROM chunks c JOIN threads t ON t.id=c.thread_id WHERE t.source_id=?", (sid,)).fetchone()
            facts = conn.execute(
                "SELECT count(*) FROM facts f JOIN threads t ON t.id=f.thread_id "
                "WHERE t.source_id=?", (sid,)).fetchone()[0]
            verdicts = dict(conn.execute(
                "SELECT v.verdict,count(*) FROM verdicts v JOIN facts f ON f.id=v.fact_id "
                "JOIN threads t ON t.id=f.thread_id WHERE t.source_id=? AND v.by='local' "
                "GROUP BY v.verdict", (sid,)).fetchall())
            fetched = conn.execute(
                "SELECT max(fetched_at) FROM fetches WHERE source_id=?", (sid,)).fetchone()[0]
            verified = conn.execute(
                "SELECT max(v.created_at) FROM verdicts v JOIN facts f ON f.id=v.fact_id "
                "JOIN threads t ON t.id=f.thread_id WHERE t.source_id=? AND v.by='local'",
                (sid,)).fetchone()[0]
            status = state.get("status", "not-seeded")
            if status == "blocked":
                yield_status = "blocked"
            elif spec.get("type") == "manual":
                yield_status = "manual-with-facts" if facts else "manual-no-facts"
            elif not facts:
                yield_status = "zero-yield"
            else:
                yield_status = "has-facts"
            if yield_status == "blocked":
                detail = state.get("reason") or "Source blocked"
            elif yield_status == "zero-yield":
                detail = ("No threads collected" if not thread["n"] else
                          "No chunks collected" if not chunks["n"] else
                          "Chunks awaiting extraction" if chunks["pending"] else
                          "No facts extracted from collected chunks")
            else:
                detail = ""
            rows.append(dict(
                id=sid, name=spec.get("name", sid), generation=spec.get("generation"),
                type=spec.get("type", "forum"), enabled=spec.get("enabled", True),
                status=status, reason=state.get("reason", ""), yield_status=yield_status,
                yield_detail=detail,
                threads=thread["n"], revisions=revisions["n"],
                incomplete_revisions=revisions["incomplete"], chunks=chunks["n"],
                pending_chunks=chunks["pending"], facts=facts, local_verdicts=verdicts,
                latest_revision=revisions["latest"], latest_fetch=fetched,
                latest_local_verdict=verified,
                age_days=dict(fetch=age_days(fetched, now),
                              revision=age_days(revisions["latest"], now),
                              verification=age_days(verified, now))))
    rows.sort(key=lambda r: (r["generation"] != "second-gen", r["generation"] or "~", r["id"]))
    manual = Counter()
    manual_error = None
    try:
        for facts in load_store(cfg.root).values():
            manual.update(f.status for f in facts)
    except (OSError, ValueError, yaml.YAMLError) as exc:
        manual_error = str(exc)
    return dict(sources=rows, totals=dict(
        sources=len(rows), threads=sum(r["threads"] for r in rows),
        revisions=sum(r["revisions"] for r in rows),
        incomplete_revisions=sum(r["incomplete_revisions"] for r in rows),
        facts=sum(r["facts"] for r in rows),
        local_verdicts=dict(sum((Counter(r["local_verdicts"]) for r in rows), Counter())),
        yield_status=dict(Counter(r["yield_status"] for r in rows))), manual=dict(
        status="invalid" if manual_error else "available" if manual else "no-facts",
        facts=sum(manual.values()), by_status=dict(manual), error=manual_error))


def command(args) -> int:
    try:
        report = build_dashboard(Config.load(args.root))
    except (OSError, sqlite3.Error, ValueError) as exc:
        print(f"coverage: {exc}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        for row in report["sources"]:
            print(f"{row['generation'] or 'unknown'} {row['id']}: "
                  f"{row['yield_status']} ({row['status']})"
                  f"{': ' + row['yield_detail'] if row['yield_detail'] else ''}; "
                  f"{row['threads']} threads, {row['revisions']} revisions "
                  f"({row['incomplete_revisions']} incomplete), {row['facts']} facts, "
                  f"local verdicts {row['local_verdicts']}; "
                  f"fetch {row['latest_fetch'] or 'unknown'}, "
                  f"revision {row['latest_revision'] or 'unknown'}, "
                  f"verification {row['latest_local_verdict'] or 'unknown'}")
        print(f"Factory manual: {report['manual']}")
    return 0


def add_coverage_parser(subparsers) -> None:
    parser = subparsers.add_parser("coverage", help="Show read-only source coverage")
    parser.add_argument("--json", action="store_true", help="Print structured JSON")
    parser.set_defaults(fn=command)

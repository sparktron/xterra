"""SQLite state. Everything the pipeline does is resumable from this database."""
from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .decision_schema import DECISIONS

SCHEMA = """
CREATE TABLE IF NOT EXISTS sources(
  id TEXT PRIMARY KEY,
  rank INTEGER,
  name TEXT,
  base_url TEXT DEFAULT '',
  type TEXT DEFAULT 'forum',
  adapter TEXT DEFAULT 'generic',
  trust INTEGER DEFAULT 3,
  is_primary INTEGER DEFAULT 0,
  enabled INTEGER DEFAULT 1,
  status TEXT DEFAULT 'queued',          -- queued | in-progress | done | blocked
  reason TEXT DEFAULT '',
  fetch_count INTEGER DEFAULT 0,
  config_json TEXT DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS fetches(
  url TEXT PRIMARY KEY,
  source_id TEXT,
  status INTEGER,
  path TEXT,
  fetched_at TEXT
);
CREATE TABLE IF NOT EXISTS threads(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  source_id TEXT NOT NULL,
  url TEXT UNIQUE NOT NULL,
  title TEXT DEFAULT '',
  author TEXT DEFAULT '',
  posted TEXT DEFAULT '',
  kind TEXT DEFAULT 'discussion',        -- pinned | howto | discussion | manual
  priority REAL DEFAULT 2,
  views INTEGER DEFAULT 0,
  replies INTEGER DEFAULT 0,
  status TEXT DEFAULT 'queued',          -- queued | fetched | extracted | skipped | error | revised
  pages_fetched INTEGER DEFAULT 0,
  error TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS chunks(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  thread_id INTEGER NOT NULL,
  idx INTEGER NOT NULL,
  text TEXT NOT NULL,
  status TEXT DEFAULT 'pending',         -- pending | done | irrelevant | error
  attempts INTEGER DEFAULT 0,
  error TEXT DEFAULT '',
  UNIQUE(thread_id, idx)
);
CREATE TABLE IF NOT EXISTS facts(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  thread_id INTEGER NOT NULL,
  chunk_id INTEGER NOT NULL,
  fact_json TEXT NOT NULL,
  grounding_json TEXT NOT NULL,
  created_at TEXT
);
-- One row per checked claim. claim_key: summary | symptom:i | step:i | complete | tool:i | tip:i | mistake:i | spec:i |
--   part:i | dtc:i | applies | platform | difficulty | time
-- by='local'  -> verdict supported | partial | unsupported | decoy_failed   (local verifier model)
-- by='claude' -> verdict approve | reject | needs_human       (Claude review of source excerpts)
-- by='human'  -> same as claude; a human verdict overrides Claude's
-- (a reviewer's `correct` answer is not a verdict row: it goes to `corrections`)
CREATE TABLE IF NOT EXISTS verdicts(
  fact_id INTEGER NOT NULL,
  claim_key TEXT NOT NULL,
  by TEXT NOT NULL,
  verdict TEXT NOT NULL,
  note TEXT DEFAULT '',
  created_at TEXT,
  PRIMARY KEY(fact_id, claim_key, by)
);
-- How many verifier passes stood behind a local verdict. No row = a verdict from before this table (one pass), so raising
-- verify.consensus_runs makes a normal `xw verify` re-judge those claims without --redo.
CREATE TABLE IF NOT EXISTS verdict_runs(
  fact_id INTEGER NOT NULL,
  claim_key TEXT NOT NULL,
  runs INTEGER NOT NULL,
  PRIMARY KEY(fact_id, claim_key)
);
-- A human's confirm/reject of one claim, kept by CONTENT (thread + kind + normalised claim text) rather than fact id,
-- so it survives re-extraction: `triage.reapply_decisions` copies it onto any new fact that states the same claim.
CREATE TABLE IF NOT EXISTS human_decisions(
  thread_id INTEGER NOT NULL,
  claim_kind TEXT NOT NULL,              -- step | spec | complete | summary ... (claim_key without its index)
  claim_hash TEXT NOT NULL,
  claim_text TEXT NOT NULL,
  verdict TEXT NOT NULL,                 -- approve | reject | needs_human (for `complete`: steps right, list may be incomplete)
  note TEXT DEFAULT '',
  created_at TEXT,
  PRIMARY KEY(thread_id, claim_kind, claim_hash)
);
-- A reviewer's rewording of one prose claim (corrections.py), kept by CONTENT of the original claim like human_decisions,
-- so it follows the claim across a re-extraction that states the same text. Applied on load, re-checked against the
-- source every time; status: accepted | pending (Claude changed a number: a person must accept) | rejected.
CREATE TABLE IF NOT EXISTS corrections(
  thread_id INTEGER NOT NULL,
  claim_kind TEXT NOT NULL,              -- step | summary | tip | mistake | symptom
  claim_hash TEXT NOT NULL,              -- of the ORIGINAL claim text
  original TEXT NOT NULL,
  corrected TEXT NOT NULL,
  by TEXT NOT NULL,                      -- claude | human (who wrote the wording)
  status TEXT NOT NULL,
  note TEXT DEFAULT '',
  created_at TEXT,
  PRIMARY KEY(thread_id, claim_kind, claim_hash, by)
);
-- The step list a reviewer's `complete` verdict judged (hash of the claim text). Once a step of the fact is corrected,
-- only a `complete` verdict on the corrected list counts.
CREATE TABLE IF NOT EXISTS complete_lists(
  fact_id INTEGER NOT NULL,
  by TEXT NOT NULL,
  list_hash TEXT NOT NULL,
  PRIMARY KEY(fact_id, by)
);
-- One row per locally verified fact: planted false claims (decoys) shown to the verifier and how many it accepted.
CREATE TABLE IF NOT EXISTS decoy_checks(
  fact_id INTEGER NOT NULL,
  calls INTEGER,
  decoys INTEGER,
  accepted INTEGER,
  discarded INTEGER,
  created_at TEXT
);
CREATE TABLE IF NOT EXISTS log(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ts TEXT,
  msg TEXT
);
CREATE INDEX IF NOT EXISTS idx_threads_status ON threads(source_id, status, priority);
CREATE INDEX IF NOT EXISTS idx_chunks_status ON chunks(status, thread_id);
"""


# Each entry upgrades the preceding schema to the next version. Version 1 also
# adopts existing pre-versioned databases through the idempotent CREATE statements.
BINDINGS = """
CREATE TABLE IF NOT EXISTS verdict_identity(
  fact_id INTEGER NOT NULL, claim_key TEXT NOT NULL, by TEXT NOT NULL, signature TEXT NOT NULL,
  PRIMARY KEY(fact_id,claim_key,by)
);
CREATE TRIGGER IF NOT EXISTS forget_signature AFTER DELETE ON verdicts
BEGIN
  DELETE FROM verdict_identity WHERE fact_id=OLD.fact_id AND claim_key=OLD.claim_key AND by=OLD.by;
END;
"""
# Version 3 (Task 08): each fact's job assignment, recorded beside the untouched fact by `xw jobs --record`.
# Rows are history: a changed assignment supersedes the old row instead of overwriting it.
JOBS = """
CREATE TABLE IF NOT EXISTS job_assignments(
  id INTEGER PRIMARY KEY,
  fact_id INTEGER NOT NULL,
  fact_hash TEXT NOT NULL,
  generation TEXT,
  job_id TEXT,
  status TEXT NOT NULL,
  proposed_category TEXT NOT NULL DEFAULT '',
  proposed_title TEXT NOT NULL DEFAULT '',
  reason TEXT NOT NULL DEFAULT '',
  registry TEXT NOT NULL,
  assigned_at TEXT NOT NULL,
  superseded_at TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS job_assignment_current ON job_assignments(fact_id) WHERE superseded_at IS NULL;
"""
# Task 15: one writer per stage (`xw.lease`).
LEASES = """
CREATE TABLE IF NOT EXISTS leases (
    name        TEXT PRIMARY KEY,
    owner       TEXT NOT NULL,
    pid         INTEGER NOT NULL,
    host        TEXT NOT NULL,
    acquired_at TEXT NOT NULL,
    heartbeat   REAL NOT NULL
);
"""

# Task 09: one collection policy. Fetch rows know their kind (listing | thread) and validators for conditional
# refresh; listings get their own counter; discovery's frontier persists so an interrupted walk resumes.
COLLECTION = """
ALTER TABLE fetches ADD COLUMN kind TEXT NOT NULL DEFAULT 'thread';
ALTER TABLE fetches ADD COLUMN etag TEXT NOT NULL DEFAULT '';
ALTER TABLE fetches ADD COLUMN last_modified TEXT NOT NULL DEFAULT '';
ALTER TABLE sources ADD COLUMN listing_count INTEGER NOT NULL DEFAULT 0;
CREATE TABLE IF NOT EXISTS frontier(
  source_id TEXT NOT NULL,
  url TEXT NOT NULL,
  depth INTEGER NOT NULL,
  page_no INTEGER NOT NULL,
  state TEXT NOT NULL DEFAULT 'queued',  -- queued | done (this pass)
  updated_at TEXT,
  PRIMARY KEY(source_id, url)
);
"""
# Task 10: what was read, as revisions. A revision is one complete reading of a thread (every page, or a saved file):
# its pages' hashes, its normalized posts and whether it is complete (with the reason when not). Chunks name the
# revision they were built from, so two readings are never mixed. Rows from before this migration have no revision.
REVISIONS = """
CREATE TABLE IF NOT EXISTS thread_revisions(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  thread_id INTEGER NOT NULL,
  content_hash TEXT NOT NULL,            -- sha256 over the normalized posts (id, author, date, body hash)
  origin TEXT NOT NULL,                  -- fetch | file
  pages INTEGER NOT NULL,
  complete INTEGER NOT NULL,             -- 0: something was not read; `reason` names it
  reason TEXT NOT NULL DEFAULT '',
  duplicates INTEGER NOT NULL DEFAULT 0, -- posts dropped as repeats of an earlier post
  created_at TEXT NOT NULL,
  UNIQUE(thread_id, content_hash)
);
CREATE TABLE IF NOT EXISTS page_snapshots(
  revision_id INTEGER NOT NULL,
  page_no INTEGER NOT NULL,
  url TEXT NOT NULL,
  body_hash TEXT NOT NULL,               -- sha256 of the page or file as read
  path TEXT NOT NULL DEFAULT '',         -- raw cache file or the saved file
  PRIMARY KEY(revision_id, page_no)
);
CREATE TABLE IF NOT EXISTS posts(
  revision_id INTEGER NOT NULL,
  ordinal INTEGER NOT NULL,              -- 1-based position after duplicates are dropped
  original_id TEXT NOT NULL DEFAULT '',  -- the forum's post id, when the page has one
  author TEXT NOT NULL DEFAULT '',
  permalink TEXT NOT NULL DEFAULT '',
  posted TEXT NOT NULL DEFAULT '',
  body_hash TEXT NOT NULL,
  text TEXT NOT NULL,
  PRIMARY KEY(revision_id, ordinal)
);
ALTER TABLE threads ADD COLUMN revision_id INTEGER;
ALTER TABLE chunks ADD COLUMN revision_id INTEGER;
"""
# Task 11: a chunk names the posts it holds, and a post left out of the chunks says why.
SPANS = """
ALTER TABLE chunks ADD COLUMN first_post INTEGER;
ALTER TABLE chunks ADD COLUMN last_post INTEGER;
ALTER TABLE posts ADD COLUMN excluded TEXT NOT NULL DEFAULT '';
"""

ARCHIVE = """
ALTER TABLE page_snapshots ADD COLUMN archive_path TEXT NOT NULL DEFAULT '';
"""

ACQUISITIONS = """
CREATE TABLE IF NOT EXISTS thread_acquisitions(
  thread_id INTEGER PRIMARY KEY REFERENCES threads(id) ON DELETE CASCADE,
  checked_at TEXT NOT NULL,
  state TEXT NOT NULL CHECK(state IN ('queued','incomplete','failed','complete')),
  error TEXT NOT NULL DEFAULT '',
  replies INTEGER NOT NULL DEFAULT 0
);
"""

RESUME = """
ALTER TABLE thread_acquisitions ADD COLUMN validated_pages TEXT NOT NULL DEFAULT '[]';
"""

MIGRATIONS = (SCHEMA, BINDINGS, JOBS, LEASES, COLLECTION, REVISIONS, SPANS, DECISIONS, ARCHIVE, ACQUISITIONS, RESUME)


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


_ADD_COLUMN = re.compile(r"^\s*ALTER\s+TABLE\s+(\w+)\s+ADD\s+COLUMN\s+(\w+)", re.I)


def _column_exists(conn: sqlite3.Connection, statement: str) -> bool:
    """True when `statement` adds a column the table already has. An unversioned database is adopted by replaying
    every migration, so an added column must be as idempotent as CREATE TABLE IF NOT EXISTS."""
    m = _ADD_COLUMN.match(statement)
    if not m:
        return False
    return any(r[1] == m.group(2) for r in conn.execute(f"PRAGMA table_info({m.group(1)})"))


def connect(path: str | Path) -> sqlite3.Connection:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=60)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    try:
        # Lock before reading the version, so concurrent opens cannot apply the
        # same migration twice. All statements and the version update commit together.
        conn.execute("BEGIN IMMEDIATE")
        conn.execute("CREATE TABLE IF NOT EXISTS schema_version (version INTEGER NOT NULL)")
        versions = conn.execute("SELECT version FROM schema_version").fetchall()
        if len(versions) > 1:
            raise RuntimeError("invalid schema_version: expected at most one row")
        version = versions[0][0] if versions else 0
        if not isinstance(version, int) or version < 0 or version > len(MIGRATIONS):
            raise RuntimeError(f"unsupported database schema version: {version}")
        for next_version in range(version + 1, len(MIGRATIONS) + 1):
            statement = ""
            for char in MIGRATIONS[next_version - 1]:
                statement += char
                if char == ";" and sqlite3.complete_statement(statement):
                    if not _column_exists(conn, statement):
                        conn.execute(statement)
                    statement = ""
            if statement.strip():
                raise RuntimeError(f"incomplete migration {next_version}")
            if MIGRATIONS[next_version - 1] == BINDINGS:
                from .identity import adopt
                adopt(conn)
            conn.execute("DELETE FROM schema_version")
            conn.execute("INSERT INTO schema_version(version) VALUES(?)", (next_version,))
        conn.commit()
        return conn
    except Exception:
        conn.rollback()
        conn.close()
        raise


def log(conn: sqlite3.Connection, msg: str) -> None:
    conn.execute("INSERT INTO log(ts, msg) VALUES(?, ?)", (now(), msg))
    conn.commit()


def seed_sources(conn: sqlite3.Connection, sources: list[dict[str, Any]]) -> None:
    """Insert or refresh sources from sources.yaml without clobbering runtime state."""
    for s in sources:
        extra = {k: v for k, v in s.items() if k in ("seeds", "thread_urls", "howto_hints", "skip_forums", "notes")}
        row = conn.execute("SELECT id FROM sources WHERE id=?", (s["id"],)).fetchone()
        values = (
            s.get("rank", 50), s.get("name", s["id"]), s.get("base_url", ""), s.get("type", "forum"),
            s.get("adapter", "generic"), int(s.get("trust", 3)), 1 if s.get("primary") else 0,
            1 if s.get("enabled", True) else 0, json.dumps(extra),
        )
        if row:
            conn.execute(
                "UPDATE sources SET rank=?, name=?, base_url=?, type=?, adapter=?, trust=?, is_primary=?, enabled=?, config_json=? WHERE id=?",
                (*values, s["id"]),
            )
        else:
            conn.execute(
                "INSERT INTO sources(rank, name, base_url, type, adapter, trust, is_primary, enabled, config_json, id) VALUES(?,?,?,?,?,?,?,?,?,?)",
                (*values, s["id"]),
            )
    conn.commit()


def set_source_status(conn: sqlite3.Connection, source_id: str, status: str, reason: str = "") -> None:
    conn.execute("UPDATE sources SET status=?, reason=? WHERE id=?", (status, reason, source_id))
    conn.commit()

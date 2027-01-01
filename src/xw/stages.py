"""Completion is a property of the remaining work, independent of call counts."""
import json
from dataclasses import dataclass
from enum import Enum

from .census import verification


class State(str, Enum):
    COMPLETE = "done"
    BLOCKED = "blocked"
    EMPTY = "zero-yield"
    INCOMPLETE = "incomplete"
    FAILED = "failed"
    RETRY = "retryable"


@dataclass(frozen=True)
class StageResult:
    source: str
    state: State
    reason: str = ""
    processed: int = 0
    seconds: float = 0

    @property
    def throughput(self):
        return self.processed / self.seconds if self.seconds else None


def inspect_source(cfg, conn, sid, crawl_only=False):
    threads = dict(conn.execute("SELECT status,count(*) FROM threads WHERE source_id=? GROUP BY status", (sid,)))
    chunks = dict(conn.execute("SELECT c.status,count(*) FROM chunks c JOIN threads t ON c.thread_id=t.id "
                               "WHERE t.source_id=? GROUP BY c.status", (sid,)))
    acquisitions = dict(conn.execute(
        "SELECT COALESCE(a.state, 'incomplete') AS state, count(*) FROM threads t "
        "LEFT JOIN thread_acquisitions a ON a.thread_id=t.id "
        "LEFT JOIN thread_revisions r ON r.id=t.revision_id "
        "WHERE t.source_id=? AND (a.state IN ('queued','incomplete','failed') OR "
        "(a.thread_id IS NULL AND r.origin='fetch' AND r.complete=0)) GROUP BY state", (sid,)
    ))
    if acquisitions.get("incomplete"):
        return StageResult(sid, State.INCOMPLETE, f"{acquisitions['incomplete']} incomplete thread acquisition(s)")
    if "error" in threads or "error" in chunks:
        return StageResult(sid, State.FAILED, "thread or chunk error")
    if acquisitions.get("failed") or acquisitions.get("queued"):
        return StageResult(sid, State.RETRY, "thread acquisitions await retry")
    if "revised" in threads:
        return StageResult(sid, State.INCOMPLETE, f"{threads['revised']} revised thread(s) await re-extraction")
    if "queued" in threads or "skipped" in threads:
        return StageResult(sid, State.INCOMPLETE, "unread threads")
    if not chunks:
        if not threads:
            row = conn.execute("SELECT type, config_json FROM sources WHERE id=?", (sid,)).fetchone()
            cfgj = json.loads(row["config_json"] or "{}") if row else {}
            if row and row["type"] != "manual" and not cfgj.get("seeds") and not cfgj.get("thread_urls"):
                return StageResult(sid, State.EMPTY, "no seeds or thread_urls configured")
            return StageResult(sid, State.EMPTY, "no threads discovered")
        return StageResult(sid, State.EMPTY, "no usable chunks")
    if not crawl_only:
        if "pending" in chunks:
            retry = conn.execute("SELECT 1 FROM chunks c JOIN threads t ON c.thread_id=t.id "
                                 "WHERE t.source_id=? AND c.status='pending' AND c.attempts>0", (sid,)).fetchone()
            return StageResult(sid, State.RETRY if retry else State.INCOMPLETE, "pending extraction")
        if not verification(conn, cfg.verify.consensus_runs, sid, cfg=cfg)["complete"]:
            return StageResult(sid, State.INCOMPLETE, "verification incomplete")
    return StageResult(sid, State.COMPLETE)

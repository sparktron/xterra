"""Closed job list: deterministic, generation-scoped job identity and routing (Task 08).

topics.yaml is the registry. A job's id is `<generation>/<id or slug>`; an explicit `id:` keeps the id stable when a
slug is renamed. The registry, never the model, decides a job's category, title and slug.

A v2 fact names a job by title. It is assigned only by an exact match of the normalized title among the jobs of the
fact's own generation:

- `exact`: one job matches and the model's category agrees;
- `title_recovered`: one job matches but the model put it under another category (the registry category wins and the
  model's category is kept for audit);
- `ambiguous`: two or more jobs of the generation share the normalized title;
- `cross_generation`: the title exists only in another generation's list;
- `unknown`: nothing matches (including the model's "none of these").

Only `exact` and `title_recovered` publish; the rest wait in the unrouted queue. There is no fuzzy matching for v2.
v1 facts keep the legacy fuzzy `TopicIndex.resolve` (status `legacy`) so existing output does not move.
"""
from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import unicodedata
from dataclasses import dataclass
from typing import Any, Iterable

PUBLISHABLE = ("exact", "title_recovered", "legacy")
NEGATIVE = {"human": ("reject", "needs_human"), "claude": ("reject", "needs_human"), "local": ("unsupported", "decoy_failed")}


def normalize_title(text: str) -> str:
    """Compatibility-fold Unicode, case and whitespace, and drop trailing punctuation. Words are never changed."""
    s = unicodedata.normalize("NFKC", text or "").casefold()
    return re.sub(r"\s+", " ", s).strip().rstrip(".:;!").strip()


@dataclass(frozen=True)
class Job:
    id: str
    generation: str
    category: str
    slug: str
    title: str


@dataclass(frozen=True)
class Assignment:
    status: str
    job: Job | None
    proposed_title: str
    proposed_category: str
    generation: str | None
    detail: str = ""

    @property
    def publishable(self) -> bool:
        return self.status in PUBLISHABLE

    @property
    def reason(self) -> str:
        """Why the fact publishes nowhere (shown in open_questions.md)."""
        if self.status == "ambiguous":
            return f"no matching topic in the closed job list (ambiguous title {self.proposed_title!r}: {self.detail})"
        if self.status == "cross_generation":
            return (f"no matching topic in the closed job list (cross-generation: {self.proposed_title!r} is a "
                    f"{self.detail} job, not {self.generation})")
        if self.status == "unknown":
            return f"no matching topic in the closed job list (unknown: {self.proposed_title!r})"
        return self.detail


class JobRegistry:
    def __init__(self, spec: dict[str, Any]):
        self.jobs: list[Job] = []
        self._by_id: dict[str, Job] = {}
        for gen, body in (spec or {}).items():
            for cat, cbody in ((body or {}).get("categories") or {}).items():
                for t in (cbody or {}).get("topics", []):
                    job = Job(f"{gen}/{t.get('id') or t['slug']}", gen, cat, t["slug"], t["title"])
                    if job.id in self._by_id:
                        raise ValueError(f"duplicate job id {job.id!r} in topics.yaml")
                    self._by_id[job.id] = job
                    self.jobs.append(job)
        self._titles: dict[tuple[str, str], list[Job]] = {}
        for job in self.jobs:
            self._titles.setdefault((job.generation, normalize_title(job.title)), []).append(job)
        canon = sorted((j.id, j.category, j.slug, j.title) for j in self.jobs)
        self.fingerprint = hashlib.sha256(json.dumps(canon, ensure_ascii=False).encode()).hexdigest()[:16]

    def get(self, job_id: str) -> Job | None:
        return self._by_id.get(job_id)

    def assign(self, title: str, category: str, generation: str) -> Assignment:
        norm = normalize_title(title)
        same = self._titles.get((generation, norm), []) if norm else []
        if len(same) > 1:
            return Assignment("ambiguous", None, title, category, generation, ", ".join(j.id for j in same))
        if same:
            job = same[0]
            return Assignment("exact" if job.category == category else "title_recovered", job, title, category, generation)
        others = sorted({j.generation for (g, n), js in self._titles.items() if n == norm and g != generation for j in js}) if norm else []
        if others:
            return Assignment("cross_generation", None, title, category, generation, " and ".join(others))
        return Assignment("unknown", None, title, category, generation)


def rejected(verdicts: dict[str, dict[str, str]]) -> str:
    """Who rejected the `job` claim ('' if nobody did). A human approval outranks Claude, which outranks the local
    verifier; a missing verdict rejects nothing (placement was not a claim before Task 08)."""
    v = verdicts.get("job", {})
    for by in ("human", "claude", "local"):
        if v.get(by) == "approve":
            return ""
        if v.get(by) in NEGATIVE[by]:
            return by
    return ""


def assign_row(registry: JobRegistry, row: Any, generation: str | None, why: str = "") -> Assignment:
    f = row.fact
    if generation is None:
        return Assignment("no_generation", None, f.topic, f.category, None, why)
    if f.extraction_version < 2:
        return Assignment("legacy", None, f.topic, f.category, generation)
    a = registry.assign(f.topic, f.category, generation)
    by = rejected(row.verdicts) if a.publishable else ""
    if by:
        return Assignment("rejected", a.job, f.topic, f.category, generation, f"job assignment rejected by the {by} review")
    return a


def assign_rows(cfg: Any, rows: Iterable[Any]) -> list[tuple[Any, Assignment]]:
    """[(row, assignment)] in the input order; each row's assignment depends on that row alone."""
    from . import generations
    gl = generations.load(cfg)
    registry = JobRegistry(cfg.topics)
    out = []
    for r in rows:
        gid, why = generations.route(r.fact.years, generations.source_generation(cfg, r.source_id), gl,
                                     f"{r.fact.title} {r.fact.topic}", r.fact.year_ranges)
        out.append((r, assign_row(registry, r, gid, why)))
    return out


def _fact_hash(fact_json: str) -> str:
    return hashlib.sha256(fact_json.encode()).hexdigest()


def record_assignments(cfg: Any, conn: sqlite3.Connection) -> dict[str, Any]:
    """Store each fact's current assignment in `job_assignments` beside the untouched fact. A changed assignment
    supersedes the old row (kept as history); a fact that no longer exists has its row superseded."""
    from .export import load_rows
    from .db import now
    registry = JobRegistry(cfg.topics)
    rows = load_rows(conn, int(cfg.verify.consensus_runs))
    raw = {r["id"]: r["fact_json"] for r in conn.execute("SELECT id, fact_json FROM facts")}
    current = {r["fact_id"]: r for r in conn.execute("SELECT * FROM job_assignments WHERE superseded_at IS NULL")}
    stamp = now()
    stats = {"recorded": 0, "changed": 0, "unchanged": 0, "removed": 0, "registry": registry.fingerprint}
    with conn:
        for row, a in assign_rows(cfg, rows):
            fh = _fact_hash(raw[row.id])
            new = (a.job.id if a.job else None, a.status, a.generation, a.proposed_category, a.proposed_title, fh)
            old = current.pop(row.id, None)
            if old is not None:
                if (old["job_id"], old["status"], old["generation"], old["proposed_category"], old["proposed_title"], old["fact_hash"]) == new:
                    stats["unchanged"] += 1
                    continue
                conn.execute("UPDATE job_assignments SET superseded_at=? WHERE id=?", (stamp, old["id"]))
                stats["changed"] += old["fact_hash"] == fh
            conn.execute("INSERT INTO job_assignments(fact_id, fact_hash, generation, job_id, status, proposed_category, "
                         "proposed_title, reason, registry, assigned_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
                         (row.id, fh, a.generation, new[0], a.status, a.proposed_category, a.proposed_title,
                          "" if a.publishable else a.reason, registry.fingerprint, stamp))
            stats["recorded"] += 1
        for old in current.values():
            conn.execute("UPDATE job_assignments SET superseded_at=? WHERE id=?", (stamp, old["id"]))
            stats["removed"] += 1
    return stats


def routing_report(cfg: Any, conn: sqlite3.Connection) -> dict[str, Any]:
    """Counts by status and generation, independent of extraction quality, plus every non-exact assignment."""
    from .export import load_rows
    pairs = assign_rows(cfg, load_rows(conn, int(cfg.verify.consensus_runs)))
    counts: dict[str, int] = {}
    for _, a in pairs:
        counts[a.status] = counts.get(a.status, 0) + 1
    detail = [{"fact_id": r.id, "status": a.status, "generation": a.generation, "job": a.job.id if a.job else None,
               "proposed": f"[{a.proposed_category}] {a.proposed_title}", "reason": "" if a.publishable else a.reason}
              for r, a in pairs if a.status not in ("exact", "legacy")]
    return {"registry": JobRegistry(cfg.topics).fingerprint, "facts": len(pairs),
            "publishable": sum(a.publishable for _, a in pairs), "by_status": dict(sorted(counts.items())), "detail": detail}


DEFERRED = ("ambiguous", "cross_generation", "unknown", "no_generation")


def deferred(cfg: Any, conn: sqlite3.Connection, source: str | None = None) -> dict[int, str]:
    """{fact id: reason} for v2 facts with no job in their generation (Task 15). Verifying them costs model calls for
    claims that cannot publish anywhere, so `verify` skips them and the completeness census does not expect them.
    Nothing is stored: the decision is re-derived on every call, so adding the job to topics.yaml (or a changed
    routing rule) requeues the fact for verification. Uses the same year grounding and routing as `export.load_rows`
    and `assign_rows`; `verify.defer_unmatched: false` turns it off. Legacy (v1) facts are never deferred."""
    from . import generations
    from .evidence import select
    from .grounding import sort_applicability
    from .schemas import Fact
    if not cfg.verify.get("defer_unmatched", True):
        return {}
    registry, gl = JobRegistry(cfg.topics), generations.load(cfg)
    out: dict[int, str] = {}
    for fid, raw, text, sid in conn.execute(
            "SELECT f.id, f.fact_json, c.text, t.source_id FROM facts f JOIN chunks c ON c.id=f.chunk_id "
            "JOIN threads t ON t.id=f.thread_id WHERE coalesce(json_extract(f.fact_json, '$.extraction_version'), 1) >= 2 "
            "AND (? IS NULL OR t.source_id=?) ORDER BY f.id", (source, source)):
        fact = Fact.model_validate_json(raw)
        limits = sort_applicability(fact, select(text, fact.posts).source)
        gid, why = generations.route(limits["years"], generations.source_generation(cfg, sid), gl, f"{fact.title} {fact.topic}",
                                     limits["year_ranges"])
        if gid is None:
            out[fid] = f"no_generation: {why}"
            continue
        a = registry.assign(fact.topic, fact.category, gid)
        if a.status in DEFERRED:
            out[fid] = f"{a.status}: {a.reason}"
    return out

"""Offline, read-only manifest. Never seed, migrate, contact a model or emit evidence."""
from collections import Counter
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import subprocess
import time

from .db import now
from .schemas import Fact
from .verify import claims_for_fact, decoy_stats, shown_claims, VERIFY_SCHEMA


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def tree(root, pattern="*"):
    return {str(p.relative_to(root)): sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob(pattern)) if p.is_file()}


def verification(conn, runs, source=None, cfg=None):
    """Expected local claim keys and what is missing, stale or failed. With `cfg`, v2 facts that have no job
    (`jobs.deferred`) are not expected: they publish nowhere and `verify` skips them until their job exists."""
    from .identity import invalid
    expired = invalid(conn, runs)
    skip = {}
    if cfg is not None:
        from .jobs import deferred
        skip = deferred(cfg, conn, source)
    existing = {(i, key): (n, v) for i, key, n, v in conn.execute(
        "SELECT v.fact_id,v.claim_key,coalesce(r.runs,1),v.verdict FROM verdicts v "
        "LEFT JOIN verdict_runs r USING(fact_id,claim_key) WHERE v.by='local'")}
    expected, missing, stale, failed = {}, [], [], []
    for i, raw, text in conn.execute(
            "SELECT f.id,f.fact_json,c.text FROM facts f LEFT JOIN chunks c ON c.id=f.chunk_id "
            "LEFT JOIN threads t ON t.id=f.thread_id WHERE (? IS NULL OR t.source_id=?) ORDER BY f.id",
            (source, source)):
        if i in skip:
            continue
        fact = Fact.model_validate_json(raw)
        for key, claim in claims_for_fact(fact) if text is None else shown_claims(fact, text):
            name = f"{i}:{key}"
            expected[name] = digest(claim)
            if (i, key) not in existing:
                missing.append(name)
                continue
            n, result = existing[i, key]
            if n < runs or text is None or (i, key, "local") in expired:
                stale.append(name)
            elif result not in ("supported", "partial", "unsupported"):
                failed.append(name)
    return dict(expected=len(expected), keys=expected, missing=missing, stale=stale, failed=failed,
                deferred=len(skip), complete=not (missing or stale or failed))


def census(cfg, calls=None):
    start = time.perf_counter()
    stages = {}
    def mark(name, count):
        nonlocal start
        elapsed = time.perf_counter() - start
        stages[name] = dict(seconds=elapsed, rows=count, rows_per_second=count / max(elapsed, 1e-9))
        start = time.perf_counter()

    code = Path(__file__).resolve().parents[2]
    git = subprocess.run(["git", "rev-parse", "HEAD"], cwd=code, text=True, capture_output=True)
    inputs = dict(revision=git.stdout.strip() or None, code=tree(code / "src/xw", "*.py"),
                  scripts=tree(code / "scripts", "*.py"), config=digest([cfg.raw, cfg.sources, cfg.topics]),
                  prompts=tree(cfg.root / "prompts"), manual=tree(cfg.root / "facts/manual"),
                  schemas=digest([Fact.model_json_schema(), VERIFY_SCHEMA]),
                  requested_models=[cfg.llm.model, cfg.verify.verify_model or cfg.llm.model],
                  served_models=None)
    if calls:
        records = [json.loads(line) for line in Path(calls).read_text().splitlines()]
        inputs["served_models"] = sorted({r["model"] for r in records if r.get("model")})
        inputs["call_log"] = digest(records)
        for stage in sorted({r["stage"] for r in records}):
            batch = [r for r in records if r["stage"] == stage]
            seconds = sum(r["seconds"] for r in batch)
            stages[stage] = dict(request_seconds=seconds, calls=len(batch),
                                 calls_per_request_second=len(batch)/seconds if seconds else None)
    counts = {}
    with closing(sqlite3.connect(cfg.db_path.resolve().as_uri()+"?mode=ro", uri=True)) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute("BEGIN")
        inputs["schema"] = digest([r[0] for r in conn.execute("SELECT sql FROM sqlite_master ORDER BY name")])
        inputs["version"] = conn.execute("SELECT version FROM schema_version").fetchone()[0]
        inputs["tables"] = {}
        for (table,) in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"):
            h = sha256()
            n = 0
            for n, row in enumerate(conn.execute('SELECT * FROM "' + table.replace('"','""') + '" ORDER BY rowid'), 1):
                h.update(json.dumps(tuple(row)).encode()+b"\n")
            inputs["tables"][table] = h.hexdigest()
            counts[table] = n
            mark("scan_"+table, n)
        for table in ("sources", "threads", "chunks", "corrections", "fetches"):
            counts[table+"_status"] = dict(conn.execute(f"SELECT status,count(*) FROM {table} GROUP BY status"))
        counts["by_source"] = [dict(r) for r in conn.execute(
            "SELECT s.id,s.status,count(distinct t.id) threads,count(c.id) chunks,"
            "sum(case when c.status='pending' then 1 else 0 end) pending FROM sources s "
            "LEFT JOIN threads t ON s.id=t.source_id LEFT JOIN chunks c ON t.id=c.thread_id GROUP BY s.id")]
        counts["verdicts_by_role"] = dict(conn.execute(
            "SELECT by||':'||verdict,count(*) FROM verdicts GROUP BY by,verdict"))
        counts["decoys"] = decoy_stats(conn)
        work = verification(conn, cfg.verify.consensus_runs, cfg=cfg)
        mark("claims", work["expected"])
    models = cfg.data_dir / "model"
    published = Counter()
    for path in models.glob("*/*/*.json"):
        data = json.loads(path.read_text())
        if path.parent.name == "reports":
            if path.stem == "open_questions":
                for item in data["withheld"]:
                    published["withheld"] += 1
                    published["overlap"] += item["why"].startswith("verbatim")
            continue
        published["topics"] += 1
        for k in ("procedures","specifications","parts","field_notes","diagrams"):
            published[k] += len(data[k])
        published["with_procedure"] += bool(data["procedures"])
    outputs = dict(wiki=tree(cfg.wiki_dir), models=tree(models), saved_counts=published)
    mark("saved_artifacts", len(outputs["wiki"])+len(outputs["models"]))
    return dict(timestamp=now(), inputs=inputs, counts=counts, verification=work, outputs=outputs, timings=stages)


def command(args):
    from .config import Config
    print(json.dumps(census(Config.load(args.root), args.calls), sort_keys=True, indent=2))

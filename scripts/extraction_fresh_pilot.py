"""Step 6 fresh-thread pilot: the v2 prompt with and without the source attribution block.

Runs both arms on a frozen 30-chunk sample from threads that no earlier pilot touched, with the
same model, verifier prompt, 12,288-token cap, 600-second timeout and reasoning off. Every LLM
call is logged with its stage, wall time, token usage and finish reason, and each arm's database
is kept so verification benchmarks can re-run on the same extracted facts.

    .venv/bin/python -u scripts/extraction_fresh_pilot.py [workdir] 2>&1 | tee data/step6-fresh.log

With --guarded, only the attribution prompt runs, into guarded.sqlite, to measure the extract guard
(empty spec records and repeated records dropped) against the frozen sample.
"""

from collections import Counter
from pathlib import Path
import hashlib
import json
import sqlite3
import sys
from time import monotonic

import httpx

from xw.config import Config
from xw.db import connect
from xw.doctor import run as doctor
from xw.extract import extract_pending
from xw.llm import LLM, LLMError
from xw.topics import TopicIndex
from xw.verify import decoy_stats, verify_pending

# Frozen 2026-12-14: 15 chunks per generation, five per chunk-length tercile, one chunk per thread,
# from threads with no extracted chunk and none of the 30 threads used by earlier pilots. Within a
# tercile, chunks were chosen to cover trouble codes, numbered steps or torque, stated outcomes,
# disagreement and rust or seized hardware.
CHUNKS = (1299, 1158, 1371, 1355, 1436, 1337, 1540, 1449, 1405, 1353, 1425, 1125, 1418, 1188, 1143,
          2511, 1939, 2022, 2440, 2114, 2370, 1753, 2113, 2210, 2121, 1651, 1978, 1911, 2081, 1696)
MODEL = "huihui-qwen3.5-27b-abliterated"
ATTRIBUTION_START = "\n\nSOURCE ATTRIBUTION CHECK\n"
ATTRIBUTION_END = "\nEND SOURCE ATTRIBUTION CHECK"


class ControlExtractor(LLM):
    """The v2 prompt as it stood before the source attribution block."""

    def chat_json(self, system, user, schema=None):
        prefix, marker, tail = system.partition(ATTRIBUTION_START)
        if marker:
            _, end, suffix = tail.partition(ATTRIBUTION_END)
            if not end:
                raise LLMError("Missing source attribution end marker")
            system = prefix + suffix
        return super().chat_json(system, user, schema)


class CallLog:
    def __init__(self, path):
        self.path, self.stage = path, ""

    def client(self, timeout):
        def start(request):
            request.extensions["pilot_start"] = monotonic()

        def finish(response):
            response.read()
            record = {"stage": self.stage, "status": response.status_code,
                      "seconds": round(monotonic() - response.request.extensions["pilot_start"], 2)}
            if response.is_success and response.request.url.path.endswith("/chat/completions"):
                body = response.json()
                record.update(model=body.get("model"), usage=body.get("usage"),
                              finish_reason=(body.get("choices") or [{}])[0].get("finish_reason"))
            with self.path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(record) + "\n")

        return httpx.Client(timeout=timeout, event_hooks={"request": [start], "response": [finish]})


def sample_digest(conn):
    rows = conn.execute(f"SELECT id, thread_id, text FROM chunks WHERE id IN ({','.join('?' * len(CHUNKS))}) "
                        "ORDER BY id", CHUNKS).fetchall()
    if len(rows) != len(CHUNKS):
        raise SystemExit("Local database is missing sample chunks")
    h = hashlib.sha256()
    for r in rows:
        h.update(f"{r['id']}|{r['thread_id']}|{r['text']}\n".encode())
    return h.hexdigest()


def seed(source_path, destination):
    with sqlite3.connect(f"{source_path.as_uri()}?mode=ro", uri=True) as source, connect(destination) as target:
        source.backup(target)
        target.execute("DELETE FROM facts")
        for table in ("verdicts", "verdict_runs", "decoy_checks"):   # old rows would count in the arm's report
            target.execute(f"DELETE FROM {table}")
        target.execute(f"DELETE FROM chunks WHERE id NOT IN ({','.join('?' * len(CHUNKS))})", CHUNKS)
        target.execute("UPDATE chunks SET status='pending', attempts=0, error=''")
        target.commit()
        return sample_digest(target)


def summarize(calls_path, stage):
    calls = [json.loads(line) for line in calls_path.read_text().splitlines()]
    calls = [c for c in calls if c["stage"] == stage and "usage" in c]
    usage = Counter()
    for c in calls:
        for k, v in (c.get("usage") or {}).items():
            if isinstance(v, int):
                usage[k] += v
    return {"calls": len(calls), "request_seconds": round(sum(c["seconds"] for c in calls), 1),
            "finish": dict(Counter(c.get("finish_reason") for c in calls)), "usage": dict(usage)}


def fill_rates(conn):
    facts = [json.loads(r[0]) for r in conn.execute("SELECT fact_json FROM facts")]
    rates = {"records": len(facts)}
    for field in ("kind", "conditions", "posts", "engines", "dtcs", "steps", "specs"):
        rates[field] = sum(bool(f.get(field)) for f in facts)
    rates["outcome_known"] = sum((f.get("outcome") or {}).get("status") in ("worked", "failed") for f in facts)
    return rates


def run_arm(cfg, path, extractor, log):
    print(f"\n== {path.stem}", flush=True)
    calls = path.with_suffix(".calls.jsonl")
    calls.unlink(missing_ok=True)
    rec = CallLog(calls)
    with connect(path) as conn:
        rec.stage = "extract"
        started = monotonic()
        extract_pending(cfg, conn, extractor(cfg, client=rec.client(cfg.llm.timeout_s)), TopicIndex(cfg.topics), log=log)
        extract_s = monotonic() - started
        statuses = dict(Counter(r[0] for r in conn.execute("SELECT status FROM chunks")))
        rec.stage = "verify"
        started = monotonic()
        verify_pending(cfg, conn, LLM(cfg, client=rec.client(cfg.llm.timeout_s)), log=log)
        verify_s = monotonic() - started
        report = {"arm": path.stem, "extract_seconds": round(extract_s, 1), "verify_seconds": round(verify_s, 1),
                  "chunk_status": statuses, "fill": fill_rates(conn), "decoys": decoy_stats(conn),
                  "verdicts": dict(conn.execute("SELECT verdict, count(*) FROM verdicts WHERE by='local' GROUP BY 1")),
                  "extract_calls": summarize(calls, "extract"), "verify_calls": summarize(calls, "verify")}
    print("REPORT " + json.dumps(report), flush=True)
    return statuses.get("done", 0) + statuses.get("irrelevant", 0) == len(CHUNKS)


def main():
    cfg = Config.load()
    cfg.raw["extract"]["version"] = 2
    cfg.raw["llm"].update(model=MODEL, reasoning_effort="none", max_output_tokens=12288, timeout_s=600, max_retries=0)
    cfg.raw["verify"]["verify_model"] = MODEL
    prompt = (cfg.root / "prompts" / "extract_v2.md").read_text(encoding="utf-8")
    if prompt.count(ATTRIBUTION_START) != 1 or prompt.count(ATTRIBUTION_END) != 1:
        raise SystemExit("Expected one source attribution block in the extraction prompt")
    args = [a for a in sys.argv[1:] if a != "--guarded"]
    guarded = "--guarded" in sys.argv[1:]
    work = Path(args[0]) if args else cfg.data_dir / "step6-fresh"
    work.mkdir(parents=True, exist_ok=True)
    if doctor(cfg, smoke=True, out=lambda m: print(m, flush=True)):
        raise SystemExit("Pilot stopped at smoke check")
    control, candidate = work / "control.sqlite", work / "candidate.sqlite"
    if guarded:
        control, candidate = None, work / "guarded.sqlite"
    for p in filter(None, (control, candidate)):
        p.unlink(missing_ok=True)
    digest = seed(cfg.db_path, control or candidate)
    frozen = work / "sample.json"
    if frozen.exists() and json.loads(frozen.read_text())["sha256"] != digest:
        raise SystemExit("Sample text differs from the frozen sample")
    frozen.write_text(json.dumps({"chunks": CHUNKS, "sha256": digest, "model": MODEL}, indent=1) + "\n")
    if control:
        with connect(control) as src, connect(candidate) as dst:
            src.backup(dst)
    print(f"Pilot databases: {work} sample sha256 {digest}", flush=True)
    log = lambda m: print(m, flush=True)
    arms = ((control, ControlExtractor), (candidate, LLM)) if control else ((candidate, LLM),)
    passed = [run_arm(cfg, path, extractor, log) for path, extractor in arms]
    return 0 if all(passed) else 1


if __name__ == "__main__":
    raise SystemExit(main())

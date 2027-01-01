"""Step 6 fresh-thread pilot: the v2 prompt with and without the source attribution block.

Runs both arms on a frozen 30-chunk sample from threads that no earlier pilot touched, with the
same model, verifier prompt, 12,288-token cap, 600-second timeout and reasoning off. Every LLM
call is logged with its stage, wall time, token usage and finish reason, and each arm's database
is kept so verification benchmarks can re-run on the same extracted facts.

    .venv/bin/python -u scripts/extraction_fresh_pilot.py [workdir] 2>&1 | tee data/step6-fresh.log

With --guarded, only the attribution prompt runs, into guarded.sqlite, to measure the extract guard
(empty spec records and repeated records dropped) against the frozen sample.

With --holdout, the guarded arm runs once on the Task 18 holdout (scripts/holdout.py) instead of the development sample,
into data/task18-holdout/run. It refuses to start before reference.json answers every chunk.
"""

import argparse
from contextlib import closing
from uuid import uuid4
from xw.census import digest, tree, verification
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
HOLDOUT = Path(__file__).with_name("holdout_sample.json")
HOLDOUT_DIR = "task18-holdout"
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
        # old rows would count in the arm's report, and old review work would change what it exports
        for table in ("verdicts", "verdict_runs", "decoy_checks", "corrections", "complete_lists", "human_decisions"):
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
    if extractor:
        calls.touch(exist_ok=False)
    rec = CallLog(calls)
    with connect(path) as conn:
        extract_s = 0
        if extractor:
            rec.stage = "extract"
            started = monotonic()
            with rec.client(cfg.llm.timeout_s) as client:
                extract_pending(cfg, conn, extractor(cfg, client=client), TopicIndex(cfg.topics), log=log)
            extract_s = monotonic() - started
            manifest = json.loads((path.parent / "sample.json").read_text())
            with path.with_suffix(".extracted.json").open("x") as marker:
                json.dump([manifest["run_id"], fact_hash(conn)], marker)
        statuses = dict(Counter(r[0] for r in conn.execute("SELECT status FROM chunks")))
        rec.stage = "verify"
        started = monotonic()
        with rec.client(cfg.llm.timeout_s) as client:
            verify_pending(cfg, conn, LLM(cfg, client=client), log=log)
        progress = verification(conn, cfg.verify.consensus_runs, cfg=cfg)
        verify_s = monotonic() - started
        report = {"expected": progress["expected"], "missing": len(progress["missing"]), "arm": path.stem, "extract_seconds": round(extract_s, 1), "verify_seconds": round(verify_s, 1),
                  "chunk_status": statuses, "fill": fill_rates(conn), "decoys": decoy_stats(conn),
                  "verdicts": dict(conn.execute("SELECT verdict, count(*) FROM verdicts WHERE by='local' GROUP BY 1")),
                  "extract_calls": summarize(calls, "extract"), "verify_calls": summarize(calls, "verify")}
    print("REPORT " + json.dumps(report), flush=True)
    return progress["complete"] and statuses.get("done", 0) + statuses.get("irrelevant", 0) == len(CHUNKS)


def settings(cfg):
    cfg.raw["extract"]["version"] = 2
    cfg.raw["llm"].update(model=MODEL, reasoning_effort="none", max_output_tokens=12288, timeout_s=600, max_retries=0)
    cfg.raw["verify"]["verify_model"] = MODEL
    return cfg


def fingerprint(cfg):
    return digest([cfg.verify.as_dict(), cfg.llm.as_dict(), cfg.extract.as_dict(), cfg.topics,
                   tree(cfg.root / "prompts"), tree(Path(__file__).resolve().parents[1] / "src/xw", "*.py")])


def freeze(cfg, work, signature, arms, reference=None):
    with (work / "sample.json").open("x") as f:
        json.dump(dict(chunks=CHUNKS, sha256=signature, model=MODEL, run_id=uuid4().hex,
                       config=fingerprint(cfg), arms=arms, reference=reference), f)


def fact_hash(c):
    return digest([tuple(r) for r in c.execute("SELECT id,thread_id,chunk_id,fact_json FROM facts ORDER BY id")])


def validate(cfg, work, path, conn):
    frozen = json.loads((work / "sample.json").read_text())
    signature = sample_digest(conn)
    if (frozen.get("chunks") != list(CHUNKS) or frozen.get("sha256") != signature
            or frozen.get("model") != MODEL or conn.execute("SELECT count(*) FROM chunks").fetchone()[0] != len(CHUNKS)
            or conn.execute("SELECT 1 FROM chunks WHERE status NOT IN ('done','irrelevant')").fetchone()
            or conn.execute("SELECT 1 FROM facts f LEFT JOIN chunks c ON c.id=f.chunk_id "
                            "WHERE c.id IS NULL OR f.thread_id!=c.thread_id").fetchone()):
        raise SystemExit("Incompatible or incomplete sample")
    calls = path.with_suffix(".calls.jsonl")
    if not calls.is_file():
        raise SystemExit("Missing call history")
    if any(json.loads(line).get("model", MODEL) != MODEL for line in calls.read_text().splitlines()):
        raise SystemExit("Served model changed")
    if "run_id" in frozen:
        marker = path.with_suffix(".extracted.json")
        if (frozen.get("config") != fingerprint(cfg) or path.stem not in frozen["arms"]
                or json.loads(marker.read_text()) != [frozen["run_id"], fact_hash(conn)]):
            raise SystemExit("Run, configuration or extraction mismatch")
        return
    # Only the recorded December 15 arm predates per-run manifests. No general
    # adoption of legacy databases. Pin the input and historical log prefix.
    if (path.stem != "guarded" or signature != "df34342d91ea58559a0d712176b5fa1f0167d64b47652fecd8f742661030808d"
            or fact_hash(conn) != "75a33b31428451f287ed1839cb2e71d3d4093194106cda62c1fb5e5843930f02"
            or hashlib.sha256(b"".join(calls.read_bytes().splitlines(True)[:70])).hexdigest()
            != "d3ab36be787807acf2e903ce007d9547cfc9cee926f694b3b59ed41342825a35"
            or digest([tuple(r) for r in conn.execute("SELECT * FROM verdicts ORDER BY fact_id,claim_key,by LIMIT 118")])
            != "0f94f79c4fd8e84b6abb5ef078a911ebffbfb8101de33946415b16333494233f"
            or legacy_settings(cfg) != LEGACY):
        raise SystemExit("Unknown historical arm or incompatible settings")


def legacy_settings(cfg):
    return digest([cfg.llm.as_dict(), cfg.verify.as_dict(), cfg.extract.as_dict(), cfg.topics,
                   tree(cfg.root / "prompts")])


LEGACY = "706837423d381c59b9c81702ee377c3d74a62e945d94b1cfa092ce291129f1c8"


def resume(cfg, work, log, check_only=False, arm="guarded"):
    path = work / (arm + ".sqlite")
    with closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro", uri=True)) as src:
        src.row_factory = sqlite3.Row
        src.execute("BEGIN")
        validate(cfg, work, path, src)
        progress = verification(src, cfg.verify.consensus_runs, cfg=cfg)
        log(f"{progress['expected']} expected, {len(progress['missing'])} missing")
        if check_only or progress["complete"]:
            return True
        if doctor(cfg, smoke=True, out=log):
            return False
        with closing(sqlite3.connect(work / f"{arm}-{uuid4().hex}.bak")) as dst:
            src.backup(dst)
    return run_arm(cfg, path, None, log)


def require_reference(work: Path, sample: list[dict]) -> str:
    """SHA-256 of the reference answers, which must exist for every chunk before the model sees the holdout."""
    path = work / "reference.json"
    if not path.is_file():
        raise SystemExit(f"Write the reference answers first: {path}")
    missing = {s["chunk"] for s in sample} - {r["chunk"] for r in json.loads(path.read_text())}
    if missing:
        raise SystemExit(f"No reference answer for chunk(s) {sorted(missing)}")
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    global CHUNKS
    parser = argparse.ArgumentParser()
    parser.add_argument("work", nargs="?", type=Path)
    parser.add_argument("--guarded", action="store_true")
    parser.add_argument("--holdout", action="store_true", help="run the guarded arm on the Task 18 holdout, once")
    parser.add_argument("--resume-verify", action="store_true")
    parser.add_argument("--arm", choices=("guarded", "control", "candidate"), default="guarded")
    parser.add_argument("--check-only", action="store_true")
    args = parser.parse_args()
    cfg = settings(Config.load())
    log = lambda m: print(m, flush=True)
    source, expected, reference = cfg.db_path, "df34342d91ea58559a0d712176b5fa1f0167d64b47652fecd8f742661030808d", None
    if args.holdout:
        if args.work:
            parser.error("--holdout has one fixed directory, so it cannot be run twice by accident")
        frozen, home = json.loads(HOLDOUT.read_text()), cfg.data_dir / HOLDOUT_DIR
        CHUNKS = tuple(s["chunk"] for s in frozen["chunks"])
        source, expected, reference = home / "seed.sqlite", frozen["sha256"], require_reference(home, frozen["chunks"])
        args.work, args.guarded = home / "run", True
    if args.resume_verify:
        return int(not resume(cfg, args.work or cfg.data_dir / "step6-fresh", log, args.check_only, args.arm))
    if args.check_only:
        parser.error("--check-only requires --resume-verify")
    work = args.work or cfg.data_dir / ("pilot-" + uuid4().hex)
    if work.exists():
        raise SystemExit("Choose a new directory or use --resume-verify")
    prompt = (cfg.root / "prompts/extract_v2.md").read_text()
    if prompt.count(ATTRIBUTION_START) != 1 or prompt.count(ATTRIBUTION_END) != 1:
        raise SystemExit("Invalid attribution prompt")
    if doctor(cfg, smoke=True, out=log):
        return 1
    work.mkdir(parents=True)
    arms = {"guarded": LLM} if args.guarded else {"control": ControlExtractor, "candidate": LLM}
    first = work / (next(iter(arms)) + ".sqlite")
    signature = seed(source.resolve(), first)
    if signature != expected:
        raise SystemExit("Sample changed")
    freeze(cfg, work, signature, list(arms), reference)
    if not args.guarded:
        with connect(first) as src, connect(work / "candidate.sqlite") as dst:
            src.backup(dst)
    log(f"Pilot databases: {work}")
    return int(not all(run_arm(cfg, work / (name + ".sqlite"), model, log) for name, model in arms.items()))


if __name__ == "__main__":
    raise SystemExit(main())

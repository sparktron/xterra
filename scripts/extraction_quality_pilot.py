"""Compare the source-attribution instructions against the preceding v2 prompt."""

from collections import Counter
from pathlib import Path
import json
import sqlite3
import tempfile
from time import monotonic

from xw.config import Config
from xw.db import connect
from xw.doctor import run as doctor
from xw.extract import extract_pending
from xw.llm import LLM, LLMError
from xw.topics import TopicIndex
from xw.verify import decoy_stats, verify_pending


CHUNKS = (775, 974, 1538, 1878)
MODEL = "huihui-qwen3.5-27b-abliterated"
ATTRIBUTION_START = "\n\nSOURCE ATTRIBUTION CHECK\n"
ATTRIBUTION_END = "\nEND SOURCE ATTRIBUTION CHECK"


class ControlExtractor(LLM):
    def chat_json(self, system, user, schema=None):
        prefix, marker, tail = system.partition(ATTRIBUTION_START)
        if marker:
            _, end, suffix = tail.partition(ATTRIBUTION_END)
            if not end:
                raise LLMError("Missing source attribution end marker")
            system = prefix + suffix
        return super().chat_json(system, user, schema)


def seed_sample(source_path, destination):
    with sqlite3.connect(f"{source_path.as_uri()}?mode=ro", uri=True) as source, \
            connect(destination) as target:
        source.backup(target)
        placeholders = ", ".join("?" for _ in CHUNKS)
        target.execute("DELETE FROM facts")
        target.execute(f"DELETE FROM chunks WHERE id NOT IN ({placeholders})", CHUNKS)
        ids = {row["id"] for row in target.execute("SELECT id FROM chunks")}
        if ids != set(CHUNKS):
            raise SystemExit(f"Local database is missing sample chunks: {sorted(set(CHUNKS) - ids)}")
        target.execute("UPDATE chunks SET status='pending', attempts=0, error=''")
        target.commit()


def run_arm(cfg, path, extractor):
    print(f"\nRunning {path.stem}", flush=True)
    started = monotonic()
    with connect(path) as conn:
        extract_pending(cfg, conn, extractor(cfg), TopicIndex(cfg.topics))
        print(f"Extraction seconds: {monotonic() - started:.1f}", flush=True)
        statuses = Counter(row["status"] for row in conn.execute("SELECT status FROM chunks"))
        verify_pending(cfg, conn, LLM(cfg))
        print(f"Total seconds: {monotonic() - started:.1f}")
        print(f"Chunk status: {dict(statuses)}")
        print(f"Decoys: {decoy_stats(conn)} (cumulative from snapshot)")
        facts = conn.execute("SELECT id, chunk_id, fact_json FROM facts ORDER BY chunk_id, id").fetchall()
        print(f"Records: {len(facts)}")
        print(f"Blank summaries: {sum(not json.loads(row['fact_json'])['summary'].strip() for row in facts)}")
        for row in facts:
            verdicts = dict(conn.execute(
                "SELECT claim_key, verdict FROM verdicts WHERE fact_id=? AND by='local'",
                (row["id"],),
            ))
            print(json.dumps({"chunk": row["chunk_id"], "fact": json.loads(row["fact_json"]),
                              "verdicts": verdicts}, ensure_ascii=False))
        return statuses["done"] + statuses["irrelevant"] == len(CHUNKS)


def main():
    cfg = Config.load()
    cfg.raw["extract"]["version"] = 2
    cfg.raw["llm"].update(model=MODEL, reasoning_effort="none", max_output_tokens=12288,
                          timeout_s=600, max_retries=0)
    cfg.raw["verify"]["verify_model"] = MODEL
    prompt = (cfg.root / "prompts" / "extract_v2.md").read_text(encoding="utf-8")
    if prompt.count(ATTRIBUTION_START) != 1 or prompt.count(ATTRIBUTION_END) != 1:
        raise SystemExit("Expected one source attribution block in the extraction prompt")
    if doctor(cfg, smoke=True):
        raise SystemExit("Pilot stopped at smoke check")
    work = Path(tempfile.mkdtemp(prefix="extraction-quality-", dir=cfg.data_dir))
    control, candidate = work / "control.sqlite", work / "candidate.sqlite"
    seed_sample(cfg.db_path, control)
    with connect(control) as src, connect(candidate) as dst:
        src.backup(dst)
    print(f"Pilot databases: {work}", flush=True)
    passed = [run_arm(cfg, path, extractor)
              for path, extractor in ((control, ControlExtractor), (candidate, LLM))]
    return 0 if all(passed) else 1


if __name__ == "__main__":
    raise SystemExit(main())

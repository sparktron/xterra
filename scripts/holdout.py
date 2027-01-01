"""Task 18 holdout: 60 chunks from threads no extraction pilot has used, chosen by rule and never read while choosing.

    .venv/bin/python -m scripts.holdout --used PILOT.sqlite [...] [--used-threads 12,34]

It writes the frozen input to data/task18-holdout/seed.sqlite (gitignored: other people's posts) and the chunk ids,
strata and digest to scripts/holdout_sample.json. `extraction_fresh_pilot.py --holdout` is the only run that opens it.
"""
import argparse
from collections import Counter
from contextlib import closing
import hashlib
import json
from pathlib import Path
import re
import sqlite3

from scripts import extraction_fresh_pilot as pilot
from xw.config import Config
from xw.crawl import GUIDE_MARK, is_guide_chunk
from xw.evidence import split_posts
from xw.extract import _DTC_LITERAL
from xw.grounding import safety_values

# Scarcest first: a chunk that fits several strata goes to the first one that still needs it.
STRATA = ("conflicting replies", "values", "diagnostics", "guides", "short answers", "irrelevant controls")
_DISAGREES = re.compile(r"\b(?:disagree|(?:that|this)(?:'s| is)(?: just| simply)? (?:wrong|incorrect|not (?:true|right|correct))"
                        r"|you(?:'re| are) (?:wrong|mistaken)|not true|bad advice|contrary to)\b", re.I)
SHORT = 250   # characters in the longest reply


def strata(text: str, status: str) -> set[str]:
    """The strata a chunk fits, from signals in its post bodies. They only spread the sample: what a chunk really holds
    is decided by its reference answer."""
    posts = split_posts(text)
    body = "\n".join(p.body for p in posts)
    found = set()
    if len(posts) >= 3 and len({p.author for p in posts}) >= 2 and _DISAGREES.search(body.replace("’", "'")):
        found.add("conflicting replies")
    if safety_values(body):
        found.add("values")
    if _DTC_LITERAL.search(body):
        found.add("diagnostics")
    if is_guide_chunk(text):
        found.add("guides")
    elif len(posts) >= 2 and max(len(p.body) for p in posts[1:]) <= SHORT:
        found.add("short answers")
    if status == "irrelevant":   # the v1 extractor found nothing; the reference answer may disagree
        found.add("irrelevant controls")
    return found


def choose(conn, generations: dict[str, str], used: set[int], per_stratum: int = 5) -> list[dict]:
    """`per_stratum` chunks for each generation and stratum, one per thread, in an order fixed by a hash of the id."""
    pools: dict[tuple[str, str], list[tuple[str, int, int]]] = {}
    for cid, tid, source, text, status in conn.execute(
            "SELECT c.id, c.thread_id, t.source_id, c.text, c.status FROM chunks c JOIN threads t ON t.id=c.thread_id"):
        if source in generations and tid not in used:
            for s in strata(text, status):
                pools.setdefault((generations[source], s), []).append((hashlib.sha256(f"task18|{cid}".encode()).hexdigest(), cid, tid))
    taken: set[int] = set()
    sample = []
    for generation in sorted(set(generations.values())):
        for s in STRATA:
            picked = 0
            for _, cid, tid in sorted(pools.get((generation, s), [])):
                if picked < per_stratum and tid not in taken:
                    taken.add(tid)
                    sample.append({"chunk": cid, "generation": generation, "stratum": s})
                    picked += 1
            if picked < per_stratum:
                raise SystemExit(f"{generation}, {s}: only {picked} unused threads")
    return sample


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--used", nargs="+", type=Path, required=True, help="databases of earlier pilots")
    parser.add_argument("--used-threads", default="", help="more thread ids to leave out, comma separated")
    args = parser.parse_args()
    cfg = Config.load()
    work = cfg.data_dir / pilot.HOLDOUT_DIR
    if pilot.HOLDOUT.exists() or work.exists():
        raise SystemExit("The holdout is already frozen")
    used = {int(t) for t in args.used_threads.split(",") if t}
    for path in args.used:
        with closing(sqlite3.connect(f"{path.resolve(strict=True).as_uri()}?mode=ro", uri=True)) as conn:
            used |= {r[0] for r in conn.execute("SELECT thread_id FROM chunks")}
    generations = {s["id"]: s["generation"] for s in cfg.sources if s.get("generation") and s.get("type") != "manual"}
    with closing(sqlite3.connect(f"{cfg.db_path.resolve().as_uri()}?mode=ro", uri=True)) as conn:
        sample = choose(conn, generations, used)
    pilot.CHUNKS = tuple(s["chunk"] for s in sample)
    work.mkdir(parents=True)
    digest = pilot.seed(cfg.db_path.resolve(), work / "seed.sqlite")
    pilot.HOLDOUT.write_text(json.dumps({"sha256": digest, "excluded_threads": len(used), "chunks": sample}, indent=1) + "\n")
    print(f"{len(sample)} chunks, {len(used)} threads left out, sha256 {digest}")
    print(dict(Counter((s["generation"], s["stratum"]) for s in sample)))


if __name__ == "__main__":
    main()

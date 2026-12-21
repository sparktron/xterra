"""Step 6 verification batching benchmark: the current one-fact-per-call layout against grouped short batches.

Both layouts re-verify the same extracted facts (a copy of the fresh pilot's candidate database) with the
same model, prompt, consensus passes and decoy rules. The grouped layout packs facts from one chunk that
have fewer than SHORT claims into a single call of at most verify.MAX_CLAIMS_PER_CALL claims. Each claim
keeps its post tie: the call's source text holds the cited posts with their headers, and every claim is
labelled with the posts it may be judged against. Decoys are made from the unlabelled claim text, so a
decoy never changes a post number. Nothing under src/ changes; adopting the layout is a separate decision.

    .venv/bin/python -u scripts/verify_batching_benchmark.py [pilot_dir] 2>&1 | tee data/step6-batching.log
"""

from collections import Counter, defaultdict
from pathlib import Path
from time import monotonic
import json
import random
import sqlite3
import sys

from extraction_fresh_pilot import MODEL, CallLog, summarize
from xw.config import Config
from xw.db import connect, now
from xw.grounding import _NUMBERED_POST
from xw.llm import LLM, LLMError
from xw.schemas import Fact
from xw.verify import (DECOY_ATTEMPTS, DECOY_FAILED, MAX_CLAIMS_PER_CALL, VERDICTS, VERIFY_SCHEMA,
                       claims_for_fact, consensus, make_decoy, verify_pending)

SHORT = 10
GROUPED_NOTE = (
    "\n\nThe claims come from several reports. Each claim begins with the posts it was taken from, in square "
    "brackets, or [whole source]. Judge each claim only against the posts it names; another post that "
    "states the claim does not make it supported. A claim about the supplied post bodies refers to the "
    "posts it names.")


def cited_posts(text, posts):
    """The cited posts with their headers, or None when a cited post is missing (as grounding.post_bodies)."""
    headers = list(_NUMBERED_POST.finditer(text))
    keep, found = [], set()
    for i, h in enumerate(headers):
        end = headers[i + 1].start() if i + 1 < len(headers) else len(text)
        if int(h[1]) in posts and text[h.end():end].strip():
            keep.append(text[h.start():end].strip())
            found.add(int(h[1]))
    return "\n\n".join(keep) if found == set(posts) else None


def judge(llm, system, source, batch, attempt, stats):
    """batch: [(key, label, claim)]. Same decoy rule as verify._judge, decoys labelled like their model claim."""
    rng = random.Random("\x1f".join([source, *(c for _, _, c in batch), str(attempt)]))
    decoys = []
    for _ in range(1 if len(batch) < 10 else 2):
        _, label, claim = rng.choice(batch)
        decoys.append((None, label, make_decoy(claim, source, rng)))
    items = list(batch) + decoys
    rng.shuffle(items)
    listing = "\n".join(f"{n}. {label} {claim}" for n, (_, label, claim) in enumerate(items, 1))
    raw = llm.chat_json(system, f"SOURCE TEXT:\n{source}\n\nCLAIMS:\n{listing}", VERIFY_SCHEMA)
    got = {}
    for item in raw.get("verdicts", []):
        try:
            idx, verdict = int(item["id"]) - 1, str(item["verdict"]).lower()
        except (KeyError, TypeError, ValueError):
            continue
        if 0 <= idx < len(items) and verdict in VERDICTS:
            got[idx] = verdict
    accepted = sum(1 for i, (k, _, _) in enumerate(items) if k is None and got.get(i) == "supported")
    stats["calls"] += 1
    stats["decoys"] += len(decoys)
    stats["accepted"] += accepted
    return {items[i][0]: v for i, v in got.items() if items[i][0] is not None}, accepted == 0


def verify_group(llm, system, source, claims, stats, runs):
    passes = []
    for salt in range(runs):
        verdicts = {k: "unsupported" for k, _, _ in claims}
        for start in range(0, len(claims), MAX_CLAIMS_PER_CALL):
            batch = claims[start:start + MAX_CLAIMS_PER_CALL]
            for attempt in range(DECOY_ATTEMPTS):
                result, clean = judge(llm, system, source, batch, attempt + DECOY_ATTEMPTS * salt, stats)
                if clean:
                    verdicts.update(result)
                    break
                stats["discarded"] += 1
            else:
                verdicts.update({k: DECOY_FAILED for k, _, _ in batch})
        passes.append(verdicts)
    return passes[0] if runs == 1 else consensus(passes)


def plan_units(conn):
    """Per chunk: long facts alone, short facts packed (first fit, in fact order) up to MAX_CLAIMS_PER_CALL."""
    by_chunk = defaultdict(list)
    for r in conn.execute("SELECT f.id, f.chunk_id, f.fact_json, c.text FROM facts f JOIN chunks c ON c.id=f.chunk_id "
                          "ORDER BY f.id"):
        fact = Fact.model_validate_json(r["fact_json"])
        claims = claims_for_fact(fact)
        forced = {}
        if fact.posts:
            source = cited_posts(r["text"], fact.posts)
            if source is None:   # as verify_pending: the posts claim fails, the rest is judged on the whole chunk
                claims = [(k, c) for k, c in claims if k != "posts"]
                forced["posts"] = "unsupported"
            label = f"[posts {', '.join(map(str, sorted(fact.posts)))}]" if source else "[whole source]"
        else:
            source, label = None, "[whole source]"
        by_chunk[r["chunk_id"]].append({"id": r["id"], "text": r["text"], "claims": claims, "label": label,
                                        "posts": set(fact.posts) if source else None, "forced": forced})
    units = []
    for facts in by_chunk.values():
        bins = []
        for f in facts:
            if len(f["claims"]) >= SHORT:
                units.append([f])
                continue
            for b in bins:
                if sum(len(x["claims"]) for x in b) + len(f["claims"]) <= MAX_CLAIMS_PER_CALL:
                    b.append(f)
                    break
            else:
                bins.append([f])
        units += bins
    return units


def unit_source(unit):
    if len(unit) == 1:   # identical to the current layout's evidence for a lone fact
        f = unit[0]
        if f["posts"] is None:
            return f["text"]
        return cited_posts(f["text"], sorted(f["posts"]))
    if any(f["posts"] is None for f in unit):
        return unit[0]["text"]
    return cited_posts(unit[0]["text"], sorted(set().union(*(f["posts"] for f in unit))))


def run_grouped(cfg, conn, llm, log):
    system = (cfg.root / "prompts" / "verify.md").read_text(encoding="utf-8")
    runs = int(cfg.verify.get("consensus_runs") or 1)
    units = plan_units(conn)
    for unit in units:
        stats = {"calls": 0, "decoys": 0, "accepted": 0, "discarded": 0}
        alone = len(unit) == 1
        claims = [(f"{f['id']}\x1f{k}", "" if alone else f["label"], c) for f in unit for k, c in f["claims"]]
        verdicts = {}
        if claims:
            try:
                verdicts = verify_group(llm, system if alone else system + GROUPED_NOTE, unit_source(unit), claims,
                                        stats, runs)
            except LLMError as exc:
                log(f"  unit {[f['id'] for f in unit]}: {exc}")
                continue
        for f in unit:
            for k, v in f["forced"].items():
                verdicts[f"{f['id']}\x1f{k}"] = v
            if not f["claims"] and not f["forced"]:
                verdicts[f"{f['id']}\x1f_none"] = "supported"
        rows = [(int(k.split("\x1f")[0]), k.split("\x1f")[1], v) for k, v in verdicts.items()]
        conn.executemany("INSERT OR REPLACE INTO verdicts(fact_id, claim_key, by, verdict, created_at) "
                         "VALUES(?,?,'local',?,?)", [(i, k, v, now()) for i, k, v in rows])
        conn.executemany("INSERT OR REPLACE INTO verdict_runs(fact_id, claim_key, runs) VALUES(?,?,?)",
                         [(i, k, runs) for i, k, _ in rows])
        conn.execute("INSERT INTO decoy_checks(fact_id, calls, decoys, accepted, discarded, created_at) "
                     "VALUES(?,?,?,?,?,?)", (unit[0]["id"], stats["calls"], stats["decoys"], stats["accepted"],
                                             stats["discarded"], now()))
        conn.commit()
        log(f"  unit {[f['id'] for f in unit]}: {len(claims)} claims, {stats['calls']} calls, "
            f"{dict(Counter(verdicts.values()))}")
    return units


def clear_verdicts(path):
    with sqlite3.connect(path) as c:
        for table in ("verdicts", "verdict_runs", "decoy_checks"):
            c.execute(f"DELETE FROM {table}")


def main():
    cfg = Config.load()
    cfg.raw["llm"].update(model=MODEL, reasoning_effort="none", max_output_tokens=12288, timeout_s=600, max_retries=0)
    cfg.raw["verify"]["verify_model"] = MODEL
    pilot = Path(sys.argv[1]) if len(sys.argv) > 1 else cfg.data_dir / "step6-fresh"
    source = pilot / "candidate.sqlite"
    log = lambda m: print(m, flush=True)
    results = {}
    for layout in ("current", "grouped"):
        path = pilot / f"batching-{layout}.sqlite"
        path.unlink(missing_ok=True)
        with sqlite3.connect(f"{source.as_uri()}?mode=ro", uri=True) as s, sqlite3.connect(path) as d:
            s.backup(d)
        clear_verdicts(path)
        calls = path.with_suffix(".calls.jsonl")
        calls.unlink(missing_ok=True)
        rec = CallLog(calls)
        rec.stage = "verify"
        print(f"\n== {layout}", flush=True)
        with connect(path) as conn:
            llm = LLM(cfg, client=rec.client(cfg.llm.timeout_s))
            started = monotonic()
            if layout == "current":
                verify_pending(cfg, conn, llm, log=log)
                units = None
            else:
                units = run_grouped(cfg, conn, llm, log)
            seconds = monotonic() - started
            verdicts = {(r[0], r[1]): r[2] for r in conn.execute("SELECT fact_id, claim_key, verdict FROM verdicts "
                                                                 "WHERE by='local'")}
            d = conn.execute("SELECT SUM(calls), SUM(decoys), SUM(accepted), SUM(discarded) FROM decoy_checks").fetchone()
        results[layout] = verdicts
        report = {"layout": layout, "verify_seconds": round(seconds, 1), "claims": len(verdicts),
                  "verdicts": dict(Counter(verdicts.values())),
                  "decoys": {"calls": d[0], "decoys": d[1], "accepted": d[2], "discarded_calls": d[3]},
                  "calls": summarize(calls, "verify")}
        if units is not None:
            report["units"] = {"total": len(units), "grouped": sum(len(u) > 1 for u in units),
                               "facts_in_groups": sum(len(u) for u in units if len(u) > 1)}
        print("REPORT " + json.dumps(report), flush=True)
    keys = sorted(set(results["current"]) | set(results["grouped"]))
    diff = [{"fact": k[0], "claim": k[1], "current": results["current"].get(k), "grouped": results["grouped"].get(k)}
            for k in keys if results["current"].get(k) != results["grouped"].get(k)]
    (pilot / "batching-diff.json").write_text(json.dumps(diff, indent=1) + "\n")
    print("AGREEMENT " + json.dumps({"claims": len(keys), "differ": len(diff),
                                     "transitions": dict(Counter(f"{d['current']}->{d['grouped']}" for d in diff))}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

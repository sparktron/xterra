"""Score one pilot arm through the real export and name the stage where each expected record was lost (Task 18).

    .venv/bin/python -m scripts.score_stages ARM.sqlite REFERENCE.json NEW_OUTPUT_DIRECTORY [--layout legacy]

The arm is copied, so scoring changes nothing. Keep the reference and the output under data/: both hold other people's
posts. docs/HOLDOUT-SCORING.md defines every count and what must still be read by hand. REFERENCE.json is a list of
    {"chunk": 1, "relevant": true, "codes": ["P0420"], "traps": "what a reader must check",
     "items": [{"id": "a", "posts": [3], "jobs": ["second-gen/evap-system"], "terms": ["regex", "regex"],
                "outcome": "worked"}],
     "jobs": []}
The outer "jobs" are further right answers for a record that holds none of the items. An item with no jobs must publish
nowhere. Terms are case-insensitive regexes; a record holds the item when it has all of them.
"""
import argparse
from collections import Counter
from contextlib import closing
import json
from pathlib import Path
import re
import sqlite3

from xw.config import Config
from xw.db import connect
from xw.export import Policy, export_all, gate, is_safety, load_rows, route_rows
from xw.extract import _DTC_LITERAL
from xw.jobs import JobRegistry
from xw.qa import check_wiki
from xw.topics import TopicIndex
from xw.verify import claims_for_fact

STAGES = ("extracted", "routed", "verified", "published")
SHOWN = ("lists", "parts", "specifications", "procedures", "diagrams", "field_notes", "provenance")


def holds(text: str, terms: list[str]) -> bool:
    return all(re.search(t, text, re.I) for t in terms)


def _strings(node) -> list[str]:
    if isinstance(node, (dict, list)):
        return [s for v in (node.values() if isinstance(node, dict) else node) for s in _strings(v)]
    return [node] if isinstance(node, str) else []


def said(model: dict, sid: str) -> str:
    """Everything a page model publishes under one source."""
    out = []

    def walk(node):
        if isinstance(node, dict):
            owners = node.get("sids") or [node.get("sid") or node.get("source_id")]
            if owners != [None]:
                if sid in owners:
                    out.extend(_strings({k: v for k, v in node.items() if k not in ("manual", "canonical", "url")}))
                return
            node = list(node.values())
        if isinstance(node, list):
            if len(node) == 3 and isinstance(node[0], str) and isinstance(node[2], bool):   # [text, source(s), partial]
                if sid in node[1]:
                    out.append(node[0])
                return
            for v in node:
                walk(v)
    for key in SHOWN:
        walk(model.get(key) or [])
    return "\n".join(out)


def score(cfg, conn, reference: list[dict]) -> dict:
    """Call after `export_all`. Counts are per generation; `lost`, `wrong` and `inspect` hold source-derived text."""
    policy = Policy.from_cfg(cfg)
    rows = load_rows(conn, cfg.verify.consensus_runs)
    route_rows(cfg, rows)
    registry = JobRegistry(cfg.topics)
    chunk_of = dict(conn.execute("SELECT id, chunk_id FROM facts"))
    home = {c: (f"t{t}", next(s["generation"] for s in cfg.sources if s["id"] == src)) for c, t, src in conn.execute(
        "SELECT c.id, c.thread_id, t.source_id FROM chunks c JOIN threads t ON t.id=c.thread_id")}
    if len({home[r["chunk"]][0] for r in reference}) != len(reference):
        raise SystemExit("Two reference chunks share a thread, so a published line cannot be traced to one of them")
    base = cfg.data_dir / "model"
    pages = {f"{j.generation}/{j.category}/{j.slug}": j.id for j in registry.jobs}
    models = {}
    for path in sorted(base.glob("*/*/*.json")):
        name = path.relative_to(base).with_suffix("").as_posix()
        if path.parent.name != "reports" or path.stem == "dtc_table":
            models[name] = json.loads(path.read_text())
    out = {"counts": {}, "lost": [], "wrong": [], "inspect": []}

    for ref in reference:
        sid, gen = home[ref["chunk"]]
        n = out["counts"].setdefault(gen, Counter())
        mine = [r for r in rows if chunk_of[r.id] == ref["chunk"]]
        # the job claim names the job's title, which would match an item's terms whatever the record says
        claims = {r.id: {k: t for k, t in claims_for_fact(r.fact) if k not in ("job", "kind", "posts")} for r in mine}
        text = {r.id: "\n".join(claims[r.id].values()) for r in mine}
        shown = {name: s for name, m in models.items() if (s := said(m, sid))}
        where = {"chunk": ref["chunk"]}

        for item in ref["items"]:
            have = [r for r in mine if holds(text[r.id], item["terms"])]
            facts = [r for r in have if set(r.fact.posts) & set(item["posts"])]
            filed = [r for r in facts if r.job.publishable and (not item["jobs"] or r.job.job and r.job.job.id in item["jobs"])]
            if not item["jobs"]:
                n["abstain items"] += 1
                n["abstain items kept off every page"] += not filed
                continue
            passed = [r for r in filed if holds("\n".join(t for k, t in claims[r.id].items() if gate(r, k, policy)[0]), item["terms"])]
            live = [p for p, s in shown.items() if pages.get(p) in item["jobs"] and holds(s, item["terms"])]
            n["items"] += 1
            reached = 0
            for stage, kept in zip(STAGES, (facts, filed, passed, live)):
                if not kept:
                    break
                n[stage] += 1
                reached += 1
            if reached == len(STAGES):
                continue
            if reached == 0:
                why = {f"stated only under posts {r.fact.posts}" for r in have} or {"no record holds it"}
            elif reached == 1:
                why = {r.job.reason or f"filed under {r.job.job.id}" if r.job.job else r.job.reason for r in facts}
            elif reached == 2:
                why = {f"{k}: {gate(r, k, policy)[2]}" for r in filed for k, t in claims[r.id].items()
                       if not gate(r, k, policy)[0] and any(re.search(x, t, re.I) for x in item["terms"])}
            else:
                why = {f"{w['kind']}: {w['why']}" for m in models.values() for w in m.get("withheld", [])
                       if w["fact_id"] in {r.id for r in passed} and "kind" in w} or {"not on the page"}
            out["lost"].append({**where, "item": item["id"], "stage": STAGES[reached], "why": sorted(why)})

        for r in mine:
            held = [i for i in ref["items"] if set(r.fact.posts) & set(i["posts"]) and holds(text[r.id], i["terms"])]
            expected = {j for i in held or ref["items"] for j in i["jobs"]} | set([] if held else ref.get("jobs", []))
            if not (r.job.publishable and r.job.job):
                n["records unassigned"] += 1
                continue
            n["records assigned"] += 1
            if r.job.job.id in expected:
                n["records assigned to a right job"] += 1
            else:
                out["wrong"].append({**where, "fact": r.id, "risk": "job", "got": r.job.job.id, "expected": sorted(expected)})

        for code in ref.get("codes", []):
            n["codes"] += 1
            n["codes extracted"] += any(code in text[r.id].upper() for r in mine)
            n["codes extracted as records"] += any(code == d.code.strip().upper() for r in mine for d in r.fact.dtcs)
            n["codes published"] += any(code in s.upper() for s in shown.values())
        extra = {c.upper() for s in shown.values() for c in _DTC_LITERAL.findall(s)} - set(ref.get("codes", []))
        out["wrong"] += [{**where, "risk": "code", "got": c} for c in sorted(extra)]

        if not ref["relevant"]:
            n["irrelevant chunks"] += 1
            n["irrelevant chunks that published"] += bool(shown)
            out["wrong"] += [{**where, "risk": "irrelevant", "got": p} for p in shown]

        by_id = {r.id: r for r in mine}
        for name, model in models.items():
            for note in model.get("field_notes", []):
                if note["key"] == "outcome" and note["fact_id"] in by_id:
                    status = by_id[note["fact_id"]].fact.outcome.status
                    expected = {i.get("outcome") for i in ref["items"] if set(i["posts"]) & set(note["posts"])}
                    n["outcomes published"] += 1
                    if status not in expected:
                        out["wrong"].append({**where, "fact": note["fact_id"], "risk": "outcome", "got": status})
                    out["inspect"].append({**where, "page": name, "what": f"outcome {note['value']}", "posts": note["posts"],
                                           "text": note["action"]})
            for spec in model.get("specifications", []):
                if sid not in spec["sids"]:
                    continue
                if spec["disputed"] or "manual" in spec["comparison"] or is_safety(spec["display"], "", False, spec["item"]):
                    n["values to inspect"] += 1
                    out["inspect"].append({**where, "page": name, "what": f"value {spec['tag']}; {spec['comparison']}",
                                           "text": f"{spec['item']}: {spec['display']}"})
        out["inspect"].append({**where, "what": "traps", "text": ref.get("traps", "")})
        out["inspect"] += [{**where, "page": p, "what": "published", "text": s} for p, s in shown.items()]
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("arm", type=Path)
    parser.add_argument("reference", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--layout", choices=("jobs", "legacy"), default="jobs")
    args = parser.parse_args()
    reference = json.loads(args.reference.read_text())
    base = Config.load()
    args.out.mkdir(parents=True)
    out = args.out.resolve()
    raw = {**base.raw, "paths": {**base.raw["paths"], "data_dir": str(out / "data"), "wiki_dir": str(out / "wiki")},
           "export": {**base.raw["export"], "layout": args.layout}}
    cfg = Config(base.root, raw, base.sources, base.topics)
    cfg.ensure_dirs()
    with closing(sqlite3.connect(f"{args.arm.resolve(strict=True).as_uri()}?mode=ro", uri=True)) as source, \
            closing(sqlite3.connect(cfg.db_path)) as copy:
        source.backup(copy)
    with connect(cfg.db_path) as conn:
        export_all(cfg, conn, TopicIndex(cfg.topics))
        result = score(cfg, conn, reference)
        result["qa"] = check_wiki(cfg, conn)
    (out / "score.json").write_text(json.dumps(result, indent=1, ensure_ascii=False))
    for gen, counts in result["counts"].items():
        print(gen, json.dumps(counts))
    print("lost at:", dict(Counter(x["stage"] for x in result["lost"])), "| wrong:", dict(Counter(x["risk"] for x in result["wrong"])),
          "| qa violations:", len(result["qa"]))
    print("read by hand:", out / "score.json")


if __name__ == "__main__":
    main()

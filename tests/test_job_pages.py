"""Task 17: one page per approved job, variants by application and condition, a private queue for the rest.

The chunks below are synthetic; no forum text is reproduced."""
from __future__ import annotations

import json
import re

from xw.db import now
from xw.export import export_all
from xw.identity import bind
from xw.qa import check_wiki
from xw.schemas import Fact
from xw.topics import TopicIndex
from xw.verify import claims_for_fact

JOB = ("diagnostics", "smod", "SMOD radiator transmission cooler failure")


def _jobs(cfg):
    cfg.raw["export"]["layout"] = "jobs"


def _thread(conn, author: str, text: str) -> tuple[int, int]:
    n = conn.execute("SELECT count(*) FROM threads").fetchone()[0]
    tid = conn.execute("INSERT INTO threads(source_id, url, title, author) VALUES('thenewx', ?, 'Cooler thread', ?)",
                       (f"https://example.invalid/t/{n}", author)).lastrowid
    cid = conn.execute("INSERT INTO chunks(thread_id, idx, text) VALUES(?, 0, ?)", (tid, text)).lastrowid
    return tid, cid


def _fact(conn, author: str, text: str, fact: dict, verdicts: dict[str, str] | None = None) -> int:
    tid, cid = _thread(conn, author, text)
    fid = conn.execute("INSERT INTO facts(thread_id, chunk_id, fact_json, grounding_json, created_at) VALUES(?,?,?,?,?)",
                       (tid, cid, json.dumps(fact), "{}", now())).lastrowid
    keys = [k for k, _ in claims_for_fact(Fact.model_validate(fact))]
    verdicts = verdicts or {}
    conn.executemany("INSERT INTO verdicts(fact_id, claim_key, by, verdict, created_at) VALUES(?, ?, 'local', ?, ?)",
                     [(fid, k, verdicts.get(k, "supported"), now()) for k in keys])
    bind(conn, fid, "local", keys)
    conn.commit()
    return fid


def _v2(**extra) -> dict:
    cat, _, title = JOB
    return {"category": cat, "topic": title, "title": title, "extraction_version": 2, "kind": "experience",
            "posts": [1], **extra}


def _v1(topic: str, category: str = "diagnostics", **extra) -> dict:
    return {"category": category, "topic": topic, "title": topic, **extra}


def _post(author: str, body: str) -> str:
    return f"### Post 1 by {author} (2020-01-01)\n{body}\n"


def _page(cfg, cat=JOB[0], slug=JOB[1]):
    path = cfg.wiki_dir / "second-gen" / cat / f"{slug}.md"
    return path.read_text(encoding="utf-8") if path.exists() else None


def _section(page: str, name: str) -> str:
    m = re.search(rf"^## {re.escape(name)}\n(.*?)(?=^## |\Z)", page, re.M | re.S)
    return m.group(1) if m else ""


def _queue(cfg):
    return json.loads((cfg.data_dir / "queue" / "unassigned-second-gen.json").read_text(encoding="utf-8"))


def _three_reports(conn):
    a = _fact(conn, "alpha", _post("alpha", "On my 2007 Xterra with the tow package the fluid went pink and milky. "
                                   "I ran a separate cooler and skipped the radiator one; still fine after two years. "
                                   "Watch the old hose clamps, mine wept."),
              _v2(years=[2007], conditions=["tow package"], summary="An owner bypassed the radiator cooler with a separate cooler.",
                  outcome={"status": "worked", "duration": "two years"},
                  mistakes=["Old hose clamps can weep after the bypass."]))
    b = _fact(conn, "bravo", _post("bravo", "Same here on a 2007 with the tow package. I swapped in a new radiator "
                                   "rather than bypassing, and the shifting stayed rough."),
              _v2(years=[2007], conditions=["tow package"], summary="An owner replaced the radiator instead of bypassing it.",
                  outcome={"status": "failed"}))
    c = _fact(conn, "charlie", _post("charlie", "My 2012 never mixed fluids, so I left the cooler alone and kept checking "
                                     "the dipstick color."),
              _v2(years=[2012], summary="An owner of a later truck saw no mixing and only watched the fluid color.",
                  tips=["Check the dipstick color for pink fluid."]))
    return a, b, c


def test_jobs_layout_publishes_only_approved_jobs_and_queues_the_rest(cfg, conn):
    _fact(conn, "delta", _post("delta", "The cooler in the radiator cracked and mixed the fluids."),
          _v1(JOB[2], summary="A cracked radiator cooler mixes coolant into the transmission fluid."))
    stray = _fact(conn, "echo", _post("echo", "I painted my roof rack flat black and it looks great."),
                  _v1("Roof rack paint ideas from one owner", "mods", summary="One owner painted the roof rack flat black."))
    export_all(cfg, conn, TopicIndex(cfg.topics))     # legacy: the model's own title gets a page
    assert (cfg.wiki_dir / "second-gen" / "mods" / "roof-rack-paint-ideas-from-one-owner.md").exists()

    _jobs(cfg)
    export_all(cfg, conn, TopicIndex(cfg.topics))
    assert _page(cfg) is not None
    published = "\n".join(p.read_text(encoding="utf-8") for p in cfg.wiki_dir.rglob("*") if p.is_file())
    assert "Roof rack paint ideas" not in published and "flat black" not in published
    assert not (cfg.wiki_dir / "second-gen" / "mods" / "roof-rack-paint-ideas-from-one-owner.md").exists()
    queued = _queue(cfg)
    entry = next(e for e in queued["items"] if any(f["fact_id"] == stray for f in e["facts"]))
    assert entry["reason"] == "no approved job" and entry["proposed_title"] == "Roof rack paint ideas from one owner"
    assert not check_wiki(cfg, conn)


def test_a_job_page_with_no_publishable_body_is_withheld_and_queued(cfg, conn):
    _jobs(cfg)
    fid = _fact(conn, "delta", _post("delta", "The cooler in the radiator cracked and mixed the fluids."),
                _v1(JOB[2], summary="A cracked radiator cooler mixes coolant into the transmission fluid."),
                {"summary": "unsupported"})
    export_all(cfg, conn, TopicIndex(cfg.topics))
    assert _page(cfg) is None
    entry = next(e for e in _queue(cfg)["items"] if any(f["fact_id"] == fid for f in e["facts"]))
    assert entry["reason"] == "no publishable content" and entry["slug"] == JOB[1]
    index = (cfg.wiki_dir / "second-gen" / "index.md").read_text(encoding="utf-8")
    assert f"| {JOB[2]} |  | not-started | 0 |" in index
    assert not check_wiki(cfg, conn)


def test_variants_group_reports_by_application_and_condition_with_each_sources_report_together(cfg, conn):
    _jobs(cfg)
    a, b, c = _three_reports(conn)
    export_all(cfg, conn, TopicIndex(cfg.topics))
    page = _page(cfg)
    notes = _section(page, "Field notes")
    variants = re.findall(r"^### (.+)$", notes, re.M)
    assert variants == ["2007 · when: tow package", "2012"]
    first = notes.split("### 2012")[0]
    sid = {fid: f"t{conn.execute('SELECT thread_id FROM facts WHERE id=?', (fid,)).fetchone()[0]}" for fid in (a, b, c)}
    # each source's action, outcome, warning and citation sit together, in one card
    card_a = re.search(rf"^- \[{sid[a]}\] .*?(?=^- \[|\Z)", first, re.M | re.S).group(0)
    assert "bypassed the radiator cooler" in card_a and "Outcome: Worked (two years)" in card_a
    assert "Warning: Old hose clamps can weep" in card_a and "post #1" in card_a
    card_b = re.search(rf"^- \[{sid[b]}\] .*?(?=^- \[|\Z)", first, re.M | re.S).group(0)
    assert "replaced the radiator instead" in card_b and "Outcome: Failed" in card_b
    assert "Tip: Check the dipstick color" in notes.split("### 2012")[1]
    # the old flat sections are gone from a job page: no source's report is split across the page
    for gone in ("## Tips & gotchas", "## Common mistakes", "## Report details"):
        assert gone not in page
    assert not check_wiki(cfg, conn)


def test_the_summary_leads_with_one_report_per_variant_and_keeps_every_dissent_in_field_notes(cfg, conn):
    _jobs(cfg)
    texts = ["the radiator cooler cracked", "the shifting went soft", "the fluid looked pink",
             "the dealer flushed it twice", "a bypass hose kit was used", "the new radiator fixed it"]
    for i, t in enumerate(texts):
        _fact(conn, f"user{i}", _post(f"user{i}", f"On my 2008 {t} and that is all I know."),
              _v2(years=[2008], summary=f"Report {chr(65 + i)}: {t}."))
    export_all(cfg, conn, TopicIndex(cfg.topics))
    page = _page(cfg)
    summary = [line for line in _section(page, "Summary").splitlines() if line.startswith("Report ")]
    assert len(summary) == 1
    assert "5 more reports are under Field notes" in _section(page, "Summary")
    notes = _section(page, "Field notes")
    for i, t in enumerate(texts):
        assert f"Report {chr(65 + i)}: {t}." in notes            # nothing deleted, dissent included
    assert not check_wiki(cfg, conn)


def test_known_facts_come_before_field_notes_and_the_guide_link_stays(cfg, conn):
    _jobs(cfg)
    _three_reports(conn)
    guides = cfg.wiki_dir / "second-gen" / "vehicle" / "guides"
    guides.mkdir(parents=True)
    (guides / f"{JOB[1]}.md").write_text("# SMOD guide\n\nHand-written.\n\n## Sources\n\n- [S1] Factory service manual <https://example.org/fsm>\n",
                                          encoding="utf-8")
    export_all(cfg, conn, TopicIndex(cfg.topics))
    page = _page(cfg)
    assert f"../vehicle/guides/{JOB[1]}.md" in page
    assert page.index("## Summary") < page.index("## Field notes")
    index = (cfg.wiki_dir / "second-gen" / "index.md").read_text(encoding="utf-8")
    assert f"[Guide](vehicle/guides/{JOB[1]}.md)" in index
    assert not check_wiki(cfg, conn)


def test_specifications_are_known_facts_shown_before_field_notes(cfg, conn):
    _jobs(cfg)
    _three_reports(conn)
    _fact(conn, "foxtrot", _post("foxtrot", "On my 2009 the cooler line fitting is 1/4 inch."),
          _v2(years=[2009], kind="spec", summary="One owner measured the cooler line fitting.",
              specs=[{"item": "Cooler line fitting", "value": "1/4", "unit": "inch"}]))
    export_all(cfg, conn, TopicIndex(cfg.topics))
    page = _page(cfg)
    assert page.index("## Specifications") < page.index("## Field notes")
    assert "Known facts" in _section(page, "Specifications")
    assert not check_wiki(cfg, conn)


def test_legacy_layout_is_the_default(cfg):
    assert cfg.export.layout == "legacy"


def test_spellings_of_one_trim_form_one_variant_and_unknown_trims_stay_apart(cfg, conn):
    _jobs(cfg)
    for i, spelling in enumerate(("PRO-4X", "Pro-4X", "P4X", "pro4x")):
        _fact(conn, f"trim{i}", _post(f"trim{i}", f"My 2011 {spelling} had a cracked cooler and I bypassed it."),
              _v2(years=[2011], trims=[spelling], summary=f"Owner {chr(65 + i)} bypassed a cracked cooler."))
    _fact(conn, "golf", _post("golf", "My 2011 Matic S fluid turned pink after the cooler failed."),
          _v2(years=[2011], trims=["Matic S"], summary="An owner saw pink fluid after the cooler failed."))
    export_all(cfg, conn, TopicIndex(cfg.topics))
    notes = _section(_page(cfg), "Field notes")
    variants = re.findall(r"^### (.+)$", notes, re.M)
    assert variants == ["2011 · Matic S", "2011 · PRO-4X"]
    assert len(re.findall(r"^- \[t\d+\]", notes.split("### 2011 · PRO-4X")[1], re.M)) == 4
    assert not check_wiki(cfg, conn)

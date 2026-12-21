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


def test_spellings_of_one_trim_form_one_variant(cfg, conn):
    _jobs(cfg)
    for i, spelling in enumerate(("PRO-4X", "Pro-4X", "P4X", "pro4x")):
        _fact(conn, f"trim{i}", _post(f"trim{i}", f"My 2011 {spelling} had a cracked cooler and I bypassed it."),
              _v2(years=[2011], trims=[spelling], summary=f"Owner {chr(65 + i)} bypassed a cracked cooler."))
    _fact(conn, "golf", _post("golf", "My 2011 Matic S fluid turned pink after the cooler failed."),
          _v2(years=[2011], trims=["Matic S"], summary="An owner saw pink fluid after the cooler failed."))
    export_all(cfg, conn, TopicIndex(cfg.topics))
    notes = _section(_page(cfg), "Field notes")
    variants = re.findall(r"^### (.+)$", notes, re.M)
    assert variants == ["2011", "2011 · PRO-4X"]           # a fluid name is not a trim and heads no variant
    assert len(re.findall(r"^- \[t\d+\]", notes.split("### 2011 · PRO-4X")[1], re.M)) == 4
    assert not check_wiki(cfg, conn)


def test_non_trims_are_kept_out_of_applicability_and_qa_refuses_one(cfg, conn):
    _jobs(cfg)
    fid = _fact(conn, "hotel", _post("hotel", "My Silver 2011 Xterra PRO-4X 4x4 runs Matic S fluid with an M226 axle."),
                _v2(years=[2011], trims=["Silver", "Xterra", "PRO-4X", "4x4", "Matic S", "M226"],
                    summary="An owner runs a different fluid in the transmission."))
    export_all(cfg, conn, TopicIndex(cfg.topics))
    page = _page(cfg)
    assert re.findall(r"^### (.+)$", _section(page, "Field notes"), re.M) == ["2011 · 4x4 · PRO-4X"]
    rel = "second-gen/diagnostics/smod.json"
    model_path = cfg.data_dir / "model" / rel
    model = json.loads(model_path.read_text(encoding="utf-8"))
    assert model["metadata"]["applies_to"]["trims"] == ["PRO-4X"]
    assert not check_wiki(cfg, conn)
    # a model that publishes a non-trim is refused, even though the stored fact names it
    model["metadata"]["applies_to"]["trims"].append("Matic S")
    sid = f"t{conn.execute('SELECT thread_id FROM facts WHERE id=?', (fid,)).fetchone()[0]}"
    model["metadata_provenance"].append({"field": "trims", "value": "Matic S",
                                         "claims": [{"fact_id": fid, "claim_key": "applies", "source_id": sid}]})
    model_path.write_text(json.dumps(model), encoding="utf-8")
    assert any("not a factory trim: Matic S" in v for v in check_wiki(cfg, conn))


def test_a_drivetrain_or_engine_filed_as_a_trim_keeps_limiting_the_report(cfg, conn):
    _jobs(cfg)
    _fact(conn, "india", _post("india", "On my 2005 4x4 the cooler line rubs the front driveshaft."),
          _v2(years=[2005], trims=["4x4"], summary="A cooler line can rub the front driveshaft."))
    _fact(conn, "juliet", _post("juliet", "My 2006 Supercharged truck runs hotter, so I added a cooler."),
          _v2(years=[2006], trims=["Supercharged"], summary="An owner added a cooler to a hotter-running truck."))
    export_all(cfg, conn, TopicIndex(cfg.topics))
    page = _page(cfg)
    assert re.findall(r"^### (.+)$", _section(page, "Field notes"), re.M) == ["2005 · 4x4", "2006 · Supercharged"]
    applies = json.loads((cfg.data_dir / "model/second-gen/diagnostics/smod.json").read_text(encoding="utf-8"))["metadata"]["applies_to"]
    assert (applies["trims"], applies["engine"], applies["drivetrain"]) == ([], ["Supercharged"], ["4x4"])
    assert not check_wiki(cfg, conn)


def test_a_review_of_the_sorted_applicability_claim_applies_and_a_human_answer_carries_over(cfg, conn):
    from xw.export import load_rows
    from xw.review import apply_reviews, export_review
    from xw.triage import reapply_decisions
    text = _post("kilo", "My Silver 2011 Xterra PRO-4X 4x4 had a cracked cooler.")
    fact = _v2(years=[2011], trims=["Silver", "PRO-4X", "4x4"], summary="An owner found a cracked cooler.")
    fid = _fact(conn, "kilo", text, fact, {"applies": "partial"})
    batch = export_review(cfg, conn, TopicIndex(cfg.topics))[0]
    item = next(i for i in json.loads(batch.read_text(encoding="utf-8"))["items"] if i["id"] == f"f{fid}:applies")
    assert "Silver" not in item["claim"] and "drivetrain 4x4" in item["claim"]     # judged as it publishes
    answers = batch.with_name(batch.stem + ".verdicts.json")
    answers.write_text(json.dumps({"verdicts": [{"id": item["id"], "verdict": "approve"}]}), encoding="utf-8")
    result = apply_reviews(cfg, conn, by="human")
    assert (result["applied"], result["stale"]) == (1, 0)
    # a re-extraction makes a new fact in the same thread stating the same claim: the person's answer follows it
    tid, cid = conn.execute("SELECT thread_id, chunk_id FROM facts WHERE id=?", (fid,)).fetchone()
    new = conn.execute("INSERT INTO facts(thread_id, chunk_id, fact_json, grounding_json, created_at) VALUES(?,?,?,?,?)",
                       (tid, cid, json.dumps(fact), "{}", now())).lastrowid
    conn.commit()
    reapply_decisions(conn)
    row = next(r for r in load_rows(conn, cfg.verify.consensus_runs) if r.id == new)
    assert row.verdicts["applies"]["human"] == "approve"


class _Judge:
    """Refuses a claim that names the colour or a number the source lacks (so every decoy); keeps what it was asked."""

    def __init__(self):
        self.claims = []

    def chat_json(self, system, user, schema=None):
        source, _, listing = user.partition("\n\nCLAIMS:\n")
        items = re.findall(r"^(\d+)\. (.*)$", listing, re.M)
        self.claims += [claim for _, claim in items]
        known = set(re.findall(r"\d+", source))
        return {"verdicts": [{"id": int(n), "verdict": "supported" if "Silver" not in claim
                              and set(re.findall(r"\d+", claim)) <= known else "unsupported"} for n, claim in items]}


def test_the_verifier_judges_the_applicability_that_publishes(cfg, conn):
    """A verdict on the stored claim ("trims Silver, PRO-4X, 4x4") says nothing about the sorted one that publishes."""
    from xw.census import verification
    from xw.export import load_rows
    from xw.verify import verify_pending
    text = _post("papa", "My Silver 2011 Xterra PRO-4X 4x4 had a cracked cooler.")
    fact = _v2(years=[2011], trims=["Silver", "PRO-4X", "4x4"], summary="An owner found a cracked cooler.")
    fid = _fact(conn, "papa", text, fact)
    runs = cfg.verify.consensus_runs
    judge = _Judge()
    verify_pending(cfg, conn, judge, redo=True, log=lambda m: None)
    applies = [c for c in judge.claims if c.startswith("This repair, part or information applies to")]
    assert applies and not any("Silver" in c for c in applies) and any("drivetrain 4x4" in c for c in applies)
    assert load_rows(conn, runs)[0].verdicts["applies"]["local"] == "supported"
    assert verification(conn, runs)["complete"]
    seen = len(judge.claims)
    verify_pending(cfg, conn, judge, log=lambda m: None)
    assert len(judge.claims) == seen     # the verdict is bound to the claim it judged, so nothing is asked twice


def test_an_old_verdict_on_unsorted_applicability_is_not_adopted_for_the_sorted_claim(cfg, conn):
    from xw.export import load_rows
    from xw.identity import adopt
    fact = _v2(years=[2011], trims=["Silver", "PRO-4X"], summary="An owner found a cracked cooler.")
    changed = _fact(conn, "quebec", _post("quebec", "My Silver 2011 Xterra PRO-4X had a cracked cooler."), fact)
    same = _fact(conn, "romeo", _post("romeo", "My 2011 Xterra PRO-4X had a cracked cooler."), fact | {"trims": ["PRO-4X"]})
    conn.execute("DELETE FROM verdict_identity")
    adopt(conn)     # what a migration does with verdicts from before they were bound
    rows = {r.id: r.verdicts for r in load_rows(conn, cfg.verify.consensus_runs)}
    assert "applies" not in rows[changed] and rows[changed]["summary"]["local"] == "supported"
    assert rows[same]["applies"]["local"] == "supported"


def test_years_filed_as_a_trim_keep_limiting_the_report(cfg, conn):
    _jobs(cfg)
    pre = _fact(conn, "lima", _post("lima", "This cooler bypass is best for pre-'08 models."),
                _v2(trims=["Pre-'08"], summary="A cooler bypass suits the earlier trucks."))
    _fact(conn, "mike", _post("mike", "On my 2011 the cooler looked fine at inspection."),
          _v2(trims=["2011"], summary="An owner inspected the cooler and found it sound."))
    first_gen = _fact(conn, "november", _post("november", "In my 2003 I replaced the cooler lines."),
                      _v2(trims=["2003"], summary="An owner replaced the cooler lines."))
    older = _fact(conn, "oscar", _post("oscar", "The 02-04's use another cooler fitting."),
                  _v2(trims=["02-04"], summary="Earlier trucks use another cooler fitting."))
    export_all(cfg, conn, TopicIndex(cfg.topics))
    page = _page(cfg)
    assert re.findall(r"^### (.+)$", _section(page, "Field notes"), re.M) == ["2011", "Pre-'08 model years"]
    path = cfg.data_dir / "model/second-gen/diagnostics/smod.json"
    model = json.loads(path.read_text(encoding="utf-8"))
    assert (model["metadata"]["applies_to"]["years"], model["metadata"]["applies_to"]["year_ranges"]) == ([2011], ["Pre-'08"])
    # a second-generation source's report on 2003 or 2002-2004 trucks belongs to neither section
    shown = {c["fact_id"] for v in model["variants"] for c in v["cards"]}
    assert pre in shown and not shown & {first_gen, older}
    assert not check_wiki(cfg, conn)
    row = conn.execute("SELECT fact_json FROM facts WHERE id=?", (pre,)).fetchone()[0]
    conn.execute("UPDATE facts SET fact_json=? WHERE id=?", (json.dumps(json.loads(row) | {"trims": []}), pre))
    assert any("metadata value absent from source claim: year_ranges" in v for v in check_wiki(cfg, conn))

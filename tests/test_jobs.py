"""Task 08: deterministic, generation-scoped job identity and routing (`xw.jobs`)."""
from __future__ import annotations

import json

import pytest

from xw.db import now
from xw.identity import bind
from xw.jobs import JobRegistry, assign_rows, record_assignments, normalize_title
from xw.export import build_pages, export_all, load_rows, route_rows
from xw.topics import TopicIndex

SPEC = {
    "first-gen": {"categories": {
        "mods": {"title": "Mods", "topics": [{"slug": "tires", "title": "Tires, wheels and fitment"},
                                             {"slug": "bumpers", "title": "Bumpers, sliders and skid plates"}]},
        "repair": {"title": "Repair", "topics": [{"slug": "steering", "title": "Ball joints, tie rods and steering linkage"}]},
    }},
    "second-gen": {"categories": {
        "mods": {"title": "Mods", "topics": [{"slug": "tires", "title": "Tires, wheels and fitment"}]},
        "repair": {"title": "Repair", "topics": [{"slug": "pump", "title": "Fuel pump and sending unit", "id": "fuel-pump"},
                                                 {"slug": "dup-a", "title": "Shared title"}]},
        "maintenance": {"title": "Maintenance", "topics": [{"slug": "dup-b", "title": "shared  TITLE"}]},
    }},
}


def test_job_ids_are_generation_scoped_stable_and_survive_a_slug_rename():
    reg = JobRegistry(SPEC)
    assert reg.get("first-gen/tires").title == reg.get("second-gen/tires").title
    assert reg.get("first-gen/tires") != reg.get("second-gen/tires")
    assert reg.get("second-gen/fuel-pump").slug == "pump"          # an explicit id outlives the slug
    renamed = json.loads(json.dumps(SPEC))
    renamed["second-gen"]["categories"]["repair"]["topics"][0]["slug"] = "fuel-pump-and-sender"
    assert JobRegistry(renamed).get("second-gen/fuel-pump").slug == "fuel-pump-and-sender"
    assert JobRegistry(SPEC).fingerprint == reg.fingerprint
    assert JobRegistry(renamed).fingerprint != reg.fingerprint


def test_a_duplicate_job_id_is_refused():
    bad = json.loads(json.dumps(SPEC))
    bad["first-gen"]["categories"]["repair"]["topics"].append({"slug": "x", "title": "Other", "id": "tires"})
    with pytest.raises(ValueError, match="duplicate job id"):
        JobRegistry(bad)


@pytest.mark.parametrize("title, category, gen, status, job", [
    ("Tires, wheels and fitment", "mods", "first-gen", "exact", "first-gen/tires"),
    ("  tires, WHEELS and   fitment ", "mods", "first-gen", "exact", "first-gen/tires"),
    ("Tires, wheels and fitment", "reference", "first-gen", "title_recovered", "first-gen/tires"),
    ("Ball joints, tie rods and steering linkage", "repair", "second-gen", "cross_generation", None),
    ("Tire, wheel and fitment", "mods", "first-gen", "unknown", None),          # no fuzzy matching for v2
    ("none of these", "repair", "second-gen", "unknown", None),
    ("Shared title", "repair", "second-gen", "ambiguous", None),                  # two jobs share the normalized title
    ("", "repair", "second-gen", "unknown", None),
])
def test_v2_assignment_uses_only_unique_exact_titles_in_the_facts_generation(title, category, gen, status, job):
    a = JobRegistry(SPEC).assign(title, category, gen)
    assert a.status == status
    assert (a.job.id if a.job else None) == job
    assert (a.proposed_title, a.proposed_category) == (title, category)
    assert a.publishable == (job is not None)
    if a.job:
        assert a.job.category in ("mods", "repair")   # the registry, not the model, decides the category


def test_normalize_title_folds_case_space_and_unicode_but_not_words():
    assert normalize_title("Ｔires, wheels  AND fitment.") == normalize_title("tires, wheels and fitment")
    assert normalize_title("Tire, wheel and fitment") != normalize_title("Tires, wheels and fitment")


def _fact(conn, source="xterranation", topic="Tires, wheels and fitment", category="reference", extra=None):
    tid = conn.execute("INSERT INTO threads(source_id, url, title, author) VALUES(?, ?, 'Tires', 'op')",
                       (source, f"https://example.invalid/{conn.execute('SELECT count(*) FROM threads').fetchone()[0]}")).lastrowid
    cid = conn.execute("INSERT INTO chunks(thread_id, idx, text) VALUES(?, 0, ?)",
                       (tid, "### Post 1 by op (2010-01-01)\nI run 31 inch tires on stock wheels with a slight rub.")).lastrowid
    fact = {"extraction_version": 2, "category": category, "topic": topic, "kind": "experience", "posts": [1],
            "summary": "An owner runs 31 inch tires on stock wheels with a slight rub.", **(extra or {})}
    fid = conn.execute("INSERT INTO facts(thread_id, chunk_id, fact_json, grounding_json) VALUES(?, ?, ?, '{}')",
                       (tid, cid, json.dumps(fact))).lastrowid
    keys = ("summary", "kind", "posts")
    conn.executemany("INSERT INTO verdicts(fact_id, claim_key, by, verdict, created_at) VALUES(?, ?, 'local', 'supported', ?)",
                     [(fid, k, now()) for k in keys])
    bind(conn, fid, "local", keys)
    conn.commit()
    return fid


def _first_gen(cfg):
    from xw import generations
    return next(s["id"] for s in cfg.sources if generations.source_generation(cfg, s["id"]) == "first-gen")


def test_a_title_recovered_fact_routes_to_the_registry_job_and_keeps_the_model_proposal(cfg, conn):
    src = _first_gen(cfg)
    fid = _fact(conn, src, "Tires, wheels and fitment", "reference")
    other = _fact(conn, src, "none of these", "repair")
    routed, unrouted = route_rows(cfg, load_rows(conn))
    row = next(r for r in routed["first-gen"] if r.id == fid)
    assert row.job.status == "title_recovered" and row.job.job.id.startswith("first-gen/")
    assert row.job.proposed_category == "reference" and row.fact.category == "reference"   # the stored fact is untouched
    pages = build_pages(routed["first-gen"], TopicIndex(cfg.topics), "first-gen")
    assert [(c, p.topic.title) for (c, _), p in pages.items()] == [(row.job.job.category, "Tires, wheels and fitment")]
    reasons = {r.id: why for r, why in unrouted}
    assert "unknown" in reasons[other] and "none of these" in reasons[other]


def test_routing_is_identical_across_reruns_and_independent_of_fact_order(cfg, conn):
    src = _first_gen(cfg)
    ids = [_fact(conn, src, t, c) for t, c in (("Tires, wheels and fitment", "reference"), ("nope", "mods"),
                                               ("Bumpers, sliders and skid plates", "repair"))]
    rows = load_rows(conn)
    first = {r.id: (a.status, a.job and a.job.id) for r, a in assign_rows(cfg, rows)}
    again = {r.id: (a.status, a.job and a.job.id) for r, a in assign_rows(cfg, list(reversed(load_rows(conn))))}
    assert first == again and set(first) == set(ids)


def test_a_rejected_job_claim_quarantines_the_fact(cfg, conn):
    src = _first_gen(cfg)
    fid = _fact(conn, src, "Bumpers, sliders and skid plates", "repair")
    from xw.verify import claims_for_fact
    from xw.schemas import Fact
    fact = Fact.model_validate_json(conn.execute("SELECT fact_json FROM facts WHERE id=?", (fid,)).fetchone()[0])
    assert "job" in dict(claims_for_fact(fact))
    conn.execute("INSERT INTO verdicts(fact_id, claim_key, by, verdict, created_at) VALUES(?, 'job', 'claude', 'reject', ?)", (fid, now()))
    conn.commit()
    routed, unrouted = route_rows(cfg, load_rows(conn))
    assert fid not in {r.id for r in routed["first-gen"]}
    assert "job assignment" in dict((r.id, w) for r, w in unrouted)[fid]


def test_the_job_claim_asks_where_a_report_belongs_and_never_becomes_a_decoy(cfg):
    from xw.schemas import Fact
    from xw.verify import claims_for_fact, verify_claims
    title = "Engine trouble codes (KA24DE and VG33E)"
    fact = Fact(extraction_version=2, category="diagnostics", topic=title, title="t", summary="A code came back after a reset.")
    job = dict(claims_for_fact(fact))["job"]
    assert title in job and fact.summary in job and "belongs on the wiki page" in job
    assert "belongs on a wiki page" in (cfg.root / "prompts" / "verify.md").read_text()   # the verifier is told how to judge it
    seen = []

    class Judge:
        def chat_json(self, system, user, schema=None):
            claims = user.split("CLAIMS:\n")[1].splitlines()
            seen.extend(c for c in claims if "ft-lb" in c or c.split(". ", 1)[1] != job)
            return {"verdicts": [{"id": n, "verdict": "supported" if c.endswith(job) else "unsupported"}
                                 for n, c in enumerate(claims, 1)]}

    # judged alone (an old verdict expired): "KA29DE" would be a filing question too, not a false statement about the source
    assert verify_claims(Judge(), "", "The code came back.", [("job", job)], runs=2) == {"job": "supported"}
    assert len(seen) == 2 and all("ft-lb" in d and "Engine trouble codes" not in d for d in seen)


def test_the_verifier_sees_what_the_page_covers_but_the_claim_stays_the_same(cfg, conn):
    from test_pipeline import FakeVerifier
    from xw.verify import claims_for_fact, verify_pending
    from xw.schemas import Fact
    src = _first_gen(cfg)
    fid = _fact(conn, src, "Tires, wheels and fitment", "mods")
    v1 = _fact(conn, src, "Tires, wheels and fitment", "mods", {"extraction_version": 1})
    conn.execute("DELETE FROM verdicts")
    conn.commit()
    sent = []

    class Spy(FakeVerifier):
        def chat_json(self, system, user, schema=None):
            sent.extend(c for c in user.split("CLAIMS:\n")[1].splitlines())
            return super().chat_json(system, user, schema)

    verify_pending(cfg, conn, Spy(cfg), log=lambda m: None)
    filed = [c for c in sent if "belongs on the wiki page" in c]
    assert filed and all("also covers: " in c and "lug nuts" in c and "backspacing" in c for c in filed)
    assert sum("also covers: " in c for c in sent) == len(filed)
    stored = Fact.model_validate_json(conn.execute("SELECT fact_json FROM facts WHERE id=?", (fid,)).fetchone()[0])
    assert "also covers" not in dict(claims_for_fact(stored))["job"]   # covers is our page description, not part of the claim
    assert "the claim says the page also covers" in (cfg.root / "prompts" / "verify.md").read_text()
    assert v1


def test_every_copy_of_the_reviewer_instructions_says_how_to_judge_a_filing():
    from pathlib import Path
    from xw.review import INSTRUCTIONS
    repo = Path(__file__).resolve().parents[1]
    for text in (INSTRUCTIONS, *((repo / p).read_text() for p in (
            ".claude/agents/wiki-reviewer.md", ".codex/agents/wiki-reviewer.toml",
            ".agents/skills/source-command-review-wiki/SKILL.md"))):
        assert "belongs on a wiki page" in text and "title is ours" in text


def test_v1_facts_keep_legacy_fuzzy_routing(cfg, conn):
    src = _first_gen(cfg)
    fid = _fact(conn, src, "oil change how to", "maintenance", {"extraction_version": 1, "title": "Oil change"})
    routed, _ = route_rows(cfg, load_rows(conn))
    row = next(r for r in routed["first-gen"] if r.id == fid)
    assert row.job.status == "legacy"
    pages = build_pages(routed["first-gen"], TopicIndex(cfg.topics), "first-gen")
    assert any(p.topic.slug == "engine-oil-change" for p in pages.values())


def test_recorded_assignments_are_audited_without_rewriting_facts(cfg, conn):
    src = _first_gen(cfg)
    fid = _fact(conn, src, "Tires, wheels and fitment", "reference")
    before = conn.execute("SELECT fact_json FROM facts WHERE id=?", (fid,)).fetchone()[0]
    first = record_assignments(cfg, conn)
    assert first["changed"] == 0 and first["recorded"] == 1
    assert record_assignments(cfg, conn) == {**first, "recorded": 0, "unchanged": 1}
    row = conn.execute("SELECT * FROM job_assignments WHERE fact_id=?", (fid,)).fetchone()
    assert (row["status"], row["proposed_category"], row["proposed_title"]) == ("title_recovered", "reference", "Tires, wheels and fitment")
    assert conn.execute("SELECT fact_json FROM facts WHERE id=?", (fid,)).fetchone()[0] == before
    # a registry change that moves a job is reported, and the old row is kept as history
    cfg.topics["first-gen"]["categories"]["mods"]["topics"] = [
        t for t in cfg.topics["first-gen"]["categories"]["mods"]["topics"] if t["title"] != "Tires, wheels and fitment"]
    moved = record_assignments(cfg, conn)
    assert moved["changed"] == 1
    hist = conn.execute("SELECT status, superseded_at FROM job_assignments WHERE fact_id=? ORDER BY id", (fid,)).fetchall()
    assert [h["status"] for h in hist] == ["title_recovered", "cross_generation"] and hist[0]["superseded_at"] and not hist[1]["superseded_at"]


def test_export_places_a_recovered_fact_on_the_registry_page_and_qa_agrees(cfg, conn):
    from xw.qa import check_wiki
    src = _first_gen(cfg)
    _fact(conn, src, "Tires, wheels and fitment", "reference")
    topics = TopicIndex(cfg.topics)
    export_all(cfg, conn, topics)
    job = JobRegistry(cfg.topics).assign("Tires, wheels and fitment", "reference", "first-gen").job
    assert (cfg.wiki_dir / "first-gen" / job.category / f"{job.slug}.md").exists()
    assert not (cfg.wiki_dir / "first-gen" / "reference" / f"{job.slug}.md").exists()
    assert not check_wiki(cfg, conn)

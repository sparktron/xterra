"""Task 16: generation context in the secondary prompts, retry merges, post-scoped steps, literal codes and guide
fragments. Every fixture here is synthetic; none is forum text."""
from __future__ import annotations

import json

from xw import generations
from xw.crawl import GUIDE_MARK
from xw.export import export_all
from xw.extract import (_merge_retry, apply_guide_steps, extract_pending, guide_system, numbered_steps, resummarize,
                        summary_system)
from xw.qa import check_wiki
from xw.schemas import Extraction, Fact
from xw.topics import TopicIndex
from xw.verify import verify_pending

from test_pipeline import FakeVerifier


def _thread(conn, source, title, chunks):
    tid = conn.execute("INSERT INTO threads(source_id, url, title, author) VALUES(?, ?, ?, ?)",
                       (source, f"https://example.invalid/{title.replace(' ', '-')}", title, "writer")).lastrowid
    ids = [conn.execute("INSERT INTO chunks(thread_id, idx, text) VALUES(?, ?, ?)", (tid, i, text)).lastrowid
           for i, text in enumerate(chunks)]
    conn.commit()
    return tid, ids


class Recorder:
    """A fake local model that answers by the schema it is given, and records every call."""

    def __init__(self, facts=(), retry=None, steps=(), summary="A short job summary."):
        self.facts, self.retry, self.steps, self.summary = list(facts), retry, list(steps), summary
        self.calls: list[tuple[str, str, dict]] = []

    def chat_json(self, system, user, schema=None):
        self.calls.append((system, user, schema or {}))
        props = (schema or {}).get("properties", {})
        if "facts" in props:
            if self.retry is not None and "MISSED LITERALS" in user:
                return {"relevant": True, "facts": self.retry}
            return {"relevant": True, "facts": self.facts}
        if "steps" in props:
            return {"steps": self.steps}
        if "summary" in props:
            return {"summary": self.summary}
        return {}


def _fact(**over):
    base = {"category": "repair", "topic": "Control arms and bushings", "title": "Control arms and bushings",
            "summary": "", "kind": "procedure"}
    base.update(over)
    return Fact.model_validate(base)


# --- generation context ---------------------------------------------------------------------------------------------

def test_guide_and_summary_prompts_name_the_sources_generation(cfg, conn):
    first = generations.by_id(cfg)["first-gen"].prompt_vehicle
    second = generations.by_id(cfg)["second-gen"].prompt_vehicle
    assert first in guide_system(first) and first in summary_system(first)
    for prompt in (guide_system(first), summary_system(first)):
        assert "2nd-generation" not in prompt and second not in prompt

    guide = (f"THREAD: Re-index the torsion bars\n{GUIDE_MARK}\n### Post 1 by writer (2009-05-01)\n"
             "1. Mark the bar and the anchor before you start.\n2. Unload the bar with a puller.\n"
             "3. Move the anchor one spline and reload the bar.\n")
    _thread(conn, "xterranation-gen1", "Re-index the torsion bars", [guide])
    model = Recorder(facts=[{"category": "repair", "topic": "Torsion bars and front ride height",
                             "title": "Re-index torsion bars", "summary": "", "steps": ["Mark the bar"]}],
                     steps=["Mark the bar and anchor", "Unload the bar", "Move the anchor and reload the bar"])
    assert extract_pending(cfg, conn, model, TopicIndex(cfg.topics), log=lambda *_: None) == 1
    secondary = [system for system, _, schema in model.calls if "facts" not in schema.get("properties", {})]
    assert len(secondary) >= 2   # the guide call and the summary call
    assert all(first in system and "2nd-generation" not in system for system in secondary)

    # resummarize looks up the fact's own source generation
    model.calls.clear()
    model.summary = "Re-indexing the torsion bars to set the ride height."
    assert resummarize(conn, model, redo=True, cfg=cfg, log=lambda *_: None) == 1
    assert model.calls and all(first in system for system, _, _ in model.calls)


# --- retry merges ---------------------------------------------------------------------------------------------------

def test_a_retry_replaces_only_the_fact_for_the_same_job_and_never_lends_content_to_another():
    arm = _fact(posts=[1], steps=["Lift the truck", "Remove the wheel"], tips=["Soak the bolts first"])
    sway = _fact(topic="Sway bars and end links", title="Sway bars and end links", posts=[2],
                 steps=["Unbolt the end link", "Unbolt the bracket", "Pull the bar"])
    best = Extraction(relevant=True, facts=[arm, sway])

    # a longer list for the arm job that does not extend the first run's list: it replaces that job's fact, keeps
    # that fact's tips, and does not become a second arm procedure
    arm_again = _fact(posts=[1], steps=["Support the frame", "Remove the wheel", "Unbolt the arm", "Fit the new arm"])
    merged = _merge_retry(best, Extraction(relevant=True, facts=[arm_again]))
    arms = [f for f in merged.facts if f.topic == arm.topic]
    assert len(arms) == 1 and arms[0].steps == arm_again.steps and arms[0].tips == ["Soak the bolts first"]
    assert [f.steps for f in merged.facts if f.topic == sway.topic] == [sway.steps]

    # a retry fact for a job the first run did not have is added alone: it inherits nothing from the longest fact
    axle = _fact(topic="Front axle and CV joints", title="Front axle and CV joints", posts=[3],
                 steps=["Remove the hub nut", "Separate the knuckle", "Pull the axle", "Fit the new axle"])
    merged = _merge_retry(best, Extraction(relevant=True, facts=[axle]))
    added = [f for f in merged.facts if f.topic == axle.topic]
    assert len(merged.facts) == 3 and added[0].tips == [] and added[0].steps == axle.steps


def test_guide_steps_are_never_attached_to_a_lone_story_or_opinion():
    story = _fact(kind="experience", posts=[1], summary="An owner swapped the arm and it fixed the clunk.")
    steps = ["Lift the truck", "Remove the wheel", "Unbolt the arm"]
    assert apply_guide_steps(Extraction(relevant=True, facts=[story]), steps).facts[0].steps == []
    empty_procedure = _fact(posts=[1])
    assert apply_guide_steps(Extraction(relevant=True, facts=[empty_procedure]), steps).facts[0].steps == steps


# --- step counting and the post-scoped step call --------------------------------------------------------------------

UCA_CHUNK = (
    "### Post 20 by asker (2014-03-02)\nHas anyone swapped the upper arms on a lifted truck? Mine clunks.\n"
    "### Post 21 by helper (2014-03-03)\nHere is how I did mine.\n"
    "Step 1\nCut the alignment cam bolts if they are seized.\n"
    "Step 2\nPop the upper ball joint loose from the knuckle.\n"
    "Step 3\nTake the arm off and free the brake line and sensor clips.\n"
    "Step 4\nFit the new arm with anti-seize on the cam bolts.\n"
    "Step 5\nSet the torsion bars back to the height you marked.\n"
    "Step 6\nHave the front end aligned.\n"
    "### Post 22 by asker (2014-03-04)\nThanks, that helps.\n"
)


def test_step_lines_count_as_numbered_steps():
    assert numbered_steps(UCA_CHUNK) == 6
    assert numbered_steps("1. one\n2. two\n3. three\n") == 3
    assert numbered_steps("Step #1: do this\nStep #2: then that\n") == 2


def test_a_reply_that_numbers_its_steps_gets_them_from_a_post_scoped_call(cfg, conn):
    cfg.raw["extract"]["version"] = 2
    _thread(conn, "thenewx", "Upper control arm clunk", [UCA_CHUNK])
    procedure = {"category": "repair", "topic": "Control arms and bushings", "kind": "procedure", "posts": [21],
                 "summary": "Replacing the upper control arms.", "tools": ["Cutting wheel"]}
    story = {"category": "repair", "topic": "Control arms and bushings", "kind": "experience", "posts": [20],
             "summary": "An owner reports a clunk from the upper arms."}
    steps = ["Cut the seized cam bolts", "Release the upper ball joint", "Remove the arm and the line clips",
             "Install the new arm with anti-seize", "Reset the torsion bar height", "Get an alignment"]
    model = Recorder(facts=[procedure, story], steps=steps)
    assert extract_pending(cfg, conn, model, TopicIndex(cfg.topics), log=lambda *_: None) == 1
    stored = {f["kind"]: f for f in (json.loads(r[0]) for r in conn.execute("SELECT fact_json FROM facts"))}
    assert stored["procedure"]["steps"] == steps
    assert stored["experience"]["steps"] == []
    step_calls = [user for _, user, schema in model.calls if "steps" in schema.get("properties", {})
                  and "facts" not in schema.get("properties", {})]
    assert len(step_calls) == 1
    assert "Pop the upper ball joint" in step_calls[0] and "Mine clunks" not in step_calls[0]


def test_the_post_scoped_call_never_shortens_steps_or_creates_a_fact(cfg, conn):
    cfg.raw["extract"]["version"] = 2
    _thread(conn, "thenewx", "Upper control arm clunk", [UCA_CHUNK])
    procedure = {"category": "repair", "topic": "Control arms and bushings", "kind": "procedure", "posts": [21],
                 "summary": "Replacing the upper control arms.",
                 "steps": ["Cut the bolts", "Free the joint", "Remove the arm", "Fit the arm", "Reset height", "Align"]}
    model = Recorder(facts=[procedure], steps=["Cut the bolts", "Align"])
    extract_pending(cfg, conn, model, TopicIndex(cfg.topics), log=lambda *_: None)
    rows = [json.loads(r[0]) for r in conn.execute("SELECT fact_json FROM facts")]
    assert len(rows) == 1 and rows[0]["steps"] == procedure["steps"]


# --- literal DTCs and engine codes ----------------------------------------------------------------------------------

CODE_CHUNK = (
    "### Post 1 by owner (2012-01-01)\nMy VQ40DE threw P0420 after the cat was dented. Replacing the cat cleared it.\n"
    "### Post 2 by other (2012-01-02)\nCheck for an exhaust leak before buying a cat.\n"
)


def test_a_missing_literal_code_gets_one_targeted_retry_and_nothing_invented_is_promoted(cfg, conn):
    cfg.raw["extract"]["version"] = 2
    _thread(conn, "thenewx", "Catalyst code", [CODE_CHUNK])
    first = [{"category": "repair", "topic": "Control arms and bushings", "kind": "experience", "posts": [1],
              "summary": "An owner replaced a dented cat and the code cleared."}]
    retry = [{**first[0], "engines": ["VQ40DE"], "dtcs": [{"code": "P0420"}, {"code": "P0171"}]}]
    model = Recorder(facts=first, retry=retry)
    logs: list[str] = []
    extract_pending(cfg, conn, model, TopicIndex(cfg.topics), log=logs.append)
    extraction_calls = [user for _, user, schema in model.calls if "facts" in schema.get("properties", {})]
    assert len(extraction_calls) == 2 and "MISSED LITERALS" in extraction_calls[1]
    assert "P0420" in extraction_calls[1] and "VQ40DE" in extraction_calls[1]
    stored = [json.loads(r[0]) for r in conn.execute("SELECT fact_json FROM facts")]
    assert len(stored) == 1
    assert [d["code"] for d in stored[0]["dtcs"]] == ["P0420"]   # P0171 is in no post: never promoted
    assert stored[0]["engines"] == ["VQ40DE"]
    flagged = [r[0] for r in conn.execute("SELECT msg FROM log WHERE msg LIKE '%literal%'")]
    assert flagged and "P0420" in flagged[0]


def test_no_retry_when_every_literal_code_is_in_the_output(cfg, conn):
    cfg.raw["extract"]["version"] = 2
    _thread(conn, "thenewx", "Catalyst code", [CODE_CHUNK])
    facts = [{"category": "repair", "topic": "Control arms and bushings", "kind": "experience", "posts": [1],
              "summary": "An owner replaced a dented cat and the code cleared.", "engines": ["VQ40DE"],
              "dtcs": [{"code": "P0420"}]}]
    model = Recorder(facts=facts, retry=[])
    extract_pending(cfg, conn, model, TopicIndex(cfg.topics), log=lambda *_: None)
    assert sum("facts" in schema.get("properties", {}) for _, _, schema in model.calls) == 1


# --- guide fragments ------------------------------------------------------------------------------------------------

PART_ONE = (f"THREAD: Re-index the torsion bars\n{GUIDE_MARK}\n### Post 1 by writer (2009-05-01) (part 1 of 2)\n"
            "1. Park on level ground and measure the fender height.\n2. Mark each bar against its anchor.\n"
            "3. Loosen the adjuster bolt.\n4. Unload the bar with a puller.\n")
PART_TWO = (f"THREAD: Re-index the torsion bars (continued)\n{GUIDE_MARK}\n"
            "### Post 1 by writer (2009-05-01) (part 2 of 2)\n"
            "5. Slide the bar forward out of the anchor.\n6. Turn the anchor one spline.\n"
            "7. Refit the bar and load it with the puller.\n8. Measure the fender height again.\n")


def _guide_facts(conn, part_two_steps):
    tid, (c1, c2) = _thread(conn, "xterranation-gen1", "Re-index the torsion bars", [PART_ONE, PART_TWO])
    base = {"category": "repair", "topic": "Torsion bars and front ride height", "title": "Re-index torsion bars"}
    rows = [(c1, {**base, "summary": "First half of re-indexing the torsion bars.",
                  "steps": ["Park level and measure the fender", "Mark the bar and anchor", "Loosen the adjuster",
                            "Unload the bar"]}),
            (c2, {**base, "summary": "Second half of re-indexing the torsion bars.", "steps": part_two_steps})]
    for cid, fact in reversed(rows):   # stored in reverse, so part order cannot come from fact ids
        conn.execute("INSERT INTO facts(thread_id, chunk_id, fact_json, grounding_json, created_at) "
                     "VALUES(?, ?, ?, '{}', '2026-01-01')", (tid, cid, Fact.model_validate(fact).model_dump_json()))
    conn.commit()
    return tid


def _procedures(cfg):
    path = cfg.data_dir / "model" / "first-gen" / "repair" / "torsion-bars.json"
    if not path.exists():
        path = next((cfg.data_dir / "model" / "first-gen").rglob("*torsion*.json"))
    return path, json.loads(path.read_text(encoding="utf-8"))


def test_guide_fragments_publish_in_part_order_and_labelled(cfg, conn):
    _guide_facts(conn, ["Slide the bar out", "Turn the anchor one spline", "Refit and load the bar",
                        "Measure the fender again"])
    verify_pending(cfg, conn, FakeVerifier(cfg), log=lambda *_: None)
    export_all(cfg, conn, TopicIndex(cfg.topics))
    _, model = _procedures(cfg)
    procs = model["procedures"]
    assert [p["guide_part"] for p in procs] == [[1, 2], [2, 2]]
    assert procs[0]["steps"][0].startswith("Park level") and not any(p["partial"] for p in procs)
    page = (cfg.wiki_dir / "first-gen" / "repair" / "torsion-bars.md")
    text = page.read_text(encoding="utf-8") if page.exists() else ""
    assert "guide part 2 of 2" in text.lower()
    assert not check_wiki(cfg, conn)


def test_a_guide_whose_fragments_fall_short_of_its_numbering_is_marked_partial(cfg, conn):
    _guide_facts(conn, ["Slide the bar out", "Measure the fender again"])   # 6 published steps, the guide numbers 8
    verify_pending(cfg, conn, FakeVerifier(cfg), log=lambda *_: None)
    export_all(cfg, conn, TopicIndex(cfg.topics))
    path, model = _procedures(cfg)
    assert all(p["partial"] and p["guide_short"] for p in model["procedures"])
    assert not check_wiki(cfg, conn)
    for p in model["procedures"]:
        p["partial"] = False
    path.write_text(json.dumps(model), encoding="utf-8")
    assert any("short of its guide" in v for v in check_wiki(cfg, conn))


# --- labelled evidence ----------------------------------------------------------------------------------------------

def test_the_verifier_request_carries_the_post_headers(cfg, conn):
    cfg.raw["extract"]["version"] = 2
    tid, (cid,) = _thread(conn, "thenewx", "Upper control arm clunk", [UCA_CHUNK])
    fact = _fact(posts=[21], summary="Replacing the upper control arms.", extraction_version=2)
    conn.execute("INSERT INTO facts(thread_id, chunk_id, fact_json, grounding_json, created_at) "
                 "VALUES(?, ?, ?, '{}', '2026-01-01')", (tid, cid, fact.model_dump_json()))
    conn.commit()
    verifier = FakeVerifier(cfg)
    seen: list[str] = []
    original = verifier.chat_json

    def spy(system, user, schema=None):
        seen.append(user)
        return original(system, user, schema)

    verifier.chat_json = spy
    verify_pending(cfg, conn, verifier, log=lambda *_: None)
    assert seen and all("### Post 21 by helper" in user for user in seen)
    assert all("Mine clunks" not in user for user in seen)

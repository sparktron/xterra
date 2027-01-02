from __future__ import annotations

import json

from xw.db import now
from xw.export import build_pages, export_all, load_rows, route_rows
from xw.extract import extract_pending
from xw.qa import check_wiki
from xw.schemas import extraction_schema
from xw.topics import TopicIndex
from xw.verify import claims_for_fact


def test_v2_uses_cited_post_body_and_queues_unknown_topic(cfg, conn):
    cfg.raw["extract"]["version"] = 2
    topics = TopicIndex(cfg.topics)
    topic = topics.topics_for("second-gen")[0]
    topic_schema = extraction_schema(2)["properties"]["facts"]["items"]
    assert "title" not in topic_schema["properties"]
    assert {"topic", "kind", "posts"} <= set(topic_schema["required"])

    tid = conn.execute(
        "INSERT INTO threads(source_id, url, title) VALUES(?, ?, ?)",
        ("thenewx", "https://example.invalid/thread", "Cold start"),
    ).lastrowid
    conn.execute(
        "INSERT INTO chunks(thread_id, idx, text) VALUES(?, 0, ?)",
        (tid, "### Post 1 by P0999 (2012-01-01)\n"
              "In cold weather, my VQ40DE showed P0420. The sensor swap worked for two months.\n"
              "### Post 2 by someone (2013-01-01)\nMy QR25DE showed P0430 after towing."),
    )
    conn.commit()
    matched = {
        "category": topic.category, "topic": topic.title, "kind": "experience", "posts": [1],
        "summary": "An owner replaced a sensor after a cold-weather fault.",
        "conditions": ["cold weather", "after towing", " "], "engines": ["VQ40DE", "QR25DE"],
        "dtcs": [{"code": "P0420", "tests": ["", "Read the codes"]}, {"code": "P0430"}, {"code": "P0999"}],
        "steps": ["Replace the sensor"], "outcome": {"status": "worked", "duration": "two months"},
    }

    class Model:
        def chat_json(self, system, user, schema):
            return {"facts": [matched, {**matched, "topic": "unlisted new page", "posts": [99]}]}

    assert extract_pending(cfg, conn, Model(), topics) == 1
    stored = [json.loads(row["fact_json"]) for row in conn.execute("SELECT fact_json FROM facts ORDER BY id")]
    assert stored[0]["conditions"] == ["cold weather"]
    assert stored[0]["engines"] == ["VQ40DE"]
    assert [dtc["code"] for dtc in stored[0]["dtcs"]] == ["P0420"]
    assert stored[0]["dtcs"][0]["tests"] == ["Read the codes"]
    assert stored[0]["steps"] == []
    assert stored[1]["posts"] == [99]   # kept: an invalid citation withholds the fact (evidence.select), never silently cleared
    routed, unmatched = route_rows(cfg, load_rows(conn))
    assert len(unmatched) == 1 and "closed job list" in unmatched[0][1]
    assert set(build_pages(routed["second-gen"], topics)) == {(topic.category, topic.slug)}
    assert {"kind", "condition:0", "outcome", "posts", "dtc:0", "applies"} <= set(
        dict(claims_for_fact(routed["second-gen"][0].fact))
    )
    fact_id = routed["second-gen"][0].id
    conn.executemany(
        "INSERT INTO verdicts(fact_id, claim_key, by, verdict, created_at) VALUES(?, ?, 'local', 'supported', ?)",
        [(fact_id, key, now()) for key in ("summary", "kind", "posts", "condition:0", "outcome")],
    )
    from xw.identity import bind
    bind(conn, fact_id, "local", ("summary", "kind", "posts", "condition:0", "outcome"))
    conn.commit()
    export_all(cfg, conn, topics)
    page = cfg.wiki_dir / "second-gen" / topic.category / f"{topic.slug}.md"
    published = page.read_text()
    assert "Forum post #1" in published and "Worked (two months)" in published
    assert not check_wiki(cfg, conn)
    page.write_text(published.replace("Forum post #1", "Forum post #2"))
    assert check_wiki(cfg, conn)


def test_v2_drops_spec_records_without_values_and_repeated_records(cfg, conn):
    cfg.raw["extract"]["version"] = 2
    topics = TopicIndex(cfg.topics)
    topic = topics.topics_for("second-gen")[0]
    tid = conn.execute(
        "INSERT INTO threads(source_id, url, title) VALUES(?, ?, ?)",
        ("thenewx", "https://example.invalid/thread", "P0057"),
    ).lastrowid
    conn.execute(
        "INSERT INTO chunks(thread_id, idx, text) VALUES(?, 0, ?)",
        (tid, "### Post 1 by someone (2012-01-01)\nHarness reads 12.4 volts. I swapped the sensor and it worked.\n"
              "### Post 2 by other (2012-01-02)\nCheck the fuse first."),
    )
    conn.commit()
    base = {"category": topic.category, "topic": topic.title, "posts": [1]}
    hollow = {**base, "kind": "spec", "summary": "Values measured during the diagnosis."}
    real = {**base, "kind": "spec", "summary": "Harness voltage.", "specs": [{"item": "harness", "value": "12.4", "unit": "V"}]}
    spec_with_tip = {**base, "kind": "spec", "summary": "Fuse advice.", "tips": ["Check the fuse first"], "posts": [2]}
    story = {**base, "kind": "experience", "summary": "An owner swapped the sensor and it worked.",
             "outcome": {"status": "worked"}}
    reworded = {**story, "summary": "An owner swapped the sensor, and it worked."}
    other_opinion = {**base, "kind": "opinion", "summary": "Check the fuse before anything else.", "posts": [2]}

    class Model:
        def chat_json(self, system, user, schema):
            return {"facts": [hollow, {**hollow, "summary": "Readings recorded."}, real, spec_with_tip, story, reworded,
                              other_opinion]}

    logs = []
    assert extract_pending(cfg, conn, Model(), topics, log=logs.append) == 1
    stored = [json.loads(row["fact_json"]) for row in conn.execute("SELECT fact_json FROM facts ORDER BY id")]
    assert [f["summary"] for f in stored] == [real["summary"], spec_with_tip["summary"], story["summary"],
                                             other_opinion["summary"]]
    assert "3 empty or repeated record(s) dropped" in logs[-1]


def test_a_repeat_with_a_different_number_or_more_content_is_kept():
    from xw.extract import is_repeat
    from xw.schemas import Fact

    a = Fact(category="repair", topic="t", kind="experience", posts=[1], summary="Torque the bolt to 80 ft-lb.")
    assert is_repeat(Fact(**{**a.model_dump(), "summary": "Torque the bolt to 80 ft-lb!"}), [a])
    assert not is_repeat(Fact(**{**a.model_dump(), "summary": "Torque the bolt to 90 ft-lb."}), [a])
    assert not is_repeat(Fact(**{**a.model_dump(), "tips": ["Use a new bolt"]}), [a])
    assert not is_repeat(Fact(**{**a.model_dump(), "posts": [2]}), [a])


def test_v2_files_a_record_after_describing_it_and_only_under_a_listed_title(cfg):
    topics = TopicIndex({
        "first-gen": {"categories": {"repair": {"title": "Repair", "topics": [{"slug": "timing", "title": "Timing belt"}]}}},
        "second-gen": {"categories": {"repair": {"title": "Repair", "topics": [
            {"slug": "arms", "title": "Control arms", "aliases": ["upper control arm"], "covers": ["wheel alignment"]},
            {"slug": "starter", "title": "Starter"}]}}},
    })
    item = extraction_schema(2, topics.titles("second-gen"))["properties"]["facts"]["items"]
    # a constrained server writes the required fields first, in schema order: describe the record, then choose its page
    order = [name for name in item["properties"] if name in item["required"]]
    assert order[:5] == ["posts", "kind", "summary", "topic", "category"] and item["required"][:5] == order[:5]
    assert item["properties"]["topic"]["enum"] == ["Control arms", "Starter", "none of these"]
    assert "enum" not in extraction_schema(1)["properties"]["facts"]["items"]["properties"]["topic"]

    hinted = topics.titles_for_prompt("second-gen", hints=True)
    assert hinted == "- [repair] Control arms — covers: upper control arm; wheel alignment\n- [repair] Starter"
    assert topics.titles_for_prompt("second-gen") == "- [repair] Control arms\n- [repair] Starter"   # v1 is unchanged
    assert topics.resolve("wheel alignment", "repair").title != "Control arms"                       # so is its matching


def test_only_the_v2_prompt_carries_the_scope_hints(cfg):
    from xw.extract import build_system_prompt
    topics = TopicIndex(cfg.topics)
    assert " — covers: " not in build_system_prompt(cfg, topics)
    cfg.raw["extract"]["version"] = 2
    assert " — covers: " in build_system_prompt(cfg, topics)

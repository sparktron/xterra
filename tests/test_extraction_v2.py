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
    assert stored[1]["posts"] == []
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
    conn.commit()
    export_all(cfg, conn, topics)
    page = cfg.wiki_dir / "second-gen" / topic.category / f"{topic.slug}.md"
    published = page.read_text()
    assert "Forum post #1" in published and "Worked (two months)" in published
    assert not check_wiki(cfg, conn)
    page.write_text(published.replace("Forum post #1", "Forum post #2"))
    assert check_wiki(cfg, conn)

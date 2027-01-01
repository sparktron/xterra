"""Rendered report citations use the evidence from each respondent."""
import json

import pytest

from xw.db import now
from xw.export import export_all
from xw.identity import bind
from xw.qa import check_wiki
from xw.schemas import Fact
from xw.topics import TopicIndex
from xw.verify import claims_for_fact


THREAD = "https://www.thenewx.org/threads/cooler.10/"
REPORTS = (
    (2, "washer", "2012-04-07", "A separate cooler fixed the shifting problem.", "worked"),
    (3, "wrench", "2013-06-09", "A separate cooler left the shifting problem unchanged.", "failed"),
)


def _thread(conn, links, *, revision_matches=True, unsupported_post=None):
    tid = conn.execute(
        "INSERT INTO threads(source_id, url, title, author, posted) VALUES('thenewx', ?, 'Cooler thread', 'opener', '2010-01-02')",
        (THREAD,),
    ).lastrowid

    def revision(key):
        return conn.execute(
            "INSERT INTO thread_revisions(thread_id, content_hash, origin, pages, complete, created_at) "
            "VALUES(?, ?, 'file', 1, 1, ?)", (tid, key, now()),
        ).lastrowid

    stored_revision = revision("latest")
    chunk_revision = stored_revision if revision_matches else revision("extracted")
    conn.execute("UPDATE threads SET revision_id=? WHERE id=?", (stored_revision, tid))
    chunk = "\n\n".join(f"### Post {n} by {author} ({date})\n{text}" for n, author, date, text, _ in REPORTS)
    cid = conn.execute(
        "INSERT INTO chunks(thread_id, idx, text, revision_id) VALUES(?, 0, ?, ?)", (tid, chunk, chunk_revision),
    ).lastrowid
    for (n, author, date, text, outcome), link in zip(REPORTS, links):
        conn.execute(
            "INSERT INTO posts(revision_id, ordinal, author, posted, permalink, body_hash, text) VALUES(?,?,?,?,?,'',?)",
            (stored_revision, n, author, date, link, text),
        )
        fact = Fact(category="diagnostics", topic="SMOD radiator transmission cooler failure",
                    summary=text, kind="experience", extraction_version=2, posts=[n], outcome={"status": outcome})
        fid = conn.execute(
            "INSERT INTO facts(thread_id, chunk_id, fact_json, grounding_json, created_at) VALUES(?,?,?,'{}',?)",
            (tid, cid, fact.model_dump_json(), now()),
        ).lastrowid
        keys = [key for key, _ in claims_for_fact(fact)]
        conn.executemany(
            "INSERT INTO verdicts(fact_id, claim_key, by, verdict, created_at) VALUES(?,?,'local',?,?)",
            [(fid, key, "unsupported" if n == unsupported_post and key == "posts" else "supported", now()) for key in keys],
        )
        bind(conn, fid, "local", keys)
    conn.commit()
    return f"t{tid}"


def _export(cfg, conn, layout):
    cfg.raw["export"]["layout"] = layout
    export_all(cfg, conn, TopicIndex(cfg.topics))
    rel = "second-gen/diagnostics/smod"
    page = (cfg.wiki_dir / f"{rel}.md").read_text(encoding="utf-8")
    model = json.loads((cfg.data_dir / "model" / f"{rel}.json").read_text(encoding="utf-8"))
    assert not check_wiki(cfg, conn)
    return page, model


@pytest.mark.parametrize("layout", ["jobs", "legacy"])
def test_same_thread_dissent_keeps_each_respondents_post_date_and_permalink(cfg, conn, layout):
    links = [f"{THREAD}post-102", "https://www.thenewx.org/posts/103/"]
    sid = _thread(conn, links)
    page, model = _export(cfg, conn, layout)

    body, sources = page.split("## Source attributions")
    assert f"[{sid}]" in body
    assert model["metadata"]["sources"] == [sid]
    assert [(source["sid"], source["url"]) for source in model["sources"]] == [(sid, THREAD)]
    for (n, author, date, text, _), link in zip(REPORTS, links):
        assert any(text in line and f"[#{n}]({link})" in line and f"[{sid}]" in line for line in body.splitlines())
        assert any(author in line and date in line and link in line for line in sources.splitlines())
    assert "2010-01-02" not in sources


@pytest.mark.parametrize(("revision_matches", "link"), [
    (False, f"{THREAD}post-102"),
    (True, "https://other.invalid/posts/102/"),
    (True, "javascript:alert(1)"),
])
def test_unusable_permalink_leaves_a_plain_post_citation(cfg, conn, revision_matches, link):
    _thread(conn, [link, ""], revision_matches=revision_matches)
    page, _ = _export(cfg, conn, "jobs")
    assert link not in page
    assert "post #2" in page
    assert "washer" in page and "2012-04-07" in page


def test_unsupported_post_claim_does_not_display_its_post_citation(cfg, conn):
    link = f"{THREAD}post-102"
    _thread(conn, [link, ""], unsupported_post=2)
    page, _ = _export(cfg, conn, "jobs")
    assert REPORTS[0][3] in page
    assert link not in page and "post #2" not in page


def test_post_link_requires_the_stored_author_and_date_to_match_the_evidence(cfg, conn):
    links = [f"{THREAD}post-102", f"{THREAD}post-103"]
    _thread(conn, links)
    conn.execute("UPDATE posts SET author='different', posted='2009-01-01' WHERE ordinal=2")
    conn.commit()
    page, _ = _export(cfg, conn, "jobs")
    assert links[0] not in page and "post #2" in page
    assert links[1] in page
    assert "washer, 2012-04-07" in page

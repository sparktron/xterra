"""Task 12: one evidence selector, citation states, speaker boundaries and outcome binding."""
from __future__ import annotations

import json
from pathlib import Path

from xw.db import now
from xw.evidence import ABSENT, AMBIGUOUS, CITED, INVALID, select
from xw.identity import bind
from xw.topics import TopicIndex
from xw.verify import claims_for_fact

CHUNK = ("THREAD: O2 spacers\n\n"
         "### Post 1 by opener (2021-12-09)\nMy 2010 Xterra failed emissions with P0420.\n\n"
         "### Post 2 (2021-12-09)\nAnonymous: I would replace the cat outright.\n\n"
         "### Post 3 by helper (2021-12-10)\nI fitted an O2 spacer on mine and the code never came back.\n")


def test_the_selector_tells_absent_invalid_and_ambiguous_citations_apart():
    absent = select(CHUNK, [])
    assert absent.status == ABSENT and absent.source == CHUNK and not absent.attributed
    cited = select(CHUNK, [3])
    assert cited.status == CITED and cited.attributed and cited.author == "helper"
    assert "O2 spacer" in cited.source and "P0420" not in cited.source and "### Post" not in cited.source
    assert cited.labelled.startswith("### Post 3 by helper (2021-12-10)\n")       # the judge sees who said it
    for posts, why in (([7], "post 7"), ([3, 7], "post 7")):
        bad = select(CHUNK, posts)
        assert bad.status == INVALID and why in bad.why and bad.source == CHUNK and bad.author == ""
    empty = select(CHUNK + "### Post 4 by quiet (2021-12-11)\n\n", [4])
    assert empty.status == INVALID and "no text" in empty.why
    twice = CHUNK + "### Post 3 by someone-else (2021-12-12)\nA different post that reuses the number.\n"
    assert select(twice, [3]).status == AMBIGUOUS and select(twice, [3]).author == ""


def test_an_anonymous_post_is_a_speaker_boundary_and_its_author_is_unknown():
    first = select(CHUNK, [1])
    assert "replace the cat" not in first.source and first.author == "opener"
    anonymous = select(CHUNK, [2])
    assert anonymous.status == CITED and anonymous.source == "Anonymous: I would replace the cat outright."
    assert anonymous.author == "" and anonymous.authors == ()
    assert select(CHUNK, [2, 3]).author == ""            # two speakers are not one report
    assert select(CHUNK, [1, 3]).authors == ("helper", "opener")
    # An anonymous opening post is the thread's opener; no headers at all is a document by the thread's author.
    assert select("### Post 1 (2020-01-01)\nText.", [1], thread_author="op").author == "op"
    assert select("Manual text, no posts.", [], thread_author="Nissan").author == "Nissan"
    assert select(CHUNK, [], thread_author="opener").author == ""   # a many-speaker chunk has no one author


def test_the_parts_of_one_split_post_are_one_post():
    text = ("### Post 1 by op (2020-01-01)\nIntro.\n\n### Post 2 by guide (2020-01-02) (part 1 of 2)\nFirst half.\n\n"
            "### Post 2 by guide (2020-01-02) (part 2 of 2)\nSecond half.\n")
    ev = select(text, [2])
    assert ev.status == CITED and ev.source == "First half.\n\nSecond half." and ev.author == "guide"


def test_no_stage_selects_evidence_on_its_own():
    src = Path(__file__).resolve().parents[1] / "src" / "xw"
    for path in src.glob("*.py"):
        if path.name in ("evidence.py", "crawl.py"):
            continue
        text = path.read_text()
        assert "post_bodies" not in text, path.name
        assert "_NUMBERED_POST" not in text, path.name


# ---- pipeline level ---------------------------------------------------------------------------------------------

def _thread(conn, author: str, text: str, url: str) -> tuple[int, int]:
    tid = conn.execute("INSERT INTO threads(source_id, url, title, author) VALUES('thenewx', ?, 'O2 spacers', ?)",
                       (url, author)).lastrowid
    cid = conn.execute("INSERT INTO chunks(thread_id, idx, text) VALUES(?, 0, ?)", (tid, text)).lastrowid
    return tid, cid


def _fact(conn, tid: int, cid: int, fact: dict, verdicts: dict[str, str] | None = None) -> int:
    fid = conn.execute("INSERT INTO facts(thread_id, chunk_id, fact_json, grounding_json, created_at) VALUES(?,?,?,?,?)",
                       (tid, cid, json.dumps(fact), "{}", now())).lastrowid
    from xw.schemas import Fact
    keys = [k for k, _ in claims_for_fact(Fact.model_validate(fact))]
    verdicts = verdicts or {}
    conn.executemany("INSERT INTO verdicts(fact_id, claim_key, by, verdict, created_at) VALUES(?, ?, 'local', ?, ?)",
                     [(fid, k, verdicts.get(k, "supported"), now()) for k in keys])
    bind(conn, fid, "local", keys)
    conn.commit()
    return fid


def _v2(cfg, posts, **extra) -> dict:
    topic = TopicIndex(cfg.topics).topics_for("second-gen")[0]
    return {"category": topic.category, "topic": topic.title, "title": topic.title, "extraction_version": 2,
            "kind": "experience", "posts": posts, **extra}


def _page(cfg) -> str:
    topic = TopicIndex(cfg.topics).topics_for("second-gen")[0]
    return (cfg.wiki_dir / "second-gen" / topic.category / f"{topic.slug}.md").read_text()


def test_an_outcome_publishes_only_beside_its_action_and_supporting_posts(cfg, conn):
    """The three orphan outcomes (3576, 3619, 3660): the outcome was supported, the summary, kind and posts were not.
    An outcome without its action and posts tells a reader nothing true."""
    from xw.export import export_all
    from xw.qa import check_wiki
    tid, cid = _thread(conn, "opener", CHUNK, "https://example.invalid/t/1")
    story = _v2(cfg, [3], summary="An owner fitted an O2 spacer and the code stayed away.", outcome={"status": "worked"})
    orphan = _fact(conn, tid, cid, story, {"summary": "unsupported", "kind": "unsupported", "posts": "unsupported"})
    export_all(cfg, conn, TopicIndex(cfg.topics))
    assert "Reported outcome" not in _page(cfg) and not check_wiki(cfg, conn)
    conn.execute("DELETE FROM verdicts WHERE fact_id=?", (orphan,))
    conn.execute("DELETE FROM verdict_identity WHERE fact_id=?", (orphan,))
    conn.commit()
    _fact(conn, tid, cid, story)
    export_all(cfg, conn, TopicIndex(cfg.topics))
    page = _page(cfg)
    assert "Reported outcome: Worked, for: An owner fitted an O2 spacer and the code stayed away. (post #3)" in page
    assert not check_wiki(cfg, conn)


def test_an_outcome_is_not_bound_to_an_action_with_a_unit_the_cited_post_never_states(cfg, conn):
    """Task 18 baseline: the summary said 1.5" where the post said "1.5 spacers"; export bound the outcome, qa refused."""
    from xw.export import export_all
    from xw.qa import check_wiki
    text = "### Post 1 by opener (2020-01-01)\nI put 1.5 spacers on the front and the rubbing stopped.\n"
    for n, size in ((1, '1.5"'), (2, "1.5")):
        tid, cid = _thread(conn, "opener", text, f"https://example.invalid/t/{n}")
        _fact(conn, tid, cid, _v2(cfg, [1], summary=f"An owner cured tire contact with {size} spacers.", outcome={"status": "worked"}))
        export_all(cfg, conn, TopicIndex(cfg.topics))
        assert not check_wiki(cfg, conn)
        assert ("Reported outcome" in _page(cfg)) == (size == "1.5")


def test_an_invalid_or_ambiguous_citation_withholds_the_fact_and_is_never_queued(cfg, conn):
    """Its evidence is unknown: the old code cleared the citation and judged the claims against the whole chunk,
    so a fact could publish on another speaker's words. Now nothing from it publishes, even with every verdict
    supported, and no reviewer is asked to rescue it."""
    from xw.export import export_all, load_rows
    from xw.qa import check_wiki
    from xw.review import build_queue
    twice = CHUNK + "### Post 3 by someone-else (2021-12-12)\nA different post that reuses the number.\n"
    tid, cid = _thread(conn, "opener", CHUNK, "https://example.invalid/t/1")
    tid2, cid2 = _thread(conn, "opener", twice, "https://example.invalid/t/2")
    bad = _fact(conn, tid, cid, _v2(cfg, [9], summary="An owner fitted an oxygen spacer.", outcome={"status": "worked"}))
    unsure = _fact(conn, tid2, cid2, _v2(cfg, [3], summary="An owner fitted an oxygen spacer once.", outcome={"status": "worked"}))
    rows = {r.id: r for r in load_rows(conn)}
    assert (rows[bad].citation, rows[unsure].citation) == (INVALID, AMBIGUOUS)
    assert rows[bad].author == rows[unsure].author == ""          # not the thread's opener
    conn.execute("INSERT INTO verdicts(fact_id, claim_key, by, verdict, created_at) VALUES(?, 'summary', 'human', 'approve', ?)",
                 (bad, now()))
    conn.commit()
    export_all(cfg, conn, TopicIndex(cfg.topics))
    page = _page(cfg) if (cfg.wiki_dir / "second-gen").exists() else ""
    assert "oxygen spacer" not in page and "Reported outcome" not in page
    assert not check_wiki(cfg, conn)
    assert not [i for i in build_queue(cfg, conn, TopicIndex(cfg.topics)) if i["id"].startswith((f"f{bad}:", f"f{unsure}:"))]


def test_a_reply_is_credited_to_its_writer_and_one_respondent_in_two_threads_is_not_consensus(cfg, conn):
    from xw.export import export_all, load_rows
    replies = {}
    for n, opener in enumerate(("alice", "bob")):
        text = (f"### Post 1 by {opener} (2012-01-0{n + 1})\nWhat torque for the 2008 lower arm pivot bolt?\n\n"
                "### Post 2 by carol (2012-02-01)\nTorque the inner pivot bolt to 83 ft-lb on the lower arm.\n")
        tid, cid = _thread(conn, opener, text, f"https://example.invalid/t/{n}")
        spec = {"item": "inner pivot bolt", "value": "83", "unit": "ft-lb",
                "evidence": "Torque the inner pivot bolt to 83 ft-lb"}
        replies[opener] = _fact(conn, tid, cid, _v2(cfg, [2], kind="spec", summary="Pivot bolt torque.", specs=[spec]))
    rows = {r.id: r for r in load_rows(conn)}
    assert {rows[f].author for f in replies.values()} == {"carol"}     # not the openers alice and bob
    export_all(cfg, conn, TopicIndex(cfg.topics))
    page = _page(cfg)
    assert "83 ft-lb" in page and "confidence: community-consensus" not in page
    assert "[Unverified] not independently corroborated" in page


def test_the_verifier_reads_the_cited_posts_with_their_speakers(cfg, conn):
    from xw.verify import verify_pending
    tid, cid = _thread(conn, "opener", CHUNK, "https://example.invalid/t/1")
    _fact(conn, tid, cid, _v2(cfg, [3], summary="An owner fitted an O2 spacer."), {})
    conn.execute("DELETE FROM verdicts")
    conn.execute("DELETE FROM verdict_identity")
    bad = _fact(conn, tid, cid, _v2(cfg, [8], summary="An owner fitted an O2 spacer and it held."), {})
    conn.execute("DELETE FROM verdicts")
    conn.execute("DELETE FROM verdict_identity")
    conn.commit()
    seen = []

    class Judge:
        def chat_json(self, system, user, schema=None):
            seen.append(user.split("SOURCE TEXT:\n", 1)[1].split("\n\nCLAIMS:\n", 1)[0])
            import re
            return {"verdicts": [{"id": int(i), "verdict": "unsupported" if re.search(r"\d", c) else "supported"}
                                 for i, c in re.findall(r"^(\d+)\. (.*)$", user, re.M)]}

    verify_pending(cfg, conn, Judge(), log=lambda m: None)
    assert any(s.startswith("### Post 3 by helper") and "P0420" not in s for s in seen)
    assert conn.execute("SELECT verdict FROM verdicts WHERE fact_id=? AND claim_key='posts'", (bad,)).fetchone()[0] \
        == "unsupported"


def test_a_correction_is_checked_against_the_cited_posts_only(cfg, conn):
    from xw import corrections
    from xw.schemas import Fact
    fact = Fact.model_validate(_v2(cfg, [3], summary="An owner fitted a spacer."))
    table = {(1, "summary", corrections.claim_hash("An owner fitted a spacer.")):
             ("An owner with a 2010 truck fitted a spacer.", "claude")}   # 2010 is only in post 1
    out, done = corrections.apply(fact, 1, CHUNK, table)
    assert not done and out.summary == "An owner fitted a spacer."


def test_qa_refuses_an_outcome_note_whose_citation_is_not_valid(cfg, conn):
    from xw.qa import check_model_values
    tid, cid = _thread(conn, "opener", CHUNK, "https://example.invalid/t/1")
    fid = _fact(conn, tid, cid, _v2(cfg, [9], summary="An owner fitted an O2 spacer.", outcome={"status": "worked"}))
    model = dict(specifications=[], unconfirmed_values=[], diagrams=[], lists={}, parts=[], procedures=[],
                 field_notes=[dict(fact_id=fid, sid=f"t{tid}", key="outcome", value="Worked",
                                   action="An owner fitted an O2 spacer.", posts=[9])])
    assert any("outcome" in e for e in check_model_values(model, conn, Path("test.json")))

"""The loss report names the first stage that lost a record, and flags what was published wrongly."""
import pytest

from scripts.score_stages import said, score
from tests.test_job_pages import _fact, _post, _v2
from xw.export import export_all
from xw.topics import TopicIndex

SMOD = "second-gen/smod"


def _run(cfg, conn, cases):
    """cases: [(body, fact or None, verdicts, reference)]; the chunk id is filled in."""
    cfg.raw["export"]["layout"] = "jobs"
    reference = []
    for body, fact, verdicts, ref in cases:
        fid = _fact(conn, "opener", _post("opener", body), fact or _v2(), verdicts)
        cid = conn.execute("SELECT chunk_id FROM facts WHERE id=?", (fid,)).fetchone()[0]
        if fact is None:
            conn.execute("DELETE FROM facts WHERE id=?", (fid,))
        reference.append({"chunk": cid, "relevant": True, "items": [], **ref})
    conn.commit()
    export_all(cfg, conn, TopicIndex(cfg.topics))
    return score(cfg, conn, reference)


def _item(name, *terms, **extra):
    return {"id": name, "posts": [1], "jobs": [SMOD], "terms": list(terms), **extra}


def test_each_loss_is_charged_to_the_first_stage_that_lost_it(cfg, conn):
    body = "The cooler leaked into the gearbox, so an external cooler went in."
    fact = _v2(summary="An owner fitted an external cooler after a leak.")
    result = _run(cfg, conn, [
        (body, fact, {}, {"items": [_item("kept", "external cooler")]}),
        (body, None, {}, {"items": [_item("missed", "external cooler")]}),
        (body, {**fact, "posts": [1]}, {}, {"items": [_item("owner", "external cooler", posts=[2])]}),
        (body, {**fact, "topic": "No such job"}, {}, {"items": [_item("unfiled", "external cooler")]}),
        (body, fact, {"summary": "unsupported", "job": "unsupported", "kind": "unsupported", "posts": "unsupported"},
         {"items": [_item("rejected", "external cooler")]}),
        (body, _v2(summary="A leak was seen.", tips=["Fit an external cooler."]), {"tip:0": "unsupported"},
         {"items": [_item("unverified", "external cooler")]}),
    ])
    counts = result["counts"]["second-gen"]
    assert (counts["items"], counts["extracted"], counts["routed"], counts["verified"], counts["published"]) == (6, 4, 2, 1, 1)
    assert {x["item"]: x["stage"] for x in result["lost"]} == {
        "missed": "extracted", "owner": "extracted", "unfiled": "routed", "rejected": "routed", "unverified": "verified"}
    assert next(x for x in result["lost"] if x["item"] == "owner")["why"] == ["stated only under posts [1]"]


def test_wrong_jobs_outcomes_codes_and_irrelevant_chunks_are_listed(cfg, conn):
    fact = _v2(summary="An owner fitted an external cooler after P0744.", outcome={"status": "worked"},
               dtcs=[{"code": "P0744", "description": "Lock-up clutch"}])
    result = _run(cfg, conn, [
        ("An external cooler went in after P0744.", fact, {}, {"codes": ["P0744", "P0420"], "items": [
            _item("a", "external cooler", outcome="unknown", jobs=["second-gen/cooling-upgrades"])]}),
        ("An external cooler is for sale.", _v2(summary="An external cooler is for sale."), {}, {"relevant": False}),
    ])
    counts = result["counts"]["second-gen"]
    assert (counts["codes"], counts["codes extracted as records"], counts["codes published"]) == (2, 1, 1)
    assert counts["records assigned"] == 2 and not counts["records assigned to a right job"]
    assert counts["irrelevant chunks that published"] == 1
    assert sorted(x["risk"] for x in result["wrong"]) == ["irrelevant", "job", "job", "outcome"]


def test_a_record_holding_no_listed_item_is_right_under_any_job_the_answer_names(cfg, conn):
    fact = _v2(summary="An owner bled the cooler lines.")
    cases = [("An owner bled the cooler lines.", fact, {}, {"items": [_item("x", "radiator", jobs=["second-gen/sensors"])], "jobs": jobs})
             for jobs in ([SMOD], [])]
    result = _run(cfg, conn, cases)
    assert result["counts"]["second-gen"]["records assigned to a right job"] == 1
    assert [x["expected"] for x in result["wrong"]] == [["second-gen/sensors"]]


def test_an_item_that_should_be_left_out_is_scored_apart_from_recall(cfg, conn):
    fact = _v2(summary="A rumor about an external cooler.")
    result = _run(cfg, conn, [("A rumor about an external cooler.", f, {}, {"items": [_item("x", "rumor", jobs=[])]})
                              for f in (fact, {**fact, "topic": "No such job"})])
    counts = result["counts"]["second-gen"]
    assert (counts["abstain items"], counts["abstain items kept off every page"], counts["items"]) == (2, 1, 0)


def test_only_what_a_page_credits_to_the_source_counts_as_published():
    model = {"lists": {"tip": [["Mine.", ["t1"], False], ["Theirs.", ["t2"], False]]}, "withheld": [{"source_id": "t1", "why": "secret"}],
             "sources": [{"sid": "t1", "thread_title": "title"}], "specifications": [{"item": "Gap", "sids": ["t1", "t2"], "manual": ["book"]}]}
    text = said(model, "t1")
    assert "Mine." in text and "Gap" in text and not any(w in text for w in ("Theirs", "secret", "title", "book"))


def test_two_reference_chunks_of_one_thread_are_refused(cfg, conn):
    with pytest.raises(SystemExit, match="share a thread"):
        _fact(conn, "opener", _post("opener", "text"), _v2())
        score(cfg, conn, [{"chunk": 1, "relevant": True, "items": []}] * 2)

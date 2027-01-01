"""Task 13: a review verdict is bound to its batch, its claim and its evidence, and a person's answer is one durable
decision however it arrives (xw triage or `review-apply --by human`)."""
from __future__ import annotations

import hashlib
import json

from test_pipeline import (FakeVerifier, _human, _triage_setup, add_notes, arm_fact, export, extract_and_verify, NOTE_A,
                           page_text)
from xw.review import apply_reviews, export_review
from xw.topics import TopicIndex


def _queue_summary(cfg, conn, tmp_path):
    _triage_setup(cfg, conn, tmp_path)
    conn.execute("UPDATE verdicts SET verdict='partial' WHERE claim_key='summary'")   # queue the summary for review
    conn.commit()
    batches = export_review(cfg, conn, TopicIndex(cfg.topics))
    assert batches
    return batches


def _answer(batch, verdicts, name=None):
    path = batch.with_name(name or batch.name.replace(".json", ".verdicts.json"))
    path.write_text(json.dumps({"verdicts": verdicts}))
    return path


def test_a_batch_is_named_by_its_id_and_a_name_is_never_reused(cfg, conn, tmp_path):
    batches = _queue_summary(cfg, conn, tmp_path)
    data = json.loads(batches[0].read_text())
    assert batches[0].name == f"batch-{data['batch_id']}.json" and data["verdict_file"] == f"batch-{data['batch_id']}.verdicts.json"
    for item in data["items"]:
        assert item["claim_sha256"] == hashlib.sha256(item["claim"].encode()).hexdigest() and item["revision"]
    seen = {p.name for p in batches}
    for _ in range(3):                    # delete what was written (the gap that made a counter reuse a name) and export again
        for p in batches:
            p.unlink()
        batches = export_review(cfg, conn, TopicIndex(cfg.topics))
        assert batches and not seen & {p.name for p in batches}
        seen |= {p.name for p in batches}


def test_a_verdict_file_counts_only_for_the_batch_it_answers(cfg, conn, tmp_path):
    batches = _queue_summary(cfg, conn, tmp_path)
    data = json.loads(batches[0].read_text())
    item = next(i for i in data["items"] if i["id"].endswith(":summary"))
    approve = [{"id": item["id"], "verdict": "approve"}]

    # a batch file renamed (or a verdict file pointed at another batch's name) does not match its id
    moved = batches[0].with_name("batch-renamed.json")
    moved.write_text(batches[0].read_text())
    assert apply_reviews(cfg, conn, [_answer(moved, approve)])["applied"] == 0
    # an item whose claim was edited in the batch file is not the claim the reviewer was shown
    edited = dict(data, items=[dict(i, claim=i["claim"] + " (edited)") if i is item else i for i in data["items"]])
    batches[0].write_text(json.dumps(edited))
    assert apply_reviews(cfg, conn, [_answer(batches[0], approve)])["applied"] == 0
    batches[0].write_text(json.dumps(data))
    # two answers for one claim, or an answer for a claim the batch never held, are refused
    two = [{"id": item["id"], "verdict": "approve"}, {"id": item["id"], "verdict": "reject"}]
    stats = apply_reviews(cfg, conn, [_answer(batches[0], two + [{"id": "f999:summary", "verdict": "approve"}])])
    assert stats["applied"] == 0 and stats["invalid"] == 3
    assert not conn.execute("SELECT 1 FROM verdicts WHERE by='claude'").fetchone()
    # the real answer to the real batch applies
    assert apply_reviews(cfg, conn, [_answer(batches[0], approve)])["applied"] == 1


def test_a_human_import_is_a_durable_decision_and_undo_removes_it(cfg, conn, tmp_path):
    from xw.triage import reapply_decisions, undo
    batches = _queue_summary(cfg, conn, tmp_path)
    item = next(i for i in json.loads(batches[0].read_text())["items"] if i["id"].endswith(":summary"))
    old = int(item["id"][1:].split(":")[0])
    assert apply_reviews(cfg, conn, [_answer(batches[0], [{"id": item["id"], "verdict": "approve", "note": "read it"}])],
                         by="human")["applied"] == 1
    decision_id, verdict = conn.execute(
        "SELECT id, verdict FROM human_decision_events WHERE claim_key='summary'").fetchone()
    assert verdict == "approve"

    answers = [("83 ft-lb", {"relevant": True, "facts": [arm_fact(parts=[], diagram_links=[], specs=[])]})]
    conn.execute("DELETE FROM verdicts"); conn.execute("DELETE FROM facts"); conn.execute("UPDATE chunks SET status='pending', attempts=0")
    conn.commit()                                                                   # a re-extraction gives new fact ids
    extract_and_verify(cfg, conn, answers, verifier=FakeVerifier(cfg, partial=("lower ball joint",)))
    reapply_decisions(conn)
    new = conn.execute("SELECT id FROM facts").fetchone()[0]
    assert new != old and _human(conn)[(new, "summary")][0] == "approve"

    queued = {"id": f"f{new}:summary", "kind": "summary", "claim": item["claim"],
              "thread_id": conn.execute("SELECT thread_id FROM facts").fetchone()[0]}
    undo(conn, queued)
    reapply_decisions(conn)
    assert (new, "summary") not in _human(conn)
    events = conn.execute("SELECT supersedes_id, verdict FROM human_decision_events ORDER BY id").fetchall()
    assert [tuple(event) for event in events] == [(None, "approve"), (decision_id, None)]


def test_a_human_decision_on_a_corrected_claim_follows_a_reextraction(cfg, conn, tmp_path):
    from xw import corrections
    from xw.triage import decide, reapply_decisions
    answers = _triage_setup(cfg, conn, tmp_path)
    fid, tid = conn.execute("SELECT id, thread_id FROM facts").fetchone()
    original = "Separate the lower ball joint with a fork"
    fixed = "Use a fork to free the lower ball joint from the arm"
    assert corrections.store(conn, tid, "step:1", original, fixed, "human") == "accepted"
    decide(conn, {"kind": "step", "id": f"f{fid}:step:1", "claim": corrections.displayed_claims(conn, fid)["step:1"],
                  "thread_id": tid}, "approve")
    conn.execute("DELETE FROM verdicts"); conn.execute("DELETE FROM facts"); conn.execute("UPDATE chunks SET status='pending', attempts=0")
    conn.commit()
    extract_and_verify(cfg, conn, answers, verifier=FakeVerifier(cfg, partial=("lower ball joint",)))
    reapply_decisions(conn)
    new = conn.execute("SELECT id FROM facts").fetchone()[0]
    assert _human(conn)[(new, "step:1")][0] == "approve"


def test_resummarize_drops_every_verdict_that_judged_the_old_summary(cfg, conn, tmp_path):
    from xw.extract import resummarize
    from xw.schemas import Fact
    from xw.verify import claims_for_fact
    add_notes(cfg, conn, tmp_path, [("a", NOTE_A, "alice")])
    extract_and_verify(cfg, conn, [("83 ft-lb", {"relevant": True, "facts": [arm_fact(parts=[], diagram_links=[])]})])
    fid, raw = conn.execute("SELECT id, fact_json FROM facts").fetchone()
    conn.execute("UPDATE facts SET fact_json=?", (Fact.model_validate_json(raw).model_copy(
        update={"kind": "experience", "extraction_version": 2, "posts": [1]}).model_dump_json(),))   # a v2 fact: kind, job, posts
    before = dict(claims_for_fact(Fact.model_validate_json(conn.execute("SELECT fact_json FROM facts").fetchone()[0])))
    for key in before:
        conn.execute("INSERT OR REPLACE INTO verdicts(fact_id, claim_key, by, verdict, created_at) VALUES(?,?,'claude','approve','now')",
                     (fid, key))
    conn.commit()

    class Writer:
        def chat_json(self, system, user, schema=None):
            return {"summary": "A rewritten account of the lower arm job."}

    assert resummarize(conn, Writer(), redo=True, log=lambda m: None) == 1
    after = dict(claims_for_fact(Fact.model_validate_json(conn.execute("SELECT fact_json FROM facts").fetchone()[0])))
    changed = {k for k in before if before[k] != after.get(k)}
    assert {"summary", "kind", "job"} <= changed
    left = {k for (k,) in conn.execute("SELECT claim_key FROM verdicts WHERE fact_id=?", (fid,))}
    assert not left & changed and left == set(before) - changed


def test_a_claude_verdict_never_overrides_a_persons(cfg, conn, tmp_path):
    batches = _queue_summary(cfg, conn, tmp_path)
    item = next(i for i in json.loads(batches[0].read_text())["items"] if i["id"].endswith(":summary"))
    apply_reviews(cfg, conn, [_answer(batches[0], [{"id": item["id"], "verdict": "reject"}])], by="human")
    apply_reviews(cfg, conn, [_answer(batches[0], [{"id": item["id"], "verdict": "approve"}])], by="claude")
    export(cfg, conn)
    assert "Both front lower arms can be swapped" not in page_text(cfg)

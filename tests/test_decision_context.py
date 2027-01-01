import json

import pytest

from xw import corrections, identity, triage
from xw.schemas import Fact
from xw.verify import claims_for_fact


ACTION = "Bypass the radiator cooler"
OTHER_ACTION = "Replace the radiator"
SOURCE = "On my 2007 truck with the tow package, I bypassed the radiator cooler and it worked."


@pytest.fixture
def report(conn):
    conn.execute("INSERT INTO chunks(thread_id,idx,text) VALUES(1,0,?)", (SOURCE,))
    fact = Fact(topic="transmission", category="repair", summary=ACTION, years=[2007],
                conditions=["tow package"], outcome={"status": "worked"}, steps=["Disconnect the hose"])
    conn.execute("INSERT INTO facts(thread_id,chunk_id,fact_json,grounding_json) VALUES(1,1,?,'{}')",
                 (fact.model_dump_json(),))
    conn.commit()
    return fact


def _item(conn, key="summary"):
    return {"kind": key, "id": f"f1:{key}", "thread_id": 1,
            "claim": corrections.displayed_claims(conn, 1)[key]}


@pytest.mark.parametrize("changed", ["source", "application", "revision"])
def test_a_human_decision_is_not_rebound_to_changed_context(conn, report, changed):
    triage.decide(conn, _item(conn), "approve")
    if changed == "source":
        conn.execute("UPDATE chunks SET text=text || ' The bypass later failed.'")
    elif changed == "application":
        raw = json.loads(report.model_dump_json())
        raw["years"] = [2008]
        conn.execute("UPDATE facts SET fact_json=?", (json.dumps(raw),))
    else:
        conn.execute("UPDATE chunks SET revision_id=42")
    assert (1, "summary", "human") in identity.invalid(conn, 1)
    conn.execute("DELETE FROM verdicts")
    assert triage.reapply_decisions(conn) == 0
    assert conn.execute("SELECT COUNT(*) FROM verdicts").fetchone()[0] == 0


def test_outcome_and_condition_claims_identify_the_action_and_steps(report):
    claims = dict(claims_for_fact(report))
    for key in ("condition:0", "outcome"):
        assert ACTION in claims[key]
        assert report.steps[0] in claims[key]
        assert claims[key] != dict(claims_for_fact(report.model_copy(update={"summary": OTHER_ACTION})))[key]


def test_correction_invalidates_human_verdicts_on_the_old_action(conn, report):
    triage.decide(conn, _item(conn, "summary"), "approve")
    triage.decide(conn, _item(conn, "outcome"), "approve")
    corrections.store(conn, 1, "summary", ACTION, OTHER_ACTION, "human")
    assert {(1, "summary", "human"), (1, "outcome", "human")} <= identity.invalid(conn, 1)
    conn.execute("DELETE FROM verdicts")
    assert triage.reapply_decisions(conn) == 0


def test_outcome_and_condition_verdicts_expire_when_a_step_is_corrected(conn, report):
    keys = ("condition:0", "outcome")
    for by, verdict in (("local", "supported"), ("claude", "approve")):
        conn.executemany("INSERT INTO verdicts(fact_id,claim_key,by,verdict) VALUES(1,?,?,?)",
                         [(key, by, verdict) for key in keys])
        identity.bind(conn, 1, by, keys)
    assert not identity.invalid(conn, 1)

    replacement = "Detach the hose at the cooler"
    corrections.store(conn, 1, "step:0", report.steps[0], replacement, "human")
    assert identity.invalid(conn, 1) == {(1, key, by) for key in keys for by in ("local", "claude")}
    corrected, _ = corrections.apply(report, 1, SOURCE, corrections.load_accepted(conn))
    claims = dict(corrections.local_claims(report, corrected, SOURCE))
    for key in keys:
        assert replacement in claims[key]
        assert report.steps[0] not in claims[key]


def test_an_answer_from_a_stale_triage_snapshot_is_refused(conn, report):
    item = _item(conn)
    _, signature = identity.decision_claims(report, 1, SOURCE, None, {})["summary"]
    item["decision_signature"] = signature
    conn.execute("UPDATE chunks SET text=text || ' It stopped working.'")
    assert not triage.decide(conn, item, "approve")
    assert not conn.execute("SELECT 1 FROM human_decision_events").fetchone()


def test_replacing_and_undoing_a_decision_retains_the_audit_chain(conn, report):
    item = _item(conn)
    triage.decide(conn, item, "approve", "first")
    triage.decide(conn, item, "reject", "second")
    triage.undo(conn, item)
    rows = conn.execute("SELECT id, supersedes_id, verdict, note FROM human_decision_events ORDER BY id").fetchall()
    assert [(r["supersedes_id"], r["verdict"], r["note"]) for r in rows] == [
        (None, "approve", "first"), (rows[0]["id"], "reject", "second"), (rows[1]["id"], None, ""),
    ]
    assert triage.reapply_decisions(conn) == 0

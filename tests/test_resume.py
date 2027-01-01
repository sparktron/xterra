import json
import sqlite3

import pytest

from scripts import extraction_fresh_pilot as pilot
from xw.db import connect


def test_resume_validates_before_writing_and_appends(cfg, tmp_path, monkeypatch):
    monkeypatch.setattr(pilot, "CHUNKS", (1,))
    monkeypatch.setattr(pilot, "doctor", lambda *a, **k: 0)
    cfg = pilot.settings(cfg)
    work = tmp_path / "pilot"
    work.mkdir()
    db = work / "guarded.sqlite"
    with connect(db) as c:
        c.execute("insert into chunks(thread_id,idx,text,status) values(1,0,'text','done')")
        for word in ("first","second"):
            c.execute("insert into facts(thread_id,chunk_id,fact_json,grounding_json) values(1,1,?,'{}')",
                      (json.dumps(dict(topic='demo',category='repair',summary=word)),))
        signature = pilot.sample_digest(c)
        c.execute("insert into threads(source_id,url) values('manual','demo')")
    pilot.freeze(cfg, work, signature, ["guarded"])
    db.with_suffix(".extracted.json").write_text(json.dumps([json.loads((work/"sample.json").read_text())["run_id"], pilot.fact_hash(c)]))
    calls = db.with_suffix(".calls.jsonl")
    calls.write_text('{"stage":"extract"}\n')
    def interrupt(*args, **kwargs):
        raise KeyboardInterrupt
    monkeypatch.setattr(pilot.LLM, "chat_json", interrupt)
    with pytest.raises(KeyboardInterrupt):
        pilot.resume(cfg, work, print)
    assert calls.read_text() == '{"stage":"extract"}\n'
    assert list(work.glob("*.bak"))
    assert pilot.resume(cfg, work, print, check_only=True)
    from xw.llm import LLMError
    def unavailable(*args, **kwargs):
        raise LLMError("offline")
    monkeypatch.setattr(pilot.LLM, "chat_json", unavailable)
    assert not pilot.resume(cfg, work, print)
    def reply(self, system, user, schema):
        return {"verdicts":[{"id":1,"verdict":"unsupported"},{"id":2,"verdict":"unsupported"}]}
    monkeypatch.setattr(pilot.LLM, "chat_json", reply)
    assert pilot.resume(cfg, work, print)
    with sqlite3.connect(db) as c:
        assert c.execute("select count(*) from verdicts").fetchone()[0] == 2
        c.execute("update chunks set text='drift'")
    count = len(list(work.glob("*.bak")))
    with pytest.raises(SystemExit):
        pilot.resume(cfg, work, print)
    assert len(list(work.glob("*.bak"))) == count


def test_resume_rejects_drift_and_partial_extraction_before_backup(cfg, tmp_path, monkeypatch):
    monkeypatch.setattr(pilot, "CHUNKS", (1,))
    cfg = pilot.settings(cfg)
    work = tmp_path / "frozen"
    work.mkdir()
    path = work / "guarded.sqlite"
    with connect(path) as c:
        c.execute("INSERT INTO chunks(thread_id,idx,text,status) VALUES(1,0,'input','pending')")
        pilot.freeze(cfg, work, pilot.sample_digest(c), ["guarded"])
        marker = [json.loads((work / "sample.json").read_text())["run_id"], pilot.fact_hash(c)]
        path.with_suffix(".extracted.json").write_text(json.dumps(marker))
        path.with_suffix(".calls.jsonl").write_text('{"stage":"extract"}\n')
    with pytest.raises(SystemExit, match="incomplete sample"):
        pilot.resume(cfg, work, print)
    with connect(path) as c:
        c.execute("UPDATE chunks SET status='irrelevant'")
    cfg.raw["verify"]["consensus_runs"] += 1
    with pytest.raises(SystemExit, match="configuration"):
        pilot.resume(cfg, work, print)
    assert not list(work.glob("*.bak"))


def test_a_record_deferred_for_having_no_job_is_not_missing_work(cfg, conn, monkeypatch):
    from test_jobs import _fact, _first_gen
    _fact(conn, _first_gen(cfg), "Snorkel plumbing for deep water", "mods")
    conn.execute("DELETE FROM verdicts")
    conn.execute("UPDATE chunks SET status='done'")
    conn.commit()
    monkeypatch.setattr(pilot, "CHUNKS", (1,))
    monkeypatch.setattr(pilot, "validate", lambda *args: None)
    path = cfg.db_path.with_name("guarded.sqlite")
    with sqlite3.connect(path) as copy:
        conn.backup(copy)
    path.with_suffix(".calls.jsonl").touch()
    seen = []
    assert pilot.resume(cfg, path.parent, seen.append, check_only=True) and seen[-1].endswith(" 0 missing")
    assert pilot.run_arm(cfg, path, None, print)

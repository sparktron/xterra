"""Task 18: the holdout is disjoint from every earlier pilot, balanced, repeatable and locked by its digest."""
import json

import pytest

from scripts import extraction_fresh_pilot as pilot
from scripts import holdout
from xw.crawl import GUIDE_MARK
from xw.db import connect

POST = "### Post {n} by {who} (2014-01-0{n})\n{body}\n"


def thread(*bodies):
    return "\n".join(POST.format(n=i, who=f"owner{i}", body=b) for i, b in enumerate(bodies, 1))


TEXTS = {
    "guide": "Title\n" + GUIDE_MARK + "\n" + thread("Remove the bolt, then the cover. " * 12),
    "diagnostic": thread("The truck stored P0420 last week. " * 12, "Long reply about exhaust parts. " * 12),
    "value": thread("Tighten the cover bolts to 15 ft-lb in order. " * 8, "Long reply about the cover. " * 12),
    "conflict": thread("Which spring fits this truck? " * 12, "The long one fits every truck. " * 12, "That's wrong, the short one fits. " * 12),
    "short": thread("Does the rack fit the newer roof?", "Yes, it bolts on."),
    "irrelevant": thread("Selling a tent and two chairs. " * 12, "Long reply about the meeting place. " * 12),
}


def fill(conn, per_text):
    for source in ("gen1", "gen2"):
        for name, text in TEXTS.items():
            for i in range(per_text):
                tid = conn.execute("INSERT INTO threads(source_id,url,author) VALUES(?,?,'owner1')",
                                   (source, f"https://x.test/{source}/{name}/{i}")).lastrowid
                for idx in range(2):   # two chunks per thread: only one may be drawn
                    conn.execute("INSERT INTO chunks(thread_id,idx,text,status) VALUES(?,?,?,?)",
                                 (tid, idx, text, "irrelevant" if name == "irrelevant" else "done"))
    conn.commit()


GENERATIONS = {"gen1": "first-gen", "gen2": "second-gen"}


def test_the_sample_is_balanced_thread_disjoint_and_repeatable(tmp_path):
    with connect(tmp_path / "a.sqlite") as conn:
        fill(conn, 4)
        used = {r[0] for r in conn.execute("SELECT min(id) FROM threads GROUP BY source_id")}
        sample = holdout.choose(conn, GENERATIONS, used, per_stratum=2)
        assert sample == holdout.choose(conn, GENERATIONS, used, per_stratum=2)
        owners = dict(conn.execute("SELECT id, thread_id FROM chunks"))
    assert {(s["generation"], s["stratum"]) for s in sample} == {(g, s) for g in GENERATIONS.values() for s in holdout.STRATA}
    assert len(sample) == 2 * 2 * len(holdout.STRATA)
    threads = [owners[s["chunk"]] for s in sample]
    assert len(set(threads)) == len(threads) and not used & set(threads)


def test_a_stratum_that_cannot_be_filled_is_refused_not_padded(tmp_path):
    with connect(tmp_path / "a.sqlite") as conn:
        fill(conn, 1)
        with pytest.raises(SystemExit, match="only 1"):
            holdout.choose(conn, GENERATIONS, set(), per_stratum=2)


def test_a_post_header_never_puts_a_chunk_in_a_stratum():
    text = "### Post 1 by P0420 (2014-01-01)\n" + "A long post about seat covers. " * 12
    assert holdout.strata(text, "done") == set()


def test_seeding_clears_review_work_done_on_the_old_facts(tmp_path, monkeypatch):
    monkeypatch.setattr(pilot, "CHUNKS", (1,))
    with connect(tmp_path / "a.sqlite") as conn:
        conn.execute("INSERT INTO chunks(thread_id,idx,text,status) VALUES(1,0,'text','done')")
        conn.execute("INSERT INTO corrections(thread_id,claim_kind,claim_hash,original,corrected,by,status) VALUES(1,'step','h','a','b','claude','accepted')")
        conn.execute("INSERT INTO human_decisions(thread_id,claim_kind,claim_hash,claim_text,verdict) VALUES(1,'step','h','a','approve')")
        conn.commit()
    pilot.seed(tmp_path / "a.sqlite", tmp_path / "b.sqlite")
    with connect(tmp_path / "b.sqlite") as conn:
        assert not conn.execute("SELECT 1 FROM corrections UNION ALL SELECT 1 FROM human_decisions").fetchall()


def test_the_holdout_opens_only_with_answers_for_every_chunk(tmp_path):
    sample = [{"chunk": 1}, {"chunk": 2}]
    with pytest.raises(SystemExit, match="reference"):
        pilot.require_reference(tmp_path, sample)
    (tmp_path / "reference.json").write_text(json.dumps([{"chunk": 1, "relevant": False, "items": []}]))
    with pytest.raises(SystemExit, match="2"):
        pilot.require_reference(tmp_path, sample)
    (tmp_path / "reference.json").write_text(json.dumps([{"chunk": n, "relevant": False, "items": []} for n in (1, 2)]))
    assert len(pilot.require_reference(tmp_path, sample)) == 64


def test_the_committed_sample_is_sixty_chunks_apart_from_the_development_sample():
    frozen = json.loads(pilot.HOLDOUT.read_text())
    ids = [s["chunk"] for s in frozen["chunks"]]
    assert len(set(ids)) == 60 and not set(ids) & set(pilot.CHUNKS) and len(frozen["sha256"]) == 64
    counts = {(s["generation"], s["stratum"]) for s in frozen["chunks"]}
    assert counts == {(g, s) for g in GENERATIONS.values() for s in holdout.STRATA}


def test_the_holdout_runs_the_frozen_copy_into_its_one_directory(cfg, monkeypatch, tmp_path):
    home = cfg.data_dir / pilot.HOLDOUT_DIR
    home.mkdir()
    with connect(home / "seed.sqlite") as conn:
        conn.execute("INSERT INTO chunks(thread_id,idx,text,status) VALUES(1,0,'text','pending')")
        conn.commit()
        monkeypatch.setattr(pilot, "CHUNKS", (1,))
        digest = pilot.sample_digest(conn)
    (home / "reference.json").write_text('[{"chunk": 1, "relevant": false, "items": []}]')
    sample = tmp_path / "sample.json"
    sample.write_text(json.dumps({"sha256": digest, "chunks": [{"chunk": 1}]}))
    monkeypatch.setattr(pilot, "HOLDOUT", sample)
    monkeypatch.setattr(pilot.Config, "load", classmethod(lambda cls: cfg))
    monkeypatch.setattr(pilot, "doctor", lambda *a, **k: 0)
    ran = []
    monkeypatch.setattr(pilot, "run_arm", lambda c, path, extractor, log: ran.append(path) or True)
    monkeypatch.setattr("sys.argv", ["pilot", "--holdout"])
    (cfg.root / "prompts/extract_v2.md").write_text(pilot.ATTRIBUTION_START + pilot.ATTRIBUTION_END)
    assert pilot.main() == 0
    assert ran == [home / "run" / "guarded.sqlite"]
    assert json.loads((home / "run/sample.json").read_text())["reference"]
    with pytest.raises(SystemExit, match="new directory"):
        pilot.main()

import json
import sqlite3


def test_read_only_manifest_tracks_real_keys_and_output(cfg, conn):
    from xw.census import census
    conn.execute("insert into facts(thread_id,chunk_id,fact_json,grounding_json) values(1,1,?, '{}')",
                 (json.dumps(dict(topic="demo",category="repair",summary="private text",tips=["second"])),))
    conn.execute("insert into chunks(thread_id,idx,text) values(1,0,'private text')")
    conn.execute("insert into verdicts(fact_id,claim_key,by,verdict) values(1,'summary','local','supported')")
    conn.commit()
    cfg.raw["verify"]["consensus_runs"] = 2
    first = census(cfg)
    assert first["verification"]["missing"] == ["1:tip:0"]
    assert first["verification"]["stale"] == ["1:summary"]
    assert "private text" not in json.dumps(first) and "tests@example" not in json.dumps(first)
    (cfg.wiki_dir / "index.md").write_text("changed")
    second = census(cfg)
    assert first["inputs"] == second["inputs"]
    assert first["outputs"] != second["outputs"]
    cfg.db_path.rename(cfg.db_path.with_suffix(".saved"))
    import pytest
    with pytest.raises(sqlite3.OperationalError):
        census(cfg)
    assert not cfg.db_path.exists()

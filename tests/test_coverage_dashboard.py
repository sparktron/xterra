import argparse
import json
from types import SimpleNamespace

import pytest

from xw.coverage import add_coverage_parser, build_dashboard
from xw.db import connect


@pytest.fixture
def coverage_fixture(tmp_path):
    cfg = SimpleNamespace(root=tmp_path, db_path=tmp_path / "xw.sqlite", sources=[
        {"id": "old", "generation": "first-gen", "name": "Old"},
        {"id": "new", "generation": "second-gen", "name": "New"},
        {"id": "empty", "generation": "second-gen", "name": "Empty"},
        {"id": "manual", "generation": "second-gen", "type": "manual", "name": "FSM"},
    ])
    conn = connect(cfg.db_path)
    conn.execute("INSERT INTO sources(id,status) VALUES ('new','done'),('empty','done'),('old','blocked')")
    conn.execute("INSERT INTO threads(id,source_id,url,status) VALUES (1,'new','https://example.test/1','revised')")
    conn.execute("INSERT INTO thread_revisions(id,thread_id,content_hash,origin,pages,complete,created_at) VALUES (1,1,'a','fetch',1,1,'2026-01-01T00:00:00Z'),(2,1,'b','fetch',2,0,'2026-02-01T00:00:00Z')")
    conn.execute("INSERT INTO chunks(id,thread_id,idx,text,status) VALUES (1,1,0,'text','done')")
    conn.execute("INSERT INTO facts(id,thread_id,chunk_id,fact_json,grounding_json) VALUES (1,1,1,'{}','{}')")
    conn.execute("INSERT INTO verdicts(fact_id,claim_key,by,verdict) VALUES (1,'summary','local','supported'),(1,'step:0','local','partial'),(1,'tip:0','human','approve')")
    conn.commit()
    conn.close()
    return cfg


def test_dashboard_counts_and_prioritizes_second_gen(coverage_fixture):
    report = build_dashboard(coverage_fixture)
    assert [s["id"] for s in report["sources"]] == ["empty", "manual", "new", "old"]
    rows = {s["id"]: s for s in report["sources"]}
    new = rows["new"]
    assert new["threads"] == 1
    assert new["revisions"] == 2
    assert new["incomplete_revisions"] == 1
    assert new["facts"] == 1
    assert new["local_verdicts"] == {"partial": 1, "supported": 1}
    assert new["latest_revision"] == "2026-02-01T00:00:00Z"
    assert rows["empty"]["yield_status"] == "zero-yield"
    assert rows["empty"]["yield_detail"] == "No threads collected"
    assert rows["old"]["yield_status"] == "blocked"
    assert rows["manual"]["yield_status"] == "manual-no-facts"
    assert report["manual"]["facts"] == 0


def test_read_only_and_missing_database(coverage_fixture, tmp_path):
    before = coverage_fixture.db_path.read_bytes()
    build_dashboard(coverage_fixture)
    assert coverage_fixture.db_path.read_bytes() == before
    coverage_fixture.db_path = tmp_path / "missing.sqlite"
    with pytest.raises(FileNotFoundError):
        build_dashboard(coverage_fixture)
    assert not coverage_fixture.db_path.exists()


def test_parser_uses_root_and_json(coverage_fixture, monkeypatch, capsys):
    from xw import coverage
    monkeypatch.setattr(coverage.Config, "load", lambda root: coverage_fixture)
    parser = argparse.ArgumentParser()
    parser.add_argument("--root")
    add_coverage_parser(parser.add_subparsers(required=True))
    args = parser.parse_args(["--root", str(coverage_fixture.root), "coverage", "--json"])
    assert args.fn(args) == 0
    assert json.loads(capsys.readouterr().out)["sources"]


def test_freshness_and_totals(coverage_fixture):
    from datetime import datetime, timezone
    report = build_dashboard(coverage_fixture, now=datetime(2026, 2, 3, tzinfo=timezone.utc))
    new = next(row for row in report["sources"] if row["id"] == "new")
    assert new["age_days"] == {"fetch": None, "revision": 2, "verification": None}
    assert report["totals"]["sources"] == 4
    assert report["totals"]["revisions"] == 2


def test_factory_manual_status_is_separate_from_saved_pages(coverage_fixture):
    folder = coverage_fixture.root / "facts/manual/second-gen"
    folder.mkdir(parents=True)
    (folder / "test.yaml").write_text(
        "- generation: second-gen\n  year: 2008\n  section: EM\n  page: 12\n"
        "  status: text-verified\n  component: engine\n  variant: VQ40DE\n"
        "  measure: torque\n  value: '20'\n  unit: Nm\n")
    report = build_dashboard(coverage_fixture)
    assert report["manual"]["by_status"] == {"text-verified": 1}
    assert next(r for r in report["sources"] if r["id"] == "manual")["facts"] == 0

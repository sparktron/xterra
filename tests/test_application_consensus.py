"""Two reports must be independent and concern the same application."""
import pytest

from test_pipeline import add_notes, arm_fact, export, extract_and_verify, page_text, spec, strict


@pytest.mark.parametrize("other", [
    {"years": [2009]},
    {"drivetrain": ["4WD"]},
    {"trims": ["SE"]},
    {"conditions": ["lubricated"]},
])
def test_disjoint_applications_do_not_corroborate(cfg, conn, tmp_path, other):
    reports = [("alice", {}), ("bob", other)]
    add_notes(cfg, conn, tmp_path, [
        (name, (f"Write-up {name} on a {context.get('years', [2008])[0]} lower arm: "
                "torque the inner pivot bolt to 83 ft-lb on the lower arm. "
                "SE 4WD lubricated." ) * 6, name)
        for name, context in reports
    ])
    value = spec("83", "torque the inner pivot bolt to 83 ft-lb")
    answers = []
    for name, context in reports:
        application = {"years": [2008], "trims": [], **context}
        fact = arm_fact(specs=[value], parts=[], diagram_links=[], **application)
        answers.append(("Write-up " + name, {"relevant": True, "facts": [fact]}))
    extract_and_verify(cfg, conn, answers)
    strict(cfg)
    export(cfg, conn)
    assert "83 ft-lb" not in page_text(cfg)
    assert "confidence: community-consensus" not in page_text(cfg)


def test_independent_reports_need_distinct_author_thread_pairs():
    from xw.corroboration import independent

    reports = [(1, "A"), (1, "B"), (2, "C"), (3, "c"), (4, "")]
    assert independent(reports) == 2
    assert independent(reports + [(2, "B")]) == 3


def test_export_refuses_incomplete_reading(cfg, conn, root, monkeypatch):
    from xw import cli

    conn.execute("INSERT INTO threads(source_id,url,title,status,revision_id) "
                 "VALUES('manual','https://example.invalid/a','Test','extracted',1)")
    conn.execute("INSERT INTO thread_revisions(id,thread_id,content_hash,origin,pages,complete,reason,created_at) "
                 "VALUES(1,1,'digest','fetch',1,0,'page limit','2026-01-01')")
    conn.commit()
    monkeypatch.setattr(cli, "export_all", lambda *a, **kw: pytest.fail("published partial reading"))
    args = cli.build_parser().parse_args(["--root", str(root), "export"])
    assert cli.cmd_export(args) == 1


def test_factory_mapping_cannot_override_a_different_named_component():
    from types import SimpleNamespace
    from xw.spec_compare import identify

    proposed = ("Rear differential", "capacity", "M226, approximate capacity")
    manual = [SimpleNamespace(component=proposed[0], measure=proposed[1], variant=proposed[2])]
    label = "Front differential M226 capacity"
    assert identify(label, label, label, (2011,), [], manual, proposed) is None


def test_different_installation_conditions_cannot_borrow_a_factory_torque():
    from xw.spec_compare import identify

    label = "Oil drain plug torque with lubricated threads"
    assert identify(label, label, label, (2011,), ["VQ40DE"], []) is None

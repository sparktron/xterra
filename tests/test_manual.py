from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from xw import manual
from xw.cli import main


def oil_filter():
    return manual.ManualFact(
        component="Engine oil filter", variant="VQ40DE", measure="torque",
        value="17.7", unit="N·m", generation="second-gen", year=2013,
        section="MA", page=21, status="text-verified",
    )


@pytest.fixture
def manual_files(tmp_path):
    data = tmp_path / "data"
    text = data / "fsm_text"
    text.mkdir(parents=True)
    (text / "2013_MA.txt").write_text(
        "Oil filter: 17.7 N·m (13 ft-lb)\nRevision: January 2013  MA-21  2013 Xterra\f"
        "Unrelated bolt: 22 N·m\nRevision: January 2013  MA-22  2013 Xterra\f",
        encoding="utf-8",
    )
    path = tmp_path / "facts/manual/second-gen/engine.yaml"
    path.parent.mkdir(parents=True)
    return data, path


def test_check_cited_page_rejects_wrong_value_and_unit(tmp_path, manual_files):
    data, path = manual_files
    fact = oil_filter()
    path.write_text(manual._dump([fact]), encoding="utf-8")
    assert manual.check_store(tmp_path, data) == ({"text-verified": 1}, [])
    for value, unit in [("22", "N·m"), ("17.7", "ft-lb"), ("777", "N·m")]:
        fact.value, fact.unit = value, unit
        path.write_text(manual._dump([fact]), encoding="utf-8")
        assert len(manual.check_store(tmp_path, data)[1]) == 1
    assert main(["--root", str(tmp_path), "manual", "check"]) == 1
    assert main(["--root", str(tmp_path), "manual", "check", "--schema-only"]) == 0


def test_manual_fact_rejects_invalid_citations_and_missing_units():
    fields = oil_filter().model_dump()
    for changes in [{"generation": "first-gen"}, {"section": "../MA"}, {"page": 0},
                    {"year": 2004}, {"unit": ""}, {"status": "confirmed"}]:
        with pytest.raises(ValidationError):
            manual.ManualFact.model_validate(fields | changes)


def test_us_capacity_uses_us_column():
    page = "Metric        US measure      Imp measure\n Oil    5.1     5-3/8 qt      4-1/2 qt"
    fact = oil_filter().model_copy(update={"measure": "capacity", "unit": "US qt", "value": "5-3/8"})
    assert manual.text_grounded(fact, page)
    assert not manual.text_grounded(fact.model_copy(update={"value": "4-1/2"}), page)


def test_review_records_confirmation(tmp_path, manual_files, monkeypatch, capsys):
    data, path = manual_files
    fact = oil_filter().model_copy(update={"status": "drawing"})
    path.write_text(manual._dump([fact]), encoding="utf-8")
    assert manual.check_store(tmp_path, data)[1]
    image = manual.image_path(data, fact)
    image.parent.mkdir()
    image.touch()
    monkeypatch.setattr(manual.sys, "stdin", SimpleNamespace(isatty=lambda: True))
    monkeypatch.setattr("builtins.input", lambda _: "c")
    assert manual.review(tmp_path, data, list_only=False) == 0
    assert str(image) in capsys.readouterr().out
    assert manual.check_store(tmp_path, data) == ({"human-verified": 1}, [])


def test_extract_drops_hallucinated_values(manual_files, monkeypatch, capsys):
    data, _ = manual_files
    proposal = oil_filter().model_dump(include=set(manual.Measurement.model_fields))

    class FakeLLM:
        def chat_json(self, system, page, schema):
            assert "Oil filter: 17.7" in page
            return {"facts": [proposal, proposal | {"unit": ""}, proposal | {"value": "22"}]}

    monkeypatch.setattr(manual, "LLM", lambda cfg: FakeLLM())
    assert manual.extract(SimpleNamespace(data_dir=data), 2013, "MA", 21) == 0
    captured = capsys.readouterr()
    [fact] = manual.yaml.safe_load(captured.out)
    assert fact["value"] == "17.7"
    assert fact["page"] == 21
    assert "2 rejected" in captured.err


def test_section_pages_uses_printed_numbers_even_when_footers_wrap(tmp_path):
    text = tmp_path / "2006_EM.txt"
    text.write_text(
        "See EM-12.\nRevision: 2007   EM-2   2006\n2006Xterra\nXterra\f"
        "NVH table\n             EM-4\nSee EM-5.\n2006 Xterra\f"
        "See EM-6.\f",
        encoding="utf-8",
    )
    assert set(manual.section_pages(text, 2006, "EM")) == {2, 4}


def test_known_facts_export_and_qa_rejects_tampering(cfg, conn):
    from xw.export import export_all
    from xw.qa import check_wiki
    from xw.topics import TopicIndex

    drawing = oil_filter().model_copy(update={"value": "34.3", "status": "drawing",
                                              "component": "Engine oil drain plug"})
    store = cfg.root / "facts/manual/second-gen/engine.yaml"
    store.parent.mkdir(parents=True)
    store.write_text(manual._dump([oil_filter(), drawing]), encoding="utf-8")
    export_all(cfg, conn, TopicIndex(cfg.topics))
    known = cfg.wiki_dir / "second-gen/known-facts"
    table = known / "torque.md"
    text = table.read_text()
    assert "17.7 N·m" in text
    assert "2013 FSM MA-21" in text
    assert "Drawing pending human review" in text
    assert "34.3" not in text
    assert "34.3" not in (known / "torque.json").read_text()
    assert "17.7" not in (cfg.wiki_dir / "first-gen/known-facts/index.md").read_text()
    assert not check_wiki(cfg, conn)
    table.write_text(text.replace("17.7", "20.1"))
    assert any("differs from factory manual store" in issue for issue in check_wiki(cfg, conn))


def test_pending_factory_comparison_requires_year_variant_and_service_condition():
    from xw.known_facts import compare_pending, comparison_report

    capacity = oil_filter().model_copy(update={
        "component": "Engine oil", "variant": "VQ40DE, drain and refill with filter change",
        "measure": "capacity", "value": "5-3/8", "unit": "US qt",
    })
    report = {"topic": "Fluids and capacities", "item": "Oil capacity with filter",
              "value": "5 3/8 qt", "url": "https://example.com/forum", "keys": [[42, "spec:0"]]}
    systems = {"engine": [capacity]}
    [row] = compare_pending([report], systems, {42: ([], ["VQ40DE"])})
    assert row["status"] == "insufficient evidence" and row["manual"]
    scope = {42: ([2013], ["VQ40DE"])}
    [row] = compare_pending([report], systems, scope)
    assert row["status"] == "matches manual"
    [row] = compare_pending([report | {"value": "5 5/8 qt"}], systems, scope)
    assert row["status"] == "conflicts with manual"
    assert "CONFLICTS WITH MANUAL" in comparison_report([row], "header")
    assert "5-3/8 US qt" in comparison_report([row], "header")
    [row] = compare_pending([report | {"item": "Oil capacity without filter"}], systems, scope)
    assert row["status"] == "insufficient evidence" and not row["manual"]


def test_doctor_reports_gpu_failure_as_warning(cfg, monkeypatch):
    from xw import doctor

    monkeypatch.setattr(doctor.shutil, "which", lambda _: "/usr/bin/nvidia-smi")
    monkeypatch.setattr(doctor.subprocess, "run", lambda *args, **kwargs:
                        SimpleNamespace(returncode=18, stdout="", stderr="Driver/library version mismatch"))
    monkeypatch.setattr(doctor, "LLM", lambda cfg: SimpleNamespace(
        base="http://localhost", provider="lmstudio", list_models=lambda: [cfg.llm.model]))
    lines = []
    assert doctor.run(cfg, out=lines.append) == 0
    assert "[warn] GPU: Driver/library version mismatch" in lines


def test_secondary_torque_reference_isolated_and_rechecked(cfg, conn):
    import json
    from xw.export import export_all
    from xw.qa import check_wiki
    from xw.topics import TopicIndex

    store = cfg.root / "facts/manual/second-gen/engine.yaml"
    store.parent.mkdir(parents=True)
    fact = oil_filter().model_copy(update={"component": "Engine oil pan drain plug",
                                          "value": "34.3"})
    store.write_text(manual._dump([fact]), encoding="utf-8")
    snapshot = cfg.root / "facts/references/xterra-torque-sheet.json"
    snapshot.parent.mkdir(parents=True)
    snapshot.write_text(json.dumps({
        "url": "https://example.com/sheet", "modified_time": "2026-12-09",
        "tabs": [{"title": "Torque Settings", "gid": 0,
                  "rows": [["Maintenance:"], ["Engine Oil Drain Plug: 25 ft-lbs"],
                           ["Engine Oil Drain Plug: 50 ft-lbs"],
                           ["Other bolt: 31 in-lbs"]]}]
    }))
    export_all(cfg, conn, TopicIndex(cfg.topics))
    directory = cfg.wiki_dir / "second-gen/known-facts"
    rows = json.loads((directory / "torque-reference.json").read_text())
    assert rows[0]["status"].startswith("Candidate numeric agreement")
    assert rows[1]["status"].startswith("Potential discrepancy")
    assert rows[2]["unit"] == "in-lb"
    assert "50" not in (directory / "torque.md").read_text()
    assert not (cfg.wiki_dir / "first-gen/known-facts/torque-reference.md").exists()
    assert not check_wiki(cfg, conn)
    (directory / "torque-reference.md").write_text("tampered")
    assert check_wiki(cfg, conn)


def test_diagram_candidate_stays_in_secondary_report(cfg):
    import json
    from xw.torque_reference import report
    folder = cfg.root / "facts/references"
    folder.mkdir(parents=True)
    (folder / "xterra-torque-sheet.json").write_text(json.dumps({
        "url": "https://example.com/sheet", "modified_time": "2026-12-09",
        "tabs": [{"title": "Torque Settings", "gid": 1,
                  "rows": [["Suspension:"], ["Bolt: 53 ft-lbs"]]}]
    }))
    (folder / "torque-diagram-review.json").write_text(json.dumps({
        "A2": [{"value": "54", "unit": "ft-lb", "citation": "2013 FSM RSU-7",
                "variant": "Rear suspension", "status": "drawing — pending human review"}]
    }))
    files = report(cfg.root, {}, "generated")
    row = json.loads(files["torque-reference.json"])[0]
    assert row["manual"] == []
    assert row["diagram_candidates"][0]["comparison"] == "Potential discrepancy"
    assert "[Unverified] 54 ft-lb" in files["torque-reference.md"]

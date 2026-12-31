"""Task 19: an export publishes from a staged manifest that is validated as a whole before anything moves.

The chunks below are synthetic; no forum text is reproduced."""
from __future__ import annotations

import hashlib
import json
import os

import pytest

from xw import export as export_module
from xw import publish
from xw.export import GENERATED, export_all
from xw.qa import check_wiki
from xw.schemas import Fact
from xw.topics import TopicIndex
from xw.verify import claims_for_fact

from test_job_pages import JOB, _fact, _post, _three_reports, _v2

SENTINEL = "Zebra quartz sentinel says to pour lemonade into the transmission cooler lines"


def _export(cfg, conn):
    return export_all(cfg, conn, TopicIndex(cfg.topics))


def _files(base):
    return {p.relative_to(base).as_posix(): p.read_bytes() for p in base.rglob("*") if p.is_file()} if base.exists() else {}


def _manifest(cfg):
    return json.loads((cfg.data_dir / publish.PUBLISH_DIR / publish.MANIFEST).read_text(encoding="utf-8"))


def _pending(cfg):
    return cfg.data_dir / publish.PUBLISH_DIR / publish.PENDING


def _guide(cfg):
    guide = cfg.wiki_dir / "second-gen" / "vehicle" / "guides" / f"{JOB[1]}.md"
    guide.parent.mkdir(parents=True)
    guide.write_text("# SMOD guide\n\nHand-written.\n\n## Sources\n\n- [S1] Factory service manual <https://example.org/fsm>\n",
                     encoding="utf-8")
    return guide


def _sentinel_fact(conn):
    fact = _v2(years=[2008], summary="An owner flushed the cooler lines after the radiator swap.", tips=[SENTINEL + "."])
    keys = [k for k, _ in claims_for_fact(Fact.model_validate(fact))]
    return _fact(conn, "golf", _post("golf", "On my 2008 I flushed the cooler lines after the radiator swap. " + SENTINEL),
                 fact, {k: "unsupported" for k in keys if k.startswith("tip")})


def test_a_second_identical_export_has_the_same_content_hashes_and_curated_pages_are_untouched(cfg, conn):
    _three_reports(conn)
    guide = _guide(cfg)
    curated = guide.read_bytes()
    _export(cfg, conn)
    first, models = _manifest(cfg), _files(cfg.data_dir / "model")
    assert first["wiki"] and first["models"] and not _pending(cfg).exists()
    for rel, digest in first["wiki"].items():
        assert hashlib.sha256((cfg.wiki_dir / rel).read_bytes()).hexdigest() == digest
    assert not any(rel.startswith("second-gen/vehicle/") for rel in first["wiki"])   # curated pages are never in it
    wiki = _files(cfg.wiki_dir)

    _export(cfg, conn)
    assert _manifest(cfg) == first and _files(cfg.wiki_dir) == wiki and _files(cfg.data_dir / "model") == models
    assert guide.read_bytes() == curated and check_wiki(cfg, conn) == []


def test_a_staged_page_without_the_generated_header_publishes_nothing(cfg, conn, monkeypatch):
    _three_reports(conn)
    _export(cfg, conn)
    wiki, models, manifest = _files(cfg.wiki_dir), _files(cfg.data_dir / "model"), _manifest(cfg)
    real = export_module.render_model

    def headless(model):
        text, meta = real(model)
        return text.removeprefix(GENERATED + "\n"), meta

    monkeypatch.setattr(export_module, "render_model", headless)
    with pytest.raises(publish.PublishError) as refused:
        _export(cfg, conn)
    assert any("generated header" in p for p in refused.value.problems)
    assert _files(cfg.wiki_dir) == wiki and _files(cfg.data_dir / "model") == models and _manifest(cfg) == manifest
    assert not _pending(cfg).exists()


def test_a_rejected_text_sentinel_never_reaches_public_output_and_a_leak_is_refused(cfg, conn, monkeypatch):
    _three_reports(conn)
    _sentinel_fact(conn)
    _export(cfg, conn)
    assert "flushed the cooler lines" in (cfg.wiki_dir / "second-gen" / JOB[0] / f"{JOB[1]}.md").read_text()
    for rel, body in {**_files(cfg.wiki_dir), **_files(cfg.data_dir / "model")}.items():
        assert b"lemonade" not in body, rel
    wiki = _files(cfg.wiki_dir)
    real = export_module.render_model

    def leaky(model):   # a renderer bug that prints a withheld tip
        text, meta = real(model)
        return text + f"\n- {SENTINEL}.\n", meta

    monkeypatch.setattr(export_module, "render_model", leaky)
    with pytest.raises(publish.PublishError) as refused:
        _export(cfg, conn)
    assert any("withheld text" in p for p in refused.value.problems)
    assert _files(cfg.wiki_dir) == wiki


PRODUCT, NUMBERS = "Acme Trail Pro GT gas engine tuner module", "PN-40410, 40415"


def _tuner_fact(conn, who, fact, verdicts=None):
    body = f"On my 2008 I used the {PRODUCT} ({NUMBERS}) after the radiator swap and set the idle hold time to 45 seconds."
    return _fact(conn, who, _post(who, body), _v2(years=[2008], summary=f"An owner used a tuner, reports {who}.", **fact), verdicts)


def test_a_withheld_tool_that_a_published_part_line_states_is_not_a_leak(cfg, conn):
    """The page prints a part as "name (number)" on one line, and the check compared a withheld tool with the name and
    the number apart, so it refused the whole export (2026-12-30)."""
    _three_reports(conn)
    _tuner_fact(conn, "hotel", {"tools": [f"{PRODUCT} ({NUMBERS})"], "parts": [{"name": PRODUCT, "part_number": NUMBERS}]},
                {"tool:0": "unsupported"})
    _export(cfg, conn)
    page = (cfg.wiki_dir / "second-gen" / JOB[0] / f"{JOB[1]}.md").read_text()
    assert f"- {PRODUCT} ({NUMBERS}) [" in page and "## Tools" not in page
    assert check_wiki(cfg, conn) == []


def test_a_withheld_spec_that_another_source_published_is_not_a_leak(cfg, conn):
    _three_reports(conn)
    spec = {"item": "Idle hold time after the radiator swap", "value": "45", "unit": "seconds", "evidence": "45 seconds"}
    _tuner_fact(conn, "hotel", {"specs": [spec]})
    _tuner_fact(conn, "india", {"specs": [spec]}, {"spec:0": "unsupported"})
    _export(cfg, conn)
    assert "**Idle hold time after the radiator swap**: 45 seconds" in \
        (cfg.wiki_dir / "second-gen" / JOB[0] / f"{JOB[1]}.md").read_text()


def test_a_published_part_never_excuses_a_different_withheld_text():
    """Only the line the page prints is excused: the same product with another number, or the number moved, is a leak."""
    line = export_module.published_strings({"parts": [{"name": PRODUCT, "part_number": NUMBERS, "notes": [], "sids": ["T1"]}]})
    for leak in (f"{PRODUCT} PN-40410, 40417", f"{NUMBERS} {PRODUCT}", f"{PRODUCT} ({NUMBERS}) with a stripped thread"):
        assert publish.withheld_leaks({"p.md": leak}, [leak], line), leak
    assert publish.withheld_leaks({"p.md": f"{PRODUCT} ({NUMBERS})"}, [f"{PRODUCT} {NUMBERS}"], line) == []
    # a disputed or withheld spec has no printed "item: value" line, so nothing excuses one
    item = "Idle hold time after the radiator swap"
    disputed = export_module.published_strings({"specifications": [{"item": item, "alternatives": [{"display": "45 seconds"}]}],
                                                "withheld": [{"item": item, "display": "45 seconds"}]})
    text = f"{item}: 45 seconds"
    assert publish.withheld_leaks({"p.md": text}, [text], disputed)


def _stale_and_stop_at(cfg, conn, monkeypatch, call):
    _three_reports(conn)
    _export(cfg, conn)
    stale = cfg.wiki_dir / "second-gen" / "repair" / "no-longer-produced.md"
    stale.parent.mkdir(parents=True, exist_ok=True)
    stale.write_text(GENERATED + "\n# Stale\n", encoding="utf-8")
    before = _files(cfg.wiki_dir)
    real, calls = os.replace, []

    def stopped(*args):
        calls.append(1)
        if len(calls) == call(cfg):
            raise KeyboardInterrupt
        real(*args)

    monkeypatch.setattr(publish.os, "replace", stopped)
    with pytest.raises(KeyboardInterrupt):
        _export(cfg, conn)
    monkeypatch.undo()
    return stale, before


def test_a_stop_while_moving_models_leaves_the_wiki_whole_and_qa_reports_it_until_the_next_export(cfg, conn, monkeypatch):
    stale, before = _stale_and_stop_at(cfg, conn, monkeypatch, lambda cfg: 3)   # 1: the pending manifest, 2-3: models
    assert _files(cfg.wiki_dir) == before and _pending(cfg).exists()
    assert any("stopped while publishing" in v for v in check_wiki(cfg, conn))
    _export(cfg, conn)
    assert not _pending(cfg).exists() and not stale.exists() and check_wiki(cfg, conn) == []


def test_a_stop_while_moving_wiki_pages_deletes_nothing_and_qa_reports_it_until_the_next_export(cfg, conn, monkeypatch):
    n_models = lambda cfg: 1 + len(list((cfg.data_dir / "model").rglob("*.json"))) + 2   # noqa: E731
    stale, before = _stale_and_stop_at(cfg, conn, monkeypatch, n_models)
    assert before.keys() <= _files(cfg.wiki_dir).keys() and stale.exists() and _pending(cfg).exists()
    assert any("stopped while publishing" in v for v in check_wiki(cfg, conn))
    _export(cfg, conn)
    assert not _pending(cfg).exists() and not stale.exists() and check_wiki(cfg, conn) == []


def test_qa_refuses_a_published_page_that_lost_its_header_or_was_edited_by_hand(cfg, conn):
    _three_reports(conn)
    _export(cfg, conn)
    page = cfg.wiki_dir / "second-gen" / JOB[0] / f"{JOB[1]}.md"
    original = page.read_text(encoding="utf-8")
    page.write_text(original.removeprefix(GENERATED + "\n"), encoding="utf-8")
    assert any("lost its generated header" in v for v in check_wiki(cfg, conn))
    page.write_text(original.replace("separate cooler", "separate cooler and new fan"), encoding="utf-8")
    assert any("changed since the export" in v for v in check_wiki(cfg, conn))
    page.unlink()
    assert any("missing" in v for v in check_wiki(cfg, conn))


def test_staged_validation_checks_links_supporting_files_json_models_and_curated_paths(tmp_path):
    staged, models, live = tmp_path / "staged", tmp_path / "models", tmp_path / "wiki"
    gen = staged / "second-gen"
    (gen / "repair").mkdir(parents=True)
    (gen / "vehicle").mkdir()
    (live / "second-gen" / "vehicle" / "guides").mkdir(parents=True)
    (live / "second-gen" / "vehicle" / "guides" / "brakes.md").write_text("# curated\n")
    (live / "second-gen" / "repair").mkdir(parents=True)
    (live / "second-gen" / "repair" / "gone.md").write_text(GENERATED + "\n# old\n")
    (gen / "index.md").write_text(GENERATED + "\n[Brakes](repair/brakes.md) [Guide](vehicle/guides/brakes.md) "
                                  "[Lost](repair/lost.md) [Old](repair/gone.md) <https://example.org/x>\n")
    (gen / "repair" / "brakes.md").write_text(GENERATED + "\n# Brakes\n[Guide](../vehicle/guides/brakes.md#top)\n")
    (gen / "sources.json").write_text("{not json")
    (gen / "vehicle" / "overwrite.md").write_text(GENERATED + "\n# no\n")
    (models / "second-gen" / "repair").mkdir(parents=True)
    (models / "second-gen" / "repair" / "brakes.json").write_text("{}")
    (models / "second-gen" / "repair" / "orphan.json").write_text("{}")
    (staged / "index.md").write_text(GENERATED + "\n")
    (staged / "open_questions.md").write_text("no header\n")
    problems = publish.validate(staged, models, live, ["second-gen"], header=GENERATED, curated_dir="vehicle")
    text = "\n".join(problems)
    assert "second-gen/index.md: links to missing second-gen/repair/lost.md" in text
    assert "repair/gone.md" in text                        # a stale generated page does not satisfy a link
    assert "vehicle/guides/brakes.md" not in text          # a curated guide does, with or without an anchor
    assert "second-gen/sources.json: not valid JSON" in text
    assert "second-gen/dtc_table.csv: required supporting file missing" in text
    assert "second-gen/vehicle/overwrite.md: writes into the curated section" in text
    assert "open_questions.md: missing the generated header" in text
    assert "second-gen/repair/orphan.json: page model without its page" in text

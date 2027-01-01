import argparse
import json

import pytest

from xw import search
from xw.export import GENERATED
from xw.publish import build_manifest
from xw.search import add_search_parser


def write(root, path, content):
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return target


def page(root, generation, category, slug, title, body, years=()):
    return write(
        root, f"wiki/{generation}/{category}/{slug}.md",
        f"{GENERATED}\n<!--\n---\ncategory: {category}\napplies_to:\n"
        f"  years: {list(years)}\n---\n-->\n# {title}\n\n{body}\n",
    )


@pytest.fixture
def kb(tmp_path):
    write(tmp_path, "config/settings.yaml", "{}")
    topic = page(
        tmp_path, "second-gen", "drivetrain", "front-axle", "Front axle service",
        "Replace the front differential seal, part 38342-EA000. Check for gear oil leaks. "
        "Posted in 2010. <!-- hiddencommenttext -->",
        years=(2008, 2009),
    )
    page(tmp_path, "second-gen", "diagnostics", "lamp", "Warning lamp",
         "Diagnose the check engine light after recording stored codes.", years=(2009,))
    page(tmp_path, "first-gen", "drivetrain", "front-axle", "Early axle",
         "This differential uses a paper gasket.", years=(2002,))
    write(tmp_path, "wiki/second-gen/dtc_table.csv",
          'code,description,cause\nP0420,"Catalyst efficiency below threshold",Exhaust leak\n')
    write(tmp_path, "data/model/withheld.json", '{"body": "privatemodeltext differential"}')
    manifest = build_manifest(tmp_path / "wiki", tmp_path / "data/model")
    manifest_file = write(tmp_path, "data/publish/manifest.json", json.dumps(manifest))
    page(tmp_path, "second-gen", "drivetrain", "stale", "Stale page", "stalepagetext differential")
    write(tmp_path, "wiki/second-gen/vehicle/guide.md", "# Guide\ncuratedtext differential\n")
    write(tmp_path, "data/queue/unassigned.json", '{"body": "privatequeuetext differential"}')
    return tmp_path, topic, manifest_file


def run_search(root, *arguments):
    parser = argparse.ArgumentParser()
    parser.add_argument("--root")
    add_search_parser(parser.add_subparsers(required=True))
    args = parser.parse_args(["--root", str(root), "search", *arguments])
    return args.fn(args)


def test_search_returns_rendered_text_and_wiki_relative_links(kb, capsys):
    root, _, _ = kb
    assert run_search(root, "front diff seal") == 0
    out = capsys.readouterr().out
    assert "Front axle service" in out
    assert "second-gen/drivetrain/front-axle.md" in out
    assert "front differential seal" in out
    assert "Early axle" not in out
    assert "Stale page" not in out
    assert "curatedtext" not in out
    assert "privatemodeltext" not in out
    assert "privatequeuetext" not in out
    assert run_search(root, "CEL") == 0
    assert "Warning lamp" in capsys.readouterr().out
    assert run_search(root, "differential", "--generation", "first-gen") == 0
    assert "Early axle" in capsys.readouterr().out


@pytest.mark.parametrize("query", ["hiddencommenttext", "stalepagetext", "curatedtext",
                                  "privatemodeltext", "privatequeuetext"])
def test_search_excludes_unpublished_text(kb, capsys, query):
    assert run_search(kb[0], query) == 0
    assert capsys.readouterr().out == "No results.\n"


@pytest.mark.parametrize("query, expected", [
    ("38342EA000", "38342-EA000"), ("38342-EA000", "38342-EA000"),
    ("P-0420", "Catalyst efficiency below threshold"),
])
def test_part_numbers_and_dtc_codes(kb, capsys, query, expected):
    assert run_search(kb[0], query) == 0
    assert expected in capsys.readouterr().out


def test_filters_and_literal_query_syntax(kb, capsys):
    root = kb[0]
    assert run_search(root, '"front" + seal', "--category", "drivetrain", "--year", "2008") == 0
    assert "Front axle service" in capsys.readouterr().out
    assert run_search(root, "seal", "--category", "diagnostics") == 0
    assert "No results" in capsys.readouterr().out
    assert run_search(root, "seal", "--year", "2010") == 0
    assert "No results" in capsys.readouterr().out


@pytest.mark.parametrize("location", ["known-facts", "topic"])
def test_known_facts_rank_ahead_of_forum_reports(tmp_path, capsys, location):
    write(tmp_path, "config/settings.yaml", "{}")
    page(tmp_path, "second-gen", "drivetrain", "forum", "Axle preload discussion",
         "## Field notes\n\n" + "Forum axle preload experience. " * 20)
    category = "known-facts" if location == "known-facts" else "drivetrain"
    heading = "## Specifications" if location == "known-facts" else "## Known facts"
    page(tmp_path, "second-gen", category, "factory", "Factory manual",
         f"## Field notes\n\nOwners also discuss axle preload.\n\n{heading}\n\n"
         "Factory procedure for axle preload.")
    manifest = build_manifest(tmp_path / "wiki", tmp_path / "data/model")
    write(tmp_path, "data/publish/manifest.json", json.dumps(manifest))

    assert run_search(tmp_path, "axle preload", "--limit", "1") == 0
    out = capsys.readouterr().out
    assert "Factory manual" in out
    assert "Factory procedure for axle preload" in out


def test_preview_uses_its_own_manifest_and_wiki(kb, capsys):
    root, _, _ = kb
    preview = root / "preview"
    topic = page(preview, "second-gen", "drivetrain", "preview", "Preview axle", "Preview seal")
    manifest = build_manifest(preview / "wiki", preview / "data/model")
    manifest_path = write(preview, "data/publish/manifest.json", json.dumps(manifest))
    write(root, "data/publish/pending.json", "{}")

    assert run_search(root, "seal", "--preview", str(preview)) == 0
    out = capsys.readouterr().out
    assert "second-gen/drivetrain/preview.md" in out
    assert "Front axle service" not in out

    pending = write(preview, "data/publish/pending.json", "{}")
    assert run_search(root, "seal", "--preview", str(preview)) == 1
    assert "pending" in capsys.readouterr().err
    pending.unlink()

    topic.write_text("changed", encoding="utf-8")
    assert run_search(root, "seal", "--preview", str(preview)) == 1
    assert "changed" in capsys.readouterr().err
    manifest_path.unlink()
    assert run_search(root, "seal", "--preview", str(preview)) == 1
    assert "manifest" in capsys.readouterr().err


@pytest.mark.parametrize("failure", ["pending", "changed", "deleted", "absent", "invalid", "traversal", "symlink"])
def test_search_fails_closed_even_after_a_successful_query(kb, capsys, failure):
    root, topic, manifest = kb
    assert run_search(root, "seal") == 0
    assert "Front axle service" in capsys.readouterr().out

    if failure == "pending":
        write(root, "data/publish/pending.json", "{}")
    elif failure == "changed":
        topic.write_text(topic.read_text() + "\nmutatedtext", encoding="utf-8")
    elif failure == "deleted":
        topic.unlink()
    elif failure == "absent":
        manifest.unlink()
    elif failure == "invalid":
        manifest.write_text('{"format":1,"wiki":[]}', encoding="utf-8")
    elif failure == "symlink":
        copy = write(root, "data/private.md", topic.read_text(encoding="utf-8"))
        topic.unlink()
        topic.symlink_to(copy)
    else:
        payload = json.loads(manifest.read_text())
        payload["wiki"]["../data/model/withheld.json"] = next(iter(payload["models"].values()))
        manifest.write_text(json.dumps(payload), encoding="utf-8")

    assert run_search(root, "seal") == 1
    captured = capsys.readouterr()
    assert "Front axle service" not in captured.out
    assert "mutatedtext" not in captured.out
    assert "manifest" in captured.err.lower() or "export" in captured.err.lower()


@pytest.mark.parametrize("update", ["pending", "manifest"])
def test_search_discards_hits_if_publication_changes_during_query(kb, capsys, monkeypatch, update):
    root, _, manifest = kb
    original = search._search_files

    def change_publication(*args):
        hits = original(*args)
        if update == "pending":
            write(root, "data/publish/pending.json", "{}")
        else:
            manifest.write_text(manifest.read_text() + "\n", encoding="utf-8")
        return hits

    monkeypatch.setattr(search, "_search_files", change_publication)
    assert run_search(root, "seal") == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert f"{update}" in captured.err.lower()


def test_search_creates_no_index_or_other_files(kb, capsys):
    root = kb[0]
    before = {path: path.read_bytes() for path in root.rglob("*") if path.is_file()}
    assert run_search(root, "seal") == 0
    assert "Front axle service" in capsys.readouterr().out
    assert {path: path.read_bytes() for path in root.rglob("*") if path.is_file()} == before

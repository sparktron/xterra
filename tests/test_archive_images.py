import hashlib
import importlib.util
import sqlite3
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location(
    "archive_images", Path(__file__).resolve().parents[1] / "scripts/archive_images.py"
)
archive_images = importlib.util.module_from_spec(spec)
spec.loader.exec_module(archive_images)


def test_inventory_preserves_duplicate_sources_and_resolves_threads(tmp_path):
    first, second = [
        tmp_path / "wiki" / generation / "parts_diagrams.md"
        for generation in archive_images.GENERATIONS
    ]
    for report in (first, second):
        report.parent.mkdir(parents=True)
    first.write_text("## Brakes\n\n- [image: https://example.org/A B.png] [t1]\n")
    second.write_text(
        "## Service\n\n- https://example.org/A%20B.png#note [t2]\n- page EC-89 [t2]\n"
    )
    with second.open("a") as file:
        file.write("- [Partial] <https://example.org/A%20B.png> [t2]\n")
    (tmp_path / "data").mkdir()
    with sqlite3.connect(tmp_path / "data/xw.sqlite") as db:
        db.execute("CREATE TABLE threads(id INTEGER PRIMARY KEY, url TEXT)")
        db.executemany("INSERT INTO threads VALUES (?, ?)", [
            (1, "https://forum.example/one"), (2, "https://forum.example/two"),
        ])
    entries, unresolved = archive_images.inventory(tmp_path)
    assert list(entries) == ["https://example.org/A%20B.png"]
    assert [entry["threads"][0]["url"] for entry in next(iter(entries.values()))] == [
        "https://forum.example/one", "https://forum.example/two", "https://forum.example/two",
    ]
    assert unresolved[0]["listed_as"] == "page EC-89"


def test_capture_skips_unreviewed_uses_one_blob_and_resumes(tmp_path, monkeypatch):
    names = ("approved", "duplicate", "unreviewed", "blocked")
    urls = {name: f"https://example.org/{name}.png" for name in names}
    urls["blocked"] = "https://blocked.example/denied"
    entries = {url: [] for url in urls.values()}
    rights = {urls[name]: {"basis": "owned", "evidence": "Test fixture"}
              for name in ("approved", "duplicate", "blocked")}
    manifest = {"version": 1, "images": {}}
    manifest_path = tmp_path / "manifest.json"
    archive_images.update_manifest(manifest, entries, [], rights)
    original = b"same original for both URLs"
    digest = hashlib.sha256(original).hexdigest()
    calls = []

    class FakeCapture:
        def __init__(self, contact):
            assert contact == "archivist@example.org"

        def fetch(self, url):
            calls.append(url)
            if url == urls["blocked"]:
                return {"status": "blocked", "http_status": 403}
            return {"status": "saved", "data": original, "sha256": digest}

    monkeypatch.setattr(archive_images, "Capture", FakeCapture)
    archive_images.capture_pending(tmp_path, manifest_path, manifest, "archivist@example.org", False)
    persisted = archive_images.read_json(manifest_path, {})
    archive_images.capture_pending(tmp_path, manifest_path, persisted, None, False)
    assert sorted(calls) == sorted(urls[name] for name in ("approved", "duplicate", "blocked"))
    blob = archive_images.blob_path(tmp_path, digest)
    assert list((tmp_path / "objects").glob("*/*")) == [blob]
    archive_images.verify(tmp_path, persisted)

    # A requested local backup saves public originals without claiming reuse rights.
    archive_images.capture_pending(tmp_path, manifest_path, persisted, "archivist@example.org",
                                   False, local_backup=True)
    assert calls[-1] == urls["unreviewed"]
    record = persisted["images"][urls["unreviewed"]]
    assert record["rights"] == {"basis": "unknown"}
    assert record["result"]["capture_mode"] == "local-backup"
    assert list((tmp_path / "objects").glob("*/*")) == [blob]

    redirect = "https://cdn.example.org/original.png"
    record["result"] = {"status": "redirect-review", "location": redirect}
    blocked_url = "https://forum.example/blocked.png"
    persisted["images"][blocked_url] = {
        "listed": True,
        "rights": {"basis": "unknown"},
        "result": {"status": "redirect-review", "location": "https://blocked.example/other"},
    }
    archive_images.capture_pending(tmp_path, manifest_path, persisted, "archivist@example.org",
                                   False, local_backup=True, retry_redirects=True)
    assert calls[-1] == redirect
    assert record["result"]["capture_url"] == redirect
    assert persisted["images"][blocked_url]["result"]["status"] == "redirect-review"

    blob.write_bytes(b"corrupted")
    with pytest.raises(ValueError, match="corrupted"):
        archive_images.verify(tmp_path, persisted)

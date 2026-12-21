"""Publish an export from a staged manifest (Task 19).

`export_all` renders every page, report and page model into staging directories beside `wiki/` and `data/model/`.
Before anything moves, `validate` checks the staged set as a whole: generated headers, JSON and CSV that parse, each
generation's supporting files, a page for every page model, local links (including curated guide paths) that resolve,
nothing written into a curated section, and no withheld text in public output. The public output is the staged
wiki files; any future search index must be built from them or staged beside them so this check covers it.

`publish` then writes `data/publish/pending.json` (the manifest it is about to apply), moves the page models, moves the
wiki, deletes what the export no longer produces, writes `data/publish/manifest.json` and removes the pending file.
The wiki moves last, so a stop while models move leaves the wiki whole; a stop at any point deletes no page; and
until a later export completes, `check_published` reports the interrupted publish. qa also uses the manifest to refuse
a generated file that was edited by hand, lost its header or went missing."""
from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import re
from pathlib import Path
from typing import Callable, Iterable

PUBLISH_DIR = "publish"         # under data/: private
MANIFEST = "manifest.json"
PENDING = "pending.json"
SUPPORTING = ("index.md", "dtc_table.csv", "parts_diagrams.md", "interchange.md", "sources.json",
              "pending_verification.md", "open_questions.md")
TOP_LEVEL = ("index.md", "open_questions.md")
SHINGLE = 8   # a withheld text is matched on runs of this many words; shorter texts are too generic to test

_LINK = re.compile(r"\]\(([^)\s]+)\)")
_WORD = re.compile(r"[a-z0-9]+")


class PublishError(RuntimeError):
    def __init__(self, problems: list[str]):
        super().__init__(f"{len(problems)} problem(s) in the staged export, nothing published: " + "; ".join(problems[:5]))
        self.problems = problems


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _tree(base: Path) -> dict[str, str]:
    return {p.relative_to(base).as_posix(): digest(p) for p in sorted(base.rglob("*")) if p.is_file()} if base.exists() else {}


def build_manifest(staged: Path, staged_models: Path) -> dict:
    """Exact content hashes of everything an export publishes, wiki pages and page models."""
    return {"format": 1, "wiki": _tree(staged), "models": _tree(staged_models)}


def _words(text: str) -> list[str]:
    return _WORD.findall(text.lower())


def withheld_leaks(public: dict[str, str], withheld: Iterable[str], published: Iterable[str]) -> list[str]:
    """Public files that contain a withheld text (SHINGLE words or more), unless a published item says the same:
    two sources can make the same claim, and one may pass where the other did not."""
    index: dict[str, set[tuple[str, ...]]] = {}
    for text in withheld:
        w = tuple(_words(text))
        if len(w) >= SHINGLE:
            index.setdefault(" ".join(w[:SHINGLE]), set()).add(w)
    if not index:
        return []
    firsts = {k.split(" ", 1)[0] for k in index}

    def hits(text: str) -> set[tuple[str, ...]]:
        w = _words(text)
        found = set()
        for i, word in enumerate(w):
            if word in firsts:
                for candidate in index.get(" ".join(w[i:i + SHINGLE]), ()):
                    if tuple(w[i:i + len(candidate)]) == candidate:
                        found.add(candidate)
        return found

    excused = set().union(*(hits(t) for t in published)) if published else set()
    out = []
    for rel, text in sorted(public.items()):
        leaked = hits(text) - excused
        if leaked:
            out.append(f"{rel}: contains withheld text ({len(leaked)} item(s), e.g. '{' '.join(sorted(leaked)[0][:SHINGLE])} ...')")
    return out


def validate(staged: Path, staged_models: Path, live_wiki: Path, generations: Iterable[str], *, header: str,
             curated_dir: str, withheld: Iterable[str] = (), published: Iterable[str] = ()) -> list[str]:
    """Every problem with the staged export taken as a whole; empty means it may publish."""
    gens = list(generations)
    problems: list[str] = []
    files = sorted(p for p in staged.rglob("*") if p.is_file())
    public: dict[str, str] = {}
    for f in files:
        rel = f.relative_to(staged)
        name = rel.as_posix()
        if curated_dir in rel.parts[:2]:
            problems.append(f"{name}: writes into the curated section")
        text = f.read_text(encoding="utf-8", errors="replace")
        public[name] = text
        if f.suffix == ".md" and not text.startswith(header):
            problems.append(f"{name}: missing the generated header")
        elif f.suffix == ".json":
            try:
                json.loads(text)
            except ValueError:
                problems.append(f"{name}: not valid JSON")
        elif f.suffix == ".csv":
            try:
                list(csv.reader(io.StringIO(text, newline="")))
            except csv.Error:
                problems.append(f"{name}: not valid CSV")
        if f.suffix == ".md":
            problems += _broken_links(staged, live_wiki, rel, text, header)
    for gen in gens:
        problems += [f"{gen}/{n}: required supporting file missing" for n in SUPPORTING if not (staged / gen / n).is_file()]
    problems += [f"{n}: required supporting file missing" for n in TOP_LEVEL if not (staged / n).is_file()]
    for m in sorted(staged_models.rglob("*.json")) if staged_models.exists() else []:
        rel = m.relative_to(staged_models)
        try:
            json.loads(m.read_text(encoding="utf-8"))
        except ValueError:
            problems.append(f"model {rel.as_posix()}: not valid JSON")
        if len(rel.parts) == 3 and rel.parts[0] in gens and rel.parts[1] != "reports" \
                and not (staged / rel.with_suffix(".md")).is_file():
            problems.append(f"{rel.as_posix()}: page model without its page")
    problems += withheld_leaks(public, withheld, published)
    return problems


def _broken_links(staged: Path, live: Path, rel: Path, text: str, header: str) -> list[str]:
    out = []
    for target in _LINK.findall(text):
        target = target.strip("<>")
        if "://" in target or target.startswith(("#", "mailto:")):
            continue
        path = target.split("#", 1)[0]
        if not path:
            continue
        resolved = os.path.normpath(os.path.join(rel.parent.as_posix(), path))
        if (staged / resolved).exists():
            continue
        existing = live / resolved
        # only a hand-made file in wiki/ satisfies a link: a generated one there is about to be replaced or removed
        if existing.is_file() and not existing.read_text(encoding="utf-8", errors="ignore").startswith(header):
            continue
        if existing.is_dir() and not resolved.startswith(".."):
            continue
        out.append(f"{rel.as_posix()}: links to missing {resolved}")
    return out


def _atomic_write(path: Path, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(body, encoding="utf-8")
    os.replace(tmp, path)


def publish(staged: Path, staged_models: Path, wiki: Path, model_dir: Path, publish_dir: Path, manifest: dict,
            remove_stale_pages: Callable[[set[Path]], None]) -> None:
    """Apply a validated staged export. See the module docstring for the order and what a stop leaves behind."""
    pending = publish_dir / PENDING
    _atomic_write(pending, json.dumps(manifest, indent=1, sort_keys=True) + "\n")
    for rel in manifest["models"]:
        (model_dir / rel).parent.mkdir(parents=True, exist_ok=True)
        os.replace(staged_models / rel, model_dir / rel)
    for old in sorted(model_dir.rglob("*.json")) if model_dir.exists() else []:
        if old.relative_to(model_dir).as_posix() not in manifest["models"]:
            old.unlink()
    for rel in manifest["wiki"]:
        (wiki / rel).parent.mkdir(parents=True, exist_ok=True)
        os.replace(staged / rel, wiki / rel)
    remove_stale_pages({Path(rel) for rel in manifest["wiki"]})
    _atomic_write(publish_dir / MANIFEST, json.dumps(manifest, indent=1, sort_keys=True) + "\n")
    pending.unlink()


def check_published(wiki: Path, publish_dir: Path, header: str) -> list[str]:
    """qa: an interrupted publish, and any generated file that differs from what the last export wrote."""
    out = []
    if (publish_dir / PENDING).exists():
        out.append(f"{PUBLISH_DIR}/{PENDING}: an export stopped while publishing; run `xw export` again")
    path = publish_dir / MANIFEST
    if not path.exists():
        return out
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        return out + [f"{PUBLISH_DIR}/{MANIFEST}: not valid JSON"]
    for rel, expected in sorted(manifest.get("wiki", {}).items()):
        f = wiki / rel
        if not f.is_file():
            out.append(f"{rel}: published by the last export but missing")
        elif digest(f) != expected:
            if f.suffix == ".md" and not f.read_text(encoding="utf-8", errors="ignore").startswith(header):
                out.append(f"{rel}: lost its generated header (qa would skip it); generated pages are never hand-edited")
            else:
                out.append(f"{rel}: changed since the export that wrote it; generated pages are never hand-edited")
    return out

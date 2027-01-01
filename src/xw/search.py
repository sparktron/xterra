"""Offline full-text search over the last completed wiki export."""

from __future__ import annotations

import argparse
from contextlib import closing
import csv
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import re
import sqlite3
import sys

import yaml

from .config import Config
from .export import GENERATED
from .publish import MANIFEST, PENDING, PUBLISH_DIR


_SYNONYMS = (
    ("cel", "check engine light", "mil", "malfunction indicator lamp"),
    ("diff", "differential"),
    ("tcase", "t case", "transfer case"),
    ("dtc", "diagnostic trouble code"),
)
_ALTERNATIVES = {term: group for group in _SYNONYMS for term in group}
_IDENTIFIER = re.compile(
    r"\b(?:[A-Z0-9]{5}[-‐‑–]?[A-Z0-9]{5}|[BCPU][-‐‑– ]?[0-3][A-F0-9]{3})\b",
    re.IGNORECASE | re.ASCII,
)
_TERMS = re.compile(r"[^\W_]+")
_METADATA = re.compile(r"^\s*<!--\s*\r?\n---\s*\r?\n(.*?)\r?\n---\s*\r?\n-->", re.DOTALL)
_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
_LINK = re.compile(r"!?\[([^\]\n]*)\]\((?:[^()\n]|\([^()\n]*\))*\)")
_HEADING = re.compile(r"^# +(.+)$", re.MULTILINE)
_KNOWN_SECTION = re.compile(
    r"^## +Known facts[^\S\n]*\n(.*?)(?=^#{1,2} |\Z)", re.IGNORECASE | re.MULTILINE | re.DOTALL,
)
_FACTORY_REFERENCE = re.compile(r"^[ \t]*- Factory reference: (.+)$", re.MULTILINE)


class SearchError(RuntimeError):
    """Search cannot use the current publication."""


@dataclass(frozen=True)
class SearchHit:
    title: str
    path: str
    snippet: str


def _no_pending(publish_dir: Path) -> None:
    pending = publish_dir / PENDING
    if pending.exists() or pending.is_symlink():
        raise SearchError("A wiki export is pending. Search requires a completed export.")


def _published_files(wiki: Path, raw_manifest: bytes) -> dict[str, bytes]:
    try:
        manifest = json.loads(raw_manifest)
    except (ValueError, UnicodeError):
        raise SearchError("The wiki publication manifest is invalid.") from None
    if (not isinstance(manifest, dict) or type(manifest.get("format")) is not int
            or manifest["format"] != 1 or not isinstance(manifest.get("wiki"), dict)):
        raise SearchError("The wiki publication manifest has an unsupported format.")

    files = {}
    for rel, expected in manifest["wiki"].items():
        if (not isinstance(expected, str) or not re.fullmatch(r"[a-f0-9]{64}", expected)
                or any(part in ("", ".", "..") for part in rel.split("/"))
                or "\\" in rel or "\x00" in rel):
            raise SearchError("The wiki publication manifest contains an invalid file entry.")
        path = wiki / rel
        if not path.is_file() or path.resolve() != path:
            raise SearchError(f"Published wiki file {rel!r} is missing or redirected. Run `xw export` again.")
        body = path.read_bytes()
        if sha256(body).hexdigest() != expected:
            raise SearchError(f"Published wiki file {rel!r} changed. Run `xw export` again.")
        files[rel] = body
    return files


def _document(rel: str, content: bytes) -> tuple[str, str, list[int]]:
    text = content.decode("utf-8")
    path = Path(rel)
    if path.suffix == ".csv":
        rows = csv.reader(text.splitlines(keepends=True), strict=True)
        next(rows, None)  # The header does not describe any individual DTC.
        return "Diagnostic trouble codes", "\n".join(" | ".join(row) for row in rows), []

    header, _, body = text.partition("\n")
    if header.rstrip("\r") != GENERATED:
        raise SearchError(f"Published wiki file {rel!r} lacks its export header.")
    metadata = _METADATA.match(body)
    years = []
    if metadata:
        fields = yaml.safe_load(metadata[1])
        applies = fields.get("applies_to") if isinstance(fields, dict) else None
        stated = applies.get("years") if isinstance(applies, dict) else None
        if isinstance(stated, list):
            years = [value for value in stated if type(value) is int]
    body = _LINK.sub(r"\1", _COMMENT.sub(" ", body))
    heading = _HEADING.search(body)
    return (heading[1].strip() if heading else path.stem.replace("_", " ")), body, years


def _compact(token: str) -> str:
    return "".join(char for char in token.lower() if char.isalnum())


def _is_code(match: re.Match[str]) -> bool:
    return any(char.isdigit() for char in match[0])


def _match(query: str) -> str:
    query = _IDENTIFIER.sub(lambda match: _compact(match[0]) if _is_code(match) else match[0], query)
    terms = _TERMS.findall(query.lower())
    clauses = []
    while terms:
        # Prefer a complete alias phrase before matching its individual words.
        for length in range(min(3, len(terms)), 0, -1):
            phrase = " ".join(terms[:length])
            if length == 1 or phrase in _ALTERNATIVES:
                break
        alternatives = _ALTERNATIVES.get(phrase, (phrase,))
        identifier = _IDENTIFIER.fullmatch(phrase)
        if identifier and _is_code(identifier):
            split = 1 if len(phrase) == 5 else 5
            alternatives = (phrase, f"{phrase[:split]} {phrase[split:]}")
        clauses.append("(" + " OR ".join(f'"{term}"' for term in alternatives) + ")")
        del terms[:length]
    return " AND ".join(clauses)


def _known_text(parts: tuple[str, ...], body: str) -> str:
    if len(parts) >= 3 and parts[1] == "known-facts":
        return body
    return "\n".join(_KNOWN_SECTION.findall(body) + _FACTORY_REFERENCE.findall(body))


def _snippet(body_excerpt: str, known_excerpt: str) -> str:
    excerpt = known_excerpt if "\x01" in known_excerpt else body_excerpt
    return " ".join(excerpt.replace("\x01", "").split())


def _search_files(files: dict[str, bytes], match: str, generation: str,
                  category: str | None, year: int | None, limit: int) -> list[SearchHit]:
    with closing(sqlite3.connect(":memory:")) as conn:
        try:
            conn.execute("CREATE VIRTUAL TABLE pages USING fts5(title, body, known, path UNINDEXED)")
        except sqlite3.OperationalError as exc:
            if "no such module: fts5" in str(exc):
                raise SearchError("Search requires Python's SQLite library with FTS5 enabled.") from exc
            raise

        for rel, content in files.items():
            parts = Path(rel).parts
            if len(parts) < 2 or parts[0] != generation:
                continue
            if category is not None and (len(parts) < 3 or parts[1] != category):
                continue
            if Path(rel).suffix != ".md" and parts[1:] != ("dtc_table.csv",):
                continue
            if parts[1:] == ("index.md",):
                continue
            title, body, years = _document(rel, content)
            if year is not None and year not in years:
                continue
            conn.execute("INSERT INTO pages VALUES (?, ?, ?, ?)", (title, body, _known_text(parts, body), rel))

        rows = conn.execute(
            "SELECT title, path, snippet(pages, 1, char(1), '', ' … ', 28), "
            "snippet(pages, 2, char(1), '', ' … ', 28) "
            "FROM pages WHERE pages MATCH ? ORDER BY bm25(pages, 5, 1, 12), path LIMIT ?",
            (match, min(limit, len(files))),
        )
        return [SearchHit(title, rel, _snippet(body, known)) for title, rel, body, known in rows]


def search(cfg: Config, query: str, *, generation: str = "second-gen",
           category: str | None = None, year: int | None = None, limit: int = 10) -> list[SearchHit]:
    match = _match(query)
    if not match:
        raise SearchError("Enter a search term containing a letter or number.")
    if limit < 1:
        raise SearchError("The result limit must be at least one.")

    publish_dir = cfg.data_dir / PUBLISH_DIR
    manifest_path = publish_dir / MANIFEST
    _no_pending(publish_dir)
    try:
        manifest = manifest_path.read_bytes()
    except FileNotFoundError:
        raise SearchError("No wiki publication manifest found. Run `xw export` first.") from None
    files = _published_files(cfg.wiki_dir.resolve(), manifest)
    hits = _search_files(files, match, generation, category, year, limit)
    # An export writes the pending marker before moving any files and clears it last.
    # Verify that the snapshot we searched is still the completed publication.
    _no_pending(publish_dir)
    if manifest_path.read_bytes() != manifest:
        raise SearchError("The wiki publication manifest changed during search. Try again.")
    _no_pending(publish_dir)
    return hits


def _command(args: argparse.Namespace) -> int:
    try:
        cfg = Config.load(args.root)
        if args.preview:
            from .cli import projection

            cfg = projection(cfg, args.preview)
        hits = search(cfg, " ".join(args.query), generation=args.generation,
                      category=args.category, year=args.year, limit=args.limit)
    except SearchError as exc:
        print(f"Search unavailable. {exc}", file=sys.stderr)
        return 1
    except (OSError, UnicodeError, csv.Error, yaml.YAMLError, sqlite3.Error):
        print("Search could not read the published wiki or its manifest.", file=sys.stderr)
        return 1

    if not hits:
        print("No results.")
    for hit in hits:
        print(f"{hit.title} ({hit.path})\n  {hit.snippet}")
    return 0


def add_search_parser(subparsers) -> None:
    parser = subparsers.add_parser("search", help="search the completed wiki export offline")
    parser.add_argument("query", nargs="+", help="words, part numbers, or diagnostic trouble codes")
    parser.add_argument("--generation", default="second-gen", help="wiki generation (default: second-gen)")
    parser.add_argument("--category", help="topic category slug")
    parser.add_argument("--year", type=int, help="model year explicitly listed by the page")
    parser.add_argument("--limit", type=int, default=10, help="maximum results (default: 10)")
    parser.add_argument("--preview", metavar="NEW_DIRECTORY", help="search a completed export preview")
    parser.set_defaults(fn=_command)

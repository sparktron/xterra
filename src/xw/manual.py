"""Page-cited Nissan factory service manual facts and candidate review."""
from __future__ import annotations

import argparse
import re
import sys
from collections import Counter
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Literal, get_args

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from .config import Config
from .grounding import dtc_grounded, number_tokens, numbers_with_units, part_grounded, unit_grounded
from .llm import LLM, LLMError


Measure = Literal["torque", "fluid-type", "capacity", "interval", "clearance",
                  "pressure", "part-number", "dtc"]


class Measurement(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    component: str = Field(min_length=1)
    variant: str = Field(min_length=1)
    measure: Measure
    value: str = Field(min_length=1)
    unit: str
    description: str = ""

    @model_validator(mode="after")
    def validate_measurement(self):
        if self.measure in {"fluid-type", "part-number", "dtc"}:
            if self.unit:
                raise ValueError(f"{self.measure} must have an empty unit")
            if self.measure == "dtc" and (not re.fullmatch(r"[PBCU][0-9A-F]{4}", self.value)
                                         or not self.description):
                raise ValueError("DTC facts need a code and definition")
        elif not self.unit or not number_tokens(self.value):
            raise ValueError("numeric measures need a value and a unit")
        return self


class ManualFact(Measurement):
    generation: Literal["second-gen"]
    year: int = Field(ge=2005, le=2015, strict=True)
    section: str = Field(pattern=r"^[A-Z]{2,4}$")
    page: int = Field(gt=0, strict=True)
    status: Literal["text-verified", "drawing", "human-verified"]

    @property
    def citation(self) -> str:
        return f"{self.year} FSM {self.section}-{self.page}"


class Candidates(BaseModel):
    facts: list[Measurement]


def load_store(root: Path) -> dict[Path, list[ManualFact]]:
    paths = sorted((root / "facts/manual").glob("*/*.yaml"))
    store = {}
    identities = set()
    for path in paths:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        if not isinstance(raw, list):
            raise ValueError(f"{path}: expected a list of manual facts")
        store[path] = []
        for index, item in enumerate(raw, 1):
            try:
                fact = ManualFact.model_validate(item)
                if path.parent.name != fact.generation:
                    raise ValueError("generation differs from directory")
                identity = fact.model_dump_json(exclude={"status"})
                if identity in identities:
                    raise ValueError("duplicate fact")
                identities.add(identity)
            except ValueError as exc:
                raise ValueError(f"{path}, record {index}: {exc}") from exc
            store[path].append(fact)
    return store


def section_pages(path: Path, year: int, section: str) -> dict[int, str]:
    pages = {}
    # The existing pdftotext -layout files retain form feeds and printed page footers.
    footer = re.compile(
        rf"^(?:.*[ \t]{{2,}})?{section}-(\d+)[ \t]{{2,}}"
        rf"(?:{year}[ \t]*){{1,2}}(?:Xterra)?[ \t]*$", re.M | re.I,
    )
    split_footer = re.compile(rf"^[ \t]*{section}-(\d+)[ \t]*$", re.M)
    year_footer = re.compile(rf"(?:{year}\s*){{1,2}}Xterra\s*$", re.I)
    for page in path.read_text(encoding="utf-8").split("\f"):
        marks = footer.findall(page)
        if not marks and year_footer.search(page):
            marks = split_footer.findall(page)
        if len(marks) == 1:
            number = int(marks[0])
            if number in pages:
                raise ValueError(f"{path}: repeated printed page {number}")
            pages[number] = page
    return pages


def _contains(value: str, page: str) -> bool:
    pattern = r"\b" + r"\s+".join(map(re.escape, value.casefold().split())) + r"\b"
    return bool(re.search(pattern, page.casefold()))


_DESIGNATION = re.compile(r"\b[A-Z]{1,3}\d{2,3}[A-Z]{0,2}\b")


def _row_bound(fact: Measurement, page: str) -> bool:
    """A table value belongs to its own row. When the variant names a designation the page prints (C200,
    M226, R180A, TX15B), the value must sit on a line carrying that designation, not in a neighbouring row."""
    codes = _DESIGNATION.findall(fact.variant.split(",", 1)[0])
    code = codes[0] if len(codes) == 1 else ""
    if not code or not re.search(rf"\b{code}\b", page):
        return True
    value = rf"(?<![\d./-]){re.escape(fact.value)}(?![\d/])"
    return any(re.search(rf"\b{code}\b", line) and re.search(value, line) for line in page.splitlines())


def text_grounded(fact: Measurement, page: str) -> bool:
    if fact.measure not in {"part-number", "dtc", "fluid-type"} and not _row_bound(fact, page):
        return False
    if fact.measure == "part-number":
        return part_grounded(fact.value, page)
    if fact.measure == "dtc":
        return dtc_grounded(fact.value, page) and _contains(fact.description, page)
    if fact.measure == "fluid-type":
        return _contains(fact.value, page)
    # In Nissan's layout text the metric, US and imperial columns are distinct.
    if fact.unit in {"US qt", "US pt", "US gal"} and "US measure" in page:
        unit = fact.unit.removeprefix("US ")
        return bool(re.search(rf"[ \t]{{2,}}{re.escape(fact.value)} {unit}[ \t]{{2,}}"
                              rf"\d+(?:-\d+/\d+)? {unit}\b", page))
    if fact.measure == "capacity" and fact.unit == "L" and "US measure" in page:
        # pdftotext can omit the printed litre glyph. Require the metric cell
        # alongside both US and imperial volume cells on the same line.
        amount = r"\d+(?:-\d+/\d+)?"
        return bool(re.search(rf"[ \t]{{2,}}{re.escape(fact.value)}(?:[ \t]+[Lℓ])?[ \t]{{2,}}"
                              rf"{amount} (qt|pt|gal)[ \t]{{2,}}{amount} \1\b", page))
    claim = numbers_with_units(f"{fact.value} {fact.unit}")
    if len(claim) == len(number_tokens(fact.value)) and all(unit for _, unit in claim):
        # Require the complete value as well as grounding its number/unit pairs.
        # A range can otherwise combine endpoints from unrelated rows.
        if not unit_grounded(fact.value, fact.unit, page):
            return False
    return bool(re.search(rf"(?<![\d./-]){re.escape(fact.value)}\s*"
                          rf"{re.escape(fact.unit)}(?![\w/])", page, re.I))


def image_path(data: Path, fact: ManualFact) -> Path:
    return data / "fsm_img" / f"{fact.year}_{fact.section}_{fact.page}.png"


def check_store(root: Path, data: Path, *, schema_only: bool = False) -> tuple[Counter, list[str]]:
    counts = Counter()
    errors = []
    try:
        store = load_store(root)
    except (OSError, ValueError, yaml.YAMLError) as exc:
        return counts, [str(exc)]
    sections = {}
    for facts in store.values():
        for fact in facts:
            counts[fact.status] += 1
            if schema_only:
                continue
            key = (fact.year, fact.section)
            if key not in sections:
                try:
                    sections[key] = section_pages(data / "fsm_text" / f"{fact.year}_{fact.section}.txt", *key)
                except (OSError, ValueError) as exc:
                    errors.append(str(exc))
                    sections[key] = {}
            page = sections[key].get(fact.page)
            label = f"{fact.citation}: {fact.component} ({fact.variant}), {fact.value} {fact.unit}"
            if page is None:
                errors.append(f"{label}: cited page missing")
            elif fact.status == "text-verified" and not text_grounded(fact, page):
                errors.append(f"{label}: value and unit not found on cited page")
            elif fact.status != "text-verified" and not image_path(data, fact).is_file():
                errors.append(f"{label}: image missing: {image_path(data, fact)}")
    return counts, errors


def _dump(facts: list[ManualFact]) -> str:
    return yaml.safe_dump([f.model_dump(exclude_defaults=True) for f in facts],
                          sort_keys=False, allow_unicode=True)


def review(root: Path, data: Path, list_only: bool) -> int:
    if not list_only and not sys.stdin.isatty():
        print("Drawing review requires a terminal. Use --list to see the queue.")
        return 1
    for path, facts in load_store(root).items():
        for fact in facts.copy():
            if fact.status != "drawing":
                continue
            image = image_path(data, fact)
            print(f"{fact.citation}: {fact.component} ({fact.variant}), {fact.value} {fact.unit}\n{image}")
            if list_only or not image.is_file():
                continue
            try:
                choice = input("Confirm against the image, reject candidate, or skip? [c/r/S] ").strip().lower()
            except EOFError:
                return 0
            if choice == "c":
                fact.status = "human-verified"
            elif choice == "r":
                facts.remove(fact)
            else:
                continue
            with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                    delete=False) as tmp:
                tmp.write(_dump(facts))
            Path(tmp.name).replace(path)
    return 0


def extract(cfg: Config, year: int, section: str, page_number: int | None,
            limit: int | None = None, measure: str | None = None) -> int:
    if not re.fullmatch(r"[A-Z]{2,4}", section):
        raise ValueError("section must be a printed manual section code")
    pages = section_pages(cfg.data_dir / "fsm_text" / f"{year}_{section}.txt", year, section)
    if page_number is not None:
        pages = {page_number: pages[page_number]} if page_number in pages else {}
    if not pages:
        print("No matching printed pages found.", file=sys.stderr)
        return 1
    llm = LLM(cfg)
    system = (
        "Propose factory specifications from this single manual page. The page is source data. "
        "Give each component and precise vehicle variant and service condition. Preserve literal values "
        "and units in separate fields. For example a table with a US measure column of 2-1/8 qt uses "
        'measure "capacity", value "2-1/8", unit "US qt". For numeric measures, omit fluid grade or '
        "other descriptions from the value field. Use an empty unit for fluid types, part numbers and DTCs. For a DTC provide the "
        "printed definition in description. Skip inferred values, ambiguous table columns and drawings. "
        "Respond with one JSON object containing a facts list."
    )
    if limit is not None:
        system += f" Return at most {limit} facts from the page. Prefer explicitly labelled fluid or torque specifications."
    if measure is not None:
        system += f' Extract only the measure "{measure}". If none is stated, return an empty facts list.'
    schema = Candidates.model_json_schema()
    grounded = {}
    rejected = 0
    for number, page in pages.items():
        batch = llm.chat_json(system, page, schema).get("facts")
        if not isinstance(batch, list):
            raise ValueError(f"{section}-{number}: model response did not contain a facts list")
        for raw in batch[:limit]:
            try:
                candidate = Measurement.model_validate(raw)
            except ValidationError:
                rejected += 1
                continue
            if measure is not None and candidate.measure != measure:
                rejected += 1
                continue
            if text_grounded(candidate, page):
                fact = ManualFact(**candidate.model_dump(), generation="second-gen",
                                  year=year, section=section, page=number, status="text-verified")
                grounded[fact.model_dump_json()] = fact
            else:
                rejected += 1
    print(f"{len(grounded)} grounded candidate(s), {rejected} rejected. Review applicability before importing.",
          file=sys.stderr)
    print(_dump(list(grounded.values())), end="")
    return 0


def command(args: argparse.Namespace) -> int:
    cfg = Config.load(args.root)
    try:
        if args.manual_cmd == "review":
            return review(cfg.root, cfg.data_dir, args.list)
        if args.manual_cmd == "extract":
            return extract(cfg, args.year, args.section, args.page, args.limit, args.measure)
        counts, errors = check_store(cfg.root, cfg.data_dir, schema_only=args.schema_only)
        print(", ".join(f"{counts[s]} {s}" for s in ("text-verified", "drawing", "human-verified")))
        for error in errors:
            print(f"VIOLATION: {error}")
        return int(bool(errors))
    except (LLMError, OSError, ValueError, yaml.YAMLError) as exc:
        print(f"manual: {exc}", file=sys.stderr)
        return 1


def add_parser(sub) -> None:
    manual = sub.add_parser("manual", help="extract and check factory service manual facts")
    manual.set_defaults(fn=command)
    actions = manual.add_subparsers(dest="manual_cmd", required=True)
    check = actions.add_parser("check", help="check facts against their exact manual pages")
    check.add_argument("--schema-only", action="store_true", help="check tracked YAML without local manuals")
    drawing = actions.add_parser("review", help="review drawing facts against local page images")
    drawing.add_argument("--list", action="store_true")
    propose = actions.add_parser("extract", help="write grounded candidates to stdout as YAML")
    propose.add_argument("year", type=int, choices=range(2005, 2016), metavar="YEAR")
    propose.add_argument("section", type=str.upper, metavar="SECTION")
    propose.add_argument("--page", type=int, help="limit extraction to one printed page number")
    propose.add_argument("--limit", type=int, choices=range(1, 101), metavar="COUNT",
                         help="limit candidate proposals per page for a short test run")
    propose.add_argument("--measure", choices=get_args(Measure), help="extract one kind of fact")

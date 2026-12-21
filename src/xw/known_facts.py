"""Generate factory reference tables from the structured manual store."""
from __future__ import annotations

import hashlib
import json
import re
from decimal import Decimal
from pathlib import Path

from .manual import ManualFact, load_store
from .spec_compare import application, compare, identify, numeric

DIRECTORY = "known-facts"
TABLES = {"torque": "Torque specifications", "fluids": "Fluids and capacities",
          "trouble-codes": "Factory trouble codes"}
CONVERSIONS = {"N·m": ("ft-lb", Decimal("0.737562149")),
               "ft-lb": ("N·m", Decimal("1.355817948")),
               "US qt": ("L", Decimal("0.946352946")),
               "US pt": ("L", Decimal("0.473176473")),
               "L": ("US qt", Decimal("1.056688209"))}


def _alternative(fact: ManualFact) -> str:
    pair = CONVERSIONS.get(fact.unit)
    value = numeric(fact.value)
    if pair and value is not None:
        unit, factor = pair
        return f"≈ {value * factor:.2f} {unit}"
    return ""


def sections(root: Path) -> dict[str, dict[str, list[ManualFact]]]:
    result: dict[str, dict[str, list[ManualFact]]] = {}
    for path, facts in load_store(root).items():
        if not re.fullmatch(r"[a-z][a-z0-9-]*", path.stem) or path.stem in {"index", *TABLES}:
            raise ValueError(f"Invalid or reserved manual system file name: {path.name}")
        if facts:
            result.setdefault(path.parent.name, {})[path.stem] = facts
    return result


def cell(value: str) -> str:
    return value.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace("|", "&#124;").replace("\n", " ")


def render(systems: dict[str, list[ManualFact]], generated: str) -> dict[str, str]:
    facts = [fact for group in systems.values() for fact in group]
    tables = {slug: (slug.replace("-", " ").title(), group) for slug, group in systems.items()}
    if facts:
        tables.update({
            "torque": (TABLES["torque"], [f for f in facts if f.measure == "torque"]),
            "fluids": (TABLES["fluids"], [f for f in facts if f.measure in {"fluid-type", "capacity"}]),
            "trouble-codes": (TABLES["trouble-codes"], [f for f in facts if f.measure == "dtc"]),
        })
    intro = [generated, "# Known facts", "", "[Generation home](../index.md)", "",
             "Factory service manual coverage is limited to the pages and model years listed here.",
             "Converted values are approximate. Use the manual's stated value for service work.", ""]
    files = {}
    for slug, (title, group) in sorted(tables.items()):
        intro.append(f"- [{title}]({slug}.md) · [JSON]({slug}.json)")
        lines = [generated, f"# {title}", "", "[Known facts](index.md)", "",
                 "| Component | Measure | Manual value | Approximate conversion | Model year | Variant | Citation |",
                 "|---|---|---|---|---|---|---|"]
        records = []
        for fact in sorted(group, key=lambda f: (f.component.casefold(), f.measure, f.year, f.variant, f.value)):
            result = fact.model_dump()
            result["citation"] = fact.citation
            if fact.status == "drawing":
                value = "Drawing pending human review"
                alternate = ""
                # The candidate remains in the review queue until a person confirms the drawing.
                result.update(value=None, unit=None, description="")
            else:
                value = f"{fact.value} {fact.unit}".strip()
                if fact.description:
                    value += f" — {fact.description}"
                alternate = _alternative(fact)
            result["conversion"] = alternate or None
            records.append(result)
            line = (fact.component, fact.measure, value, alternate, str(fact.year), fact.variant, fact.citation)
            lines.append("| " + " | ".join(map(cell, line)) + " |")
        if not records:
            lines.extend(["", "_No factory facts in the store for this table yet._"])
        files[f"{slug}.md"] = "\n".join(lines) + "\n"
        files[f"{slug}.json"] = json.dumps(records, ensure_ascii=False, indent=2) + "\n"
    if not tables:
        intro.append("_No factory facts in the store for this generation yet._")
    files["index.md"] = "\n".join(intro) + "\n"
    return files


def check_output(directory: Path, expected: dict[str, str]) -> list[str]:
    errors = []
    for name, text in expected.items():
        path = directory / name
        if not path.is_file() or path.read_text(encoding="utf-8") != text:
            errors.append(f"{path}: missing or differs from factory manual store")
    for path in sorted(directory.glob("*")):
        if path.suffix in {".md", ".json"} and path.name not in expected:
            errors.append(f"{path}: unexpected factory reference output")
    return errors


NOTES = "facts/references/comparison-notes.json"
DEFAULT_NOTE = "No applicable factory specification has been mapped."
# What each kind of note judged. A note applies only while its input is unchanged.
NOTE_INPUTS = {"pending": ("topic", "item", "value", "url"),
               "torque-cell": ("source", "section", "item", "value", "unit", "context", "candidate"),
               "torque-section": ("section",)}


def note_hash(kind: str, value: dict) -> str:
    fields = {name: value.get(name) for name in NOTE_INPUTS[kind]}
    text = json.dumps({"kind": kind, "input": fields}, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def note_entry(kind: str, value: dict, **fields) -> dict:
    """A reviewed note: who or what it rests on (`basis`), the input it judged, and that input's hash."""
    data = {name: value.get(name) for name in NOTE_INPUTS[kind]}
    return {"kind": kind, "input": data, "input_sha256": note_hash(kind, data), **fields}


def load_notes(root: Path) -> dict[str, dict]:
    """Reviewed comparison notes, by input hash. Each needs a basis (a citation or the review it records), and
    its stored input must still hash to `input_sha256`, so a hand-edited input cannot carry an old judgement."""
    path = root / NOTES
    if not path.is_file():
        return {}
    notes = {}
    for index, entry in enumerate(json.loads(path.read_text(encoding="utf-8"))["notes"], 1):
        kind = entry.get("kind")
        if kind not in NOTE_INPUTS:
            raise ValueError(f"{path}, note {index}: unknown kind {kind!r}")
        if not str(entry.get("basis", "")).strip():
            raise ValueError(f"{path}, note {index}: a note needs a basis")
        if not isinstance(entry.get("input"), dict) or note_hash(kind, entry["input"]) != entry.get("input_sha256"):
            raise ValueError(f"{path}, note {index}: input does not match input_sha256")
        if entry["input_sha256"] in notes:
            raise ValueError(f"{path}, note {index}: duplicate input")
        notes[entry["input_sha256"]] = entry
    return notes


def _split(display: str) -> tuple[str, str]:
    match = re.fullmatch(r"\s*(\d+(?:\.\d+)?(?:[ -]\d+/\d+)?)\s*(.*?)\s*", display)
    return (match[1].replace(" ", "-") if match and "/" in match[1] else match[1], match[2]) if match else (display, "")


def compare_pending(items: list[dict], systems: dict[str, list[ManualFact]],
                    applicability: dict[int, tuple[list[int], list[str]]],
                    notes: dict[str, dict] | None = None) -> list[dict]:
    """Compare pending safety values with the store through `spec_compare`, the rule the pages use. Every claim
    behind an item must state an applicable year and engine; one that does not leaves the item unproven."""
    comparisons = []
    manual = [f for facts in systems.values() for f in facts if f.status != "drawing"]
    for item in items:
        result = {key: item[key] for key in ("topic", "item", "value", "url")}
        note = (notes or {}).get(note_hash("pending", item))
        result.update(status="insufficient evidence", detail=note["note"] if note else DEFAULT_NOTE, manual=[])
        value, unit = _split(item["value"])
        scopes = [applicability.get(fid, ([], [])) for fid, _ in item.get("keys", [])]
        keys = [identify(item["item"], "", "", tuple(sorted(set(years))), list(engines), manual)
                for years, engines in scopes]
        # The factory rows the item names are shown even when the reports state no year.
        named = application(item["item"], "", "", sorted({e for _, engines in scopes for e in engines}), manual)
        if named:
            result["manual"] = [{"citation": f.citation, "variant": f.variant, "value": f"{f.value} {f.unit}"}
                                for f in manual if (f.component, f.measure, f.variant) == named]
        if not result["manual"]:
            comparisons.append(result)
            continue
        outcomes = {compare(key, value, unit, manual)[0] for key in keys} if keys else {"not in manual"}
        if outcomes == {"matches manual"}:
            result.update(status="matches manual", detail="Model year, variant and service condition match.")
        elif outcomes == {"conflicts with manual"}:
            result.update(status="conflicts with manual", detail="Forum and factory values differ.")
        elif not note:
            result["detail"] = ("Factory reference found. The source does not establish the applicable model year "
                                "and variant for every report.")
        comparisons.append(result)
    return comparisons


def comparison_report(rows: list[dict], generated: str) -> str:
    counts = {status: sum(row["status"] == status for row in rows) for status in
              ("matches manual", "conflicts with manual", "insufficient evidence")}
    lines = [generated, "# Pending safety values and factory evidence", "",
             "[Generation home](index.md) · [Known facts](known-facts/index.md) · [Pending verification](pending_verification.md)",
             "", "This review covers the pending-verification queue. A comparison confirms a match or conflict only when "
             "the source establishes the applicable year and vehicle variant.", "",
             "| Matches | Conflicts | Insufficient evidence |", "|---:|---:|---:|",
             "| " + " | ".join(map(str, counts.values())) + " |", "",
             "| Topic | Forum claim | Conclusion | Factory reference | Forum source |",
             "|---|---|---|---|---|"]
    for row in rows:
        evidence = "; ".join(f"{m['value']}, {m['variant']} ({m['citation']})" for m in row["manual"])
        status = row["status"]
        if status == "conflicts with manual":
            status = "**CONFLICTS WITH MANUAL**"
        fields = (row["topic"], f"{row['item']}: {row['value']}", f"{status}. {row['detail']}", evidence, row["url"])
        lines.append("| " + " | ".join(map(cell, fields)) + " |")
    return "\n".join(lines) + "\n"

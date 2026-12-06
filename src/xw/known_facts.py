"""Generate factory reference tables from the structured manual store."""
from __future__ import annotations

import json
import re
from decimal import Decimal
from pathlib import Path

from .manual import ManualFact, load_store

DIRECTORY = "known-facts"
TABLES = {"torque": "Torque specifications", "fluids": "Fluids and capacities",
          "trouble-codes": "Factory trouble codes"}
CONVERSIONS = {"N·m": ("ft-lb", Decimal("0.737562149")),
               "ft-lb": ("N·m", Decimal("1.355817948")),
               "US qt": ("L", Decimal("0.946352946")),
               "US pt": ("L", Decimal("0.473176473")),
               "L": ("US qt", Decimal("1.056688209"))}


def numeric(value: str) -> Decimal | None:
    if re.fullmatch(r"\d+(?:\.\d+)?", value):
        return Decimal(value)
    mixed = re.fullmatch(r"(\d+)[ -](\d+)/(\d+)", value)
    if mixed and int(mixed[3]):
        return Decimal(mixed[1]) + Decimal(mixed[2]) / Decimal(mixed[3])
    return None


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


_OIL_ITEMS = {
    "oil capacity with filter": "VQ40DE, drain and refill with filter change",
    "oil capacity without filter": "VQ40DE, drain and refill without filter change",
}
_OWNER_REPORTS = {
    "new fluid capacity per bucket": "Fluid used in a service procedure; the manual table is total transmission capacity.",
    "drain and refill torque": "The author describes a torque used with sealant. The applicable factory plug specification needs its own evidence.",
}


def _review_note(item: dict) -> str:
    name = item["item"].casefold()
    url = item["url"].rstrip("/")
    if url == "https://www.xterranation.org/index.php?threads/rear-diff-question.7116":
        if name == "axle family classification" and item["value"] == "D60 variant":
            return "The same forum author later retracted the D60 identification. No factory classification is available in the store."
        if "strength" in item["topic"].casefold() or "failure" in name:
            return "The source discusses relative strength or failures. The store has no applicable factory comparison."
        return "The thread discusses axle identifiers, fitment and model-year differences. The store covers axle fluid capacities."
    if url == "https://www.xterranation.org/index.php?threads/fuel-mielage-on-the-pro-4x-vs-2nd-gen-2wd.566" and "fuel light trigger" in name:
        return "Forum estimates vary by driving conditions. The store has no factory low-fuel warning threshold."
    if url == "https://www.xterranation.org/index.php?threads/complete-front-rear-titan-swap.9928":
        return "Describes a Titan donor component or a modified build. A stock Xterra specification cannot confirm it."
    if url == "https://www.xterranation.org/index.php?threads/rear-diff-covers.5338" and name == "btf fill plug size":
        return "The source gives an uncertain socket size for an aftermarket cover. The stock manual does not establish its size."
    return _OWNER_REPORTS.get(name, "No applicable factory specification has been mapped.")


def compare_pending(items: list[dict], systems: dict[str, list[ManualFact]],
                    applicability: dict[int, tuple[list[int], list[str]]]) -> list[dict]:
    comparisons = []
    manual = [f for facts in systems.values() for f in facts if f.status != "drawing"]
    for item in items:
        name = item["item"].casefold()
        result = {key: item[key] for key in ("topic", "item", "value", "url")}
        result.update(status="insufficient evidence", detail=_review_note(item), manual=[])
        if name in _OIL_ITEMS and item["topic"].casefold().endswith("fluids and capacities"):
            candidates = [f for f in manual if f.component == "Engine oil" and f.measure == "capacity"
                          and f.variant == _OIL_ITEMS[name] and f.unit == "US qt"]
            raw = re.fullmatch(r"(\d+(?:\.\d+|[ -]\d+/\d+)?)\s*(?:US\s*)?qts?", item["value"], re.I)
            observed = numeric(raw[1]) if raw else None
            if candidates and observed is not None:
                scope = [applicability.get(fid, ([], [])) for fid, _ in item.get("keys", [])]
                applicable = [f for f in candidates if scope and all(
                    years == [f.year] and {e.upper() for e in engines} == {"VQ40DE"} for years, engines in scope)]
                result["manual"] = [{"citation": f.citation, "variant": f.variant, "value": f"{f.value} {f.unit}"}
                                    for f in (applicable or candidates)]
                if applicable and all(observed == numeric(f.value) for f in applicable):
                    result.update(status="matches manual", detail="Model year, engine and filter condition match.")
                elif applicable and all(observed != numeric(f.value) for f in applicable):
                    result.update(status="conflicts with manual", detail="Forum and factory capacities differ.")
                elif not applicable and all(observed == numeric(f.value) for f in candidates):
                    result["detail"] = "The number agrees with the listed manual value. The post does not establish the applicable model year and engine."
                else:
                    result["detail"] = "Factory reference found. Applicability or the specification still needs clarification."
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

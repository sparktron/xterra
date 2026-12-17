"""Read-only secondary torque reference; never contributes to factory or safety gates."""
from pathlib import Path
import json
import re

from .known_facts import cell, load_notes, note_hash
from .spec_compare import equivalent

_FILE = "facts/references/xterra-torque-sheet.json"
_TORQUE = re.compile(r"(\d+(?:\.\d+)?(?:-\d+(?:\.\d+)?)?)\s*(ft|in)-lbs?\b", re.I)
# Explicit candidate mappings only. A matching number is not proof of applicability.
_ALIASES = {
    "engine oil drain plug": "Engine oil pan drain plug",
    "oil drain plug": "Engine oil pan drain plug",
    "wheel lug nuts": "Wheel lug nuts",
    "lug nut": "Wheel lug nuts",
}


def records(snapshot):
    for tab in snapshot["tabs"]:
        if tab["title"] == "List of fasteners":
            for n, row in enumerate(tab["rows"][1:], 2):
                if len(row) < 7 or not row[2] or not row[6]:
                    continue
                yield dict(section=row[1], item=row[2], year=row[0] or "",
                           value=str(row[6]), unit="ft-lb", reference=row[7] if len(row)>7 else "",
                           source=f"G{n}", gid=tab["gid"], context="")
        elif tab["title"] == "Torque Settings":
            sections = {}
            for n, row in enumerate(tab["rows"], 1):
                for col, raw in enumerate(row):
                    if not raw:
                        continue
                    matches = list(_TORQUE.finditer(raw))
                    if not matches:
                        if raw.endswith(":") or col == 2:
                            sections[col] = raw.rstrip(":")
                        continue
                    for i, match in enumerate(matches):
                        item = raw[:matches[0].start()].rstrip(" .:")
                        if i:
                            item += " — " + raw[matches[i-1].end():match.start()].strip(" .:")
                        yield dict(section=sections.get(col, ""), item=item, year="",
                                   value=match[1], unit=match[2].lower()+"-lb", reference="",
                                   source=f"{chr(65+col)}{n}", gid=tab["gid"], context=raw)


def cell_input(row: dict, candidate: dict) -> dict:
    """What a reviewed note about one spreadsheet cell and one drawing candidate judged."""
    return {"source": row["source"], "section": row["section"], "item": row["item"], "value": row["value"],
            "unit": row["unit"], "context": row["context"],
            "candidate": {name: candidate.get(name) for name in ("value", "unit", "citation")}}


def report(root: Path, systems, generated):
    path = root / _FILE
    if not path.is_file():
        return {}
    snapshot = json.loads(path.read_text(encoding="utf-8"))
    manual = [f for group in systems.values() for f in group
              if f.measure == "torque" and f.status != "drawing"]
    diagram_path = root / "facts/references/torque-diagram-review.json"
    diagrams = json.loads(diagram_path.read_text()) if diagram_path.is_file() else {}
    notes = load_notes(root)
    rows = []
    for row in records(snapshot):
        name = row["item"].strip().lower()
        canonical = _ALIASES.get(name, name).casefold()
        candidates = [f for f in manual if f.component.casefold() == canonical]
        value = re.fullmatch(r"(\d+(?:\.\d+)?)\s*(?:lb)?", row["value"])
        row["manual"] = [dict(value=f.value, unit=f.unit, citation=f.citation, variant=f.variant)
                         for f in candidates]
        # The factory store and the drawing candidates are compared separately and never overwrite each other.
        factory = "Investigate — no mapped factory record"
        if candidates and value:
            agrees = all(equivalent((value[1], row["unit"]), (f.value, f.unit)) for f in candidates)
            factory = ("Candidate numeric agreement" if agrees else "Potential discrepancy")
            factory += " — applicability unverified"
            if row["year"] and not any(str(f.year) == str(row["year"]) for f in candidates):
                factory += " (different model year)"
        row["factory_comparison"] = factory
        key = row["source"] + (":" + row["value"] if row["source"] == "A111" else "")
        row["diagram_candidates"] = [dict(c) for c in diagrams.get(key, [])]
        comparisons = []
        for candidate in row["diagram_candidates"]:
            note = notes.get(note_hash("torque-cell", cell_input(row, candidate)))
            if note:
                result = note["comparison"]
                candidate["basis"] = note["basis"]
            elif candidate["value"] == "Not specified":
                result = "Not specified"
            else:
                sheet_value = re.sub(r"\s*lb$", "", row["value"]).strip()
                result = ("Numeric match" if equivalent((sheet_value, row["unit"]), (candidate["value"], candidate["unit"]))
                          else "Potential discrepancy")
            candidate["comparison"] = result
            comparisons.append(result)
        row["drawing_comparison"] = (" / ".join(dict.fromkeys(comparisons)) + " — human review pending"
                                     if comparisons else "")
        label = notes.get(note_hash("torque-section", row))
        row["label_note"] = label["note"] if label else ""
        row["status"] = "; ".join(filter(None, [row["drawing_comparison"] or factory, row["label_note"]]))
        row["url"] = f'{snapshot["url"]}#gid={row["gid"]}&range={row["source"]}'
        rows.append(row)
    lines = [generated, "# Secondary torque reference — investigation queue", "",
             "[Known facts](index.md)", "",
             "**[Unverified] Secondary spreadsheet; not an approved service specification.**",
             "The factory manual takes precedence. Numeric agreement alone does not establish model-year, variant or fastener applicability.",
             "Investigate discrepancies against the original manual page, thread condition, lubrication, replacement requirements and tightening sequence. Do not substitute a DIY torque on this evidence alone.",
             "", f'Snapshot modified: {snapshot["modified_time"]}.', "",
             "Store comparisons use the page-cited factory store. Drawing candidates are unconfirmed readings of "
             "manual drawings, compared separately and pending human review.", "",
             "| Section | Fastener | Sheet value | Stated year | Source | Factory store | Store comparison "
             "| Drawing candidate | Drawing comparison |",
             "|---|---|---|---|---|---|---|---|---|"]
    for row in rows:
        factory = "; ".join(f'{f["value"]} {f["unit"]} ({f["citation"]}; {f["variant"]})' for f in row["manual"])
        drawings = "; ".join(f'[Unverified] {f["value"]} {f["unit"]} ({f["citation"]}; {f["variant"]}; {f["comparison"]})'
                             for f in row["diagram_candidates"])
        drawing = "; ".join(filter(None, [row["drawing_comparison"], row["label_note"]]))
        vals = [row["section"], row["item"], f'{row["value"]} (column unit: {row["unit"]})', row["year"] or "Not stated",
                f'[{row["source"]}]({row["url"]})', factory or "Not mapped", row["factory_comparison"],
                drawings or "None", drawing or "None"]
        lines.append("| " + " | ".join(cell(str(v)) for v in vals) + " |")
    return {"torque-reference.md": "\n".join(lines)+"\n",
            "torque-reference.json": json.dumps(rows, ensure_ascii=False, indent=2)+"\n"}


def add_report(root, generation, systems, generated, files):
    if generation == "second-gen":
        extra = report(root, systems, generated)
        if extra:
            files.update(extra)
            files["index.md"] += "\n## Secondary references\n\n- [Torque spreadsheet investigation queue](torque-reference.md) · [JSON](torque-reference.json)\n"
    return files

"""Conservative identification and comparison of forum specifications."""
from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal
from typing import Iterable

from .manual import ManualFact


def numeric(value: str) -> Decimal | None:
    if re.fullmatch(r"\d+(?:\.\d+)?", value):
        return Decimal(value)
    mixed = re.fullmatch(r"(\d+)[ -](\d+)/(\d+)", value)
    if mixed and int(mixed[3]):
        return Decimal(mixed[1]) + Decimal(mixed[2]) / Decimal(mixed[3])
    return None


@dataclass(frozen=True)
class SpecKey:
    component: str
    measure: str
    variant: str
    years: tuple[int, ...]


_MEASURE = re.compile(r"\b(torque|capacity|pressure|preload|clearance|backlash)\b")
_OBSERVATION = re.compile(
    r"\b(lift height|tire size|spring load|per bucket|fuel light trigger|aftermarket|"
    r"i (?:used|measured|torqued|got)|my (?:build|setup)|owner measurement)\b", re.I
)
_AXLE = re.compile(r"\b(R180A?|C200K?|M226)\b", re.I)
_ALIASES = {
    "front differential": "Front differential",
    "rear differential": "Rear differential",
    "engine oil pan drain plug": "Engine oil pan drain plug",
    "oil drain plug": "Engine oil pan drain plug",
    "engine oil pressure switch": "Engine oil pressure switch",
    "oil pressure switch": "Engine oil pressure switch",
    "engine oil filter": "Engine oil filter",
    "oil filter": "Engine oil filter",
    "lower oil pan bolts": "Lower oil pan bolts",
    "transfer case": "Transfer case",
    "automatic transmission": "Automatic transmission",
}


def words(text: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", text.lower()))


def owner_report(item: str, evidence: str, source: str) -> bool:
    excerpt = evidence if evidence and words(evidence) in words(source) else ""
    return bool(_OBSERVATION.search(f"{words(item)} {excerpt}"))


def identify(item: str, evidence: str, source: str, years: tuple[int, ...],
             engines: list[str], manual: Iterable[ManualFact],
             proposed: tuple[str, str, str] | None = None) -> SpecKey | None:
    label = words(item)
    evidence = evidence if evidence and words(evidence) in words(source) else ""
    if not years or _OBSERVATION.search(f"{label} {evidence}"):
        return None
    key = _identify_label(label, evidence, source, years, engines)
    if key is not None:
        return key
    if proposed:
        component, metric, variant = proposed
        if (component, metric, variant) in {(f.component, f.measure, f.variant) for f in manual}:
            identifier = words(variant.split(",", 1)[0])
            context = f" {words(f'{item} {evidence}')} "
            if identifier and f" {identifier} " in context and f" {identifier} " in f" {words(source)} ":
                return SpecKey(component, metric, variant, years)
    return None


def application(item: str, evidence: str, source: str, engines: list[str], manual: Iterable[ManualFact],
                proposed: tuple[str, str, str] | None = None) -> tuple[str, str, str] | None:
    """The (component, measure, variant) an item names, ignoring model years. Used only to show which factory
    rows exist; a comparison still needs `identify` with the claim's own stated years."""
    key = identify(item, evidence, source, (0,), engines, manual, proposed)
    return (key.component, key.measure, key.variant) if key else None


def _identify_label(label: str, evidence: str, source: str, years: tuple[int, ...],
                    engines: list[str]) -> SpecKey | None:
    measures = _MEASURE.findall(label)
    if not measures:
        return None
    metric = "torque" if "torque" in measures else measures[0]
    label = re.sub(r"\bdiff\b", "differential", label)
    axle_names = {name.upper() for name in _AXLE.findall(label)}
    if not axle_names:
        axle_names = {name.upper() for name in _AXLE.findall(evidence)}
    if len(axle_names) > 1:
        return None
    axle = next(iter(axle_names), "")
    if axle and axle.lower() not in words(source).split():
        return None
    component = next((canonical for alias, canonical in _ALIASES.items()
                      if re.search(rf"\b{alias}\b", label)), "")
    if metric == "capacity" and "oil capacity" in label and "filter" in label:
        if "VQ40DE" not in {e.upper() for e in engines}:
            return None
        condition = "without" if "without" in label else "with" if "with" in label else ""
        if condition:
            return SpecKey("Engine oil", metric, f"VQ40DE, drain and refill {condition} filter change", years)
    if component in {"Front differential", "Rear differential"} and metric == "capacity":
        expected = {"Front differential": {"R180A"}, "Rear differential": {"C200", "M226"}}
        # R180 and C200K can refer to other units. Require the manual's exact designation.
        if axle in expected[component]:
            return SpecKey(component, metric, f"{axle}, approximate capacity", years)
        return None
    if component in {"Engine oil pan drain plug", "Engine oil pressure switch", "Engine oil filter", "Lower oil pan bolts"}:
        if metric == "torque" and {e.upper() for e in engines} == {"VQ40DE"}:
            return SpecKey(component, metric, "VQ40DE", years)
        return None
    if component == "Transfer case" and metric == "capacity":
        if "tx15b" in words(f"{label} {evidence}").split():
            return SpecKey(component, metric, "TX15B, approximate capacity", years)
        return None
    if component == "Automatic transmission" and metric == "capacity":
        if "total" in label and not re.search(r"\b(refill|flush|pan)\b", label):
            return SpecKey(component, metric, "Automatic, approximate total capacity", years)
        return None
    # Dispute only clearly labelled factory specifications with a known year.
    # Other unrecognized names remain owner-reported values.
    if re.search(r"\b(?:factory|specification|specifications)\b", label):
        return SpecKey(label, metric, axle, years)
    return None


_UNITS = {
    "n m": ("torque", Decimal("1")), "nm": ("torque", Decimal("1")),
    "ft lb": ("torque", Decimal("1.355817948")), "ft lbs": ("torque", Decimal("1.355817948")),
    "in lb": ("torque", Decimal("0.112984829")), "in lbs": ("torque", Decimal("0.112984829")),
    "l": ("capacity", Decimal("1")), "liters": ("capacity", Decimal("1")),
    "ml": ("capacity", Decimal("0.001")), "us qt": ("capacity", Decimal("0.946352946")),
    "qt": ("capacity", Decimal("0.946352946")), "qts": ("capacity", Decimal("0.946352946")),
    "us pt": ("capacity", Decimal("0.473176473")), "pt": ("capacity", Decimal("0.473176473")),
    "kpa": ("pressure", Decimal("1")), "psi": ("pressure", Decimal("6.894757293")),
    "mm": ("clearance", Decimal("1")), "in": ("clearance", Decimal("25.4")),
}


def _measurement(value: str, unit: str):
    number = numeric(value.strip())
    conversion = _UNITS.get(words(unit))
    if number is None or conversion is None:
        return None
    dimension, scale = conversion
    # Integer SI values often are the exact quoted target; rounding applies to equivalent units.
    precision = (Decimal("0") if "/" in value else
                 Decimal("0.5").scaleb(-len(value.partition(".")[2])) * scale)
    return dimension, number * scale, precision


def equivalent(a: tuple[str, str], b: tuple[str, str]) -> bool:
    if words(a[1]) == words(b[1]):
        left, right = numeric(a[0]), numeric(b[0])
        return left == right if left is not None and right is not None else a[0].strip() == b[0].strip()
    x, y = _measurement(*a), _measurement(*b)
    if not x or not y or x[0] != y[0]:
        return False
    if _UNITS[words(a[1])] == _UNITS[words(b[1])]:
        return x[1] == y[1]
    tolerance = min(max(x[2], y[2]), max(x[1], y[1]) * Decimal("0.03"))
    return abs(x[1] - y[1]) <= tolerance


def compare(key: SpecKey | None, value: str, unit: str, manual: Iterable[ManualFact]) -> tuple[str, list[dict]]:
    if key is None:
        return "owner-reported value", []
    relevant = [f for f in manual if (f.component, f.measure, f.variant) ==
                (key.component, key.measure, key.variant) and f.year in key.years and f.status != "drawing"]
    if not relevant or {f.year for f in relevant} != set(key.years):
        return "not in manual", []
    if not all(_measurement(value, unit) and _measurement(f.value, f.unit) and
               _measurement(value, unit)[0] == _measurement(f.value, f.unit)[0] for f in relevant):
        return "not in manual", []
    result = "matches manual" if all(
        any(equivalent((value, unit), (f.value, f.unit)) for f in relevant if f.year == year)
        for year in key.years) else "conflicts with manual"
    citations = [{"value": f.value, "unit": f.unit, "citation": f.citation,
                  "year": f.year, "variant": f.variant} for f in relevant]
    return result, citations


def disputed(values: dict[SpecKey, set[tuple[str, str]]]) -> set[SpecKey]:
    """Keys whose application (component, measure, variant) has disagreeing values in a shared model year.
    Year sets need only overlap: a 2013 report and a 2012-2013 report of one application are compared.
    Overlap never widens what either key covers, and keys with no year in common never dispute."""
    groups: dict[tuple[str, str, str], list[SpecKey]] = {}
    for key in values:
        groups.setdefault((key.component, key.measure, key.variant), []).append(key)
    result = set()
    for keys in groups.values():
        for a in keys:
            for b in keys:
                if a != b and not set(a.years) & set(b.years):
                    continue
                if any(not equivalent(x, y) for x in values[a] for y in values[b] if x != y):
                    result.update({a, b})
    return result


_GEAR_OIL = re.compile(r"\bGL-?[45]\b|\bgear (?:oil|lube)\b", re.I)
_ATF = re.compile(r"\bATF\b|\bautomatic transmission fluid\b|\bmatic[ -]?[DJKS]\b|\bdexron\b|\bmercon\b", re.I)
_TRANSFER_CASE = re.compile(r"\b(?:transfer|t)[ -]?case\b", re.I)
_OTHER_GEARBOX = re.compile(r"\b(?:differentials?|diffs?|axles?|transmissions?|transaxle|gearbox)\b", re.I)
_WARNING = re.compile(r"\b(?:not|never|avoid|without|instead|rather)\b|n't\b", re.I)


def _fluid_family(text: str) -> str:
    """"gear oil" or "ATF" when the text names exactly one of the two, else ""."""
    gear, atf = bool(_GEAR_OIL.search(text)), bool(_ATF.search(text))
    return "" if gear == atf else "gear oil" if gear else "ATF"


def fluid_differs(text: str, subject: str, manual: Iterable[ManualFact]) -> list[ManualFact]:
    """The factory's transfer-case fluids, if `text` puts a fluid of another family (gear oil or ATF) in the transfer
    case. `subject` is the page title, which says what a line is about when the line does not. A line or title that also
    names another gearbox, a warning, and a line naming both families are left alone. This is a caution and not a
    `compare` result: it never claims the cited manual covers the report's model years."""
    about = text if _TRANSFER_CASE.search(text) else f"{subject} {text}"
    family = _fluid_family(text)
    if not family or not _TRANSFER_CASE.search(about) or _WARNING.search(text) \
            or _OTHER_GEARBOX.search(_ATF.sub("", about)):
        return []
    return [f for f in manual if f.component == "Transfer case" and f.measure == "fluid-type"
            and _fluid_family(f.value) not in ("", family)]

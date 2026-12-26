"""Anti-hallucination checks. Local models invent numbers more readily than frontier models, so every
safety-relevant value must be traceable to the source text before it is published.

* spec values   : every number in the value must appear in the source chunk, and a unit the claim gives
                  (ft-lb, in-lb, N·m, qt, L, psi, ...) must be the unit the evidence quote puts on that number
* prose numbers : every number in summaries, steps, symptoms, tips, mistakes and tools must appear in the chunk
* part numbers  : must appear in the chunk (ignoring spaces and dashes)
* trouble codes : must appear in the chunk
* links         : must appear in the chunk
* copying       : text sharing a long verbatim run with the source is flagged (wiki text must be reworded)

Passing a check means "the number appears in the source", not "the number is right for this
procedure". Single-source safety-critical values stay labelled [Unverified] in the wiki.
"""
from __future__ import annotations

import functools
import re
from typing import Iterable, Iterator

from .schemas import Fact

_NUM = re.compile(r"\d+(?:\.\d+)?")


def _flat(text: str) -> str:
    """Lowercase, collapse whitespace, and normalize 1,000 -> 1000 and 7,5 -> 7.5."""
    text = text.lower().replace(" ", " ")
    text = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", text)
    text = re.sub(r"(?<=\d),(?=\d)", ".", text)
    return re.sub(r"\s+", " ", text)


def number_tokens(value: str) -> list[str]:
    return _NUM.findall(_flat(value))


def spec_grounded(value: str, unit: str, text: str) -> bool:
    """True when every number in `value` appears in `text` (as a whole number, not a fragment)."""
    tokens = number_tokens(value)
    if not tokens:
        return False
    hay = _flat(text)
    return all(_has_number(tok, hay) for tok in tokens)


def _has_number(tok: str, flat_text: str) -> bool:
    return re.search(rf"(?<![\d.]){re.escape(tok)}(?![\d]|\.\d)", flat_text) is not None


# Canonical units for torque, fluid volume, pressure and small lengths. Order matters: in-lb before N·m etc.
_UNIT_PATTERNS = (
    ("ft-lb", r"ft\.?[\s\-·/]*lbs?\.?f?|lbs?\.?[\s\-·]*f(?:ee)?t\b|foot[\s\-]*pounds?|ft[\s\-]*pounds?|pound[\s\-]*f(?:ee|oo)?t\b"),
    ("in-lb", r"in\.?[\s\-·/]*lbs?\.?f?|lbs?\.?[\-·]?in(?:ch)?\b|inch[\s\-]*pounds?|in[\s\-]*pounds?"),
    ("N·m", r"n[\s\-·.]*m\b|newton[\s\-]*met(?:er|re)s?"),
    ("kgf·m", r"kgf?[\s\-·.]*m\b"),
    ("qt", r"qts?\b|quarts?\b"),
    ("gal", r"gal(?:lon)?s?\b"),
    ("pt", r"pints?\b"),
    ("fl oz", r"(?:us\s*)?fl\.?\s*oz\b|fluid[\s\-]*ounces?\b"),
    ("oz", r"oz\b|ounces?\b"),   # plain ounces are usually weight ("16 oz hammer"), so not a fluid volume
    ("ml", r"ml\b|cc\b"),
    ("L", r"l\b|lit(?:er|re)s?\b|ltrs?\b"),
    ("psi", r"psi\b"),
    ("kPa", r"kpa\b"),
    ("bar", r"bar\b"),
    ("mm", r"mm\b"),
    ("mph", r"mph\b"),
    ("rpm", r"rpm\b"),
    ("F", r"°?f\b|fahrenheit\b"),
    ("lb", r"lbs?\b|pounds?\b"),
    ("mi", r"miles?\b|mi\b"),
    ("deg", r"degrees?\b|deg\b"),
    ("cm", r"cm\b"),
    ("MPa", r"mpa\b"),
    ("V", r"volts?\b|v\b"),
    ("A", r"amps?\b"),
    ("in", r'inches\b|inch\b|"'),
    ("s", r"sec(?:ond)?s?\b|s\b"),
)
_U = "(?<![a-z])(?:" + "|".join(f"(?P<u{i}>{p})" for i, (_, p) in enumerate(_UNIT_PATTERNS)) + ")"
# A unit belongs to a number only when it sits right next to it: "83 ft-lb", "83ft-lbs", "80-90 ft lbs",
# "80 to 90 N·m", or before it as "ft-lbs: 80". "2 sway bar bolts" gives 2 no unit.
_UNIT_AFTER = re.compile(r"\s*(?:(?:-|–|to|or|/|~)\s*\d+(?:\.\d+)?\s*)?" + _U)
_UNIT_BEFORE = re.compile(_U + r"\.?\s*[:=]?\s*$")
SAFETY_UNITS = frozenset({"ft-lb", "in-lb", "N·m", "kgf·m", "qt", "gal", "pt", "fl oz", "ml", "L", "psi", "kPa", "MPa", "bar"})
# So is a litre figure that names a swap engine by its make or layout: "Ford 4.6L", "5.3L V8", "6.0L LS", "3.3L SOHC".
# "4.6L of oil" or "engine oil 4.6 L" stays a fluid volume.
_ENGINE_BEFORE = re.compile(r"(?<![a-z])(?:vq40de|qr25de|vk56de|ford|chevy|chevrolet|gm|dodge|jeep|toyota|cummins|hemi|displacement)\W{0,3}$")
_ENGINE_AFTER = re.compile(r"\s*(?:l|lit(?:er|re)s?)\b\W{0,3}(?:engine|motor|v-?\d{1,2}|i-?[46]|inline|sohc|dohc|hemi|ls\d?|coyote|vortec|triton|cummins)\b")


def _canon(m: re.Match) -> str:
    return next(_UNIT_PATTERNS[int(k[1:])][0] for k, v in m.groupdict().items() if k.startswith("u") and v is not None)


def _unit_near(flat: str, start: int, end: int) -> str | None:
    after = _UNIT_AFTER.match(flat, end)
    if after:
        return _canon(after)
    before = _UNIT_BEFORE.search(flat[max(0, start - 25):start])
    unit = _canon(before) if before else None
    # A "bar" before a number names a part ("frame bar: 42\"", "sway bar: 2"); a pressure in bar follows its number.
    return None if unit == "bar" else unit


_SIGN_END = re.compile(r"([+−-])\s*$")
_NOT_A_SIGN_AFTER = re.compile(r"(?:\d\s*|[a-z])$")


def _last_text(flat: str, end: int) -> int:
    """Start of the window `flat[i:end]` holding the trailing whitespace before `end` and one character before it:
    a pattern anchored at the end (`...\\s*$`) can only match inside it."""
    i = end
    while i > 0 and flat[i - 1].isspace():
        i -= 1
    return max(0, i - 1)


def _signed(flat, match):
    # Same patterns as searching all of `flat[:match.start()]`, applied only to the end window that can match
    # (Task 15: the full-prefix search made every chunk quadratic in its numbers). test_profile_queues checks parity.
    w = _last_text(flat, match.start())
    sign = _SIGN_END.search(flat, w, match.start())
    if sign:
        at = sign.start()
        if not _NOT_A_SIGN_AFTER.search(flat, _last_text(flat, at), at):
            return sign[1].replace("−", "-") + match.group()
    return match.group()


_RANGE = re.compile(r"(\d+(?:\.\d+)?)\s*(?:-|–|\bto\b)\s*(\d+(?:\.\d+)?)")


def numbers_with_units(text: str) -> list[tuple[str, str | None]]:
    """(number, canonical unit or None) for every number in `text`."""
    return list(_numbers_with_units(text))


@functools.lru_cache(maxsize=2048)
def _numbers_with_units(text: str) -> tuple[tuple[str, str | None], ...]:
    # Pure in `text`; cached because every claim of a fact re-reads the same chunk (Task 15).
    flat = _flat(text)
    return tuple((_signed(flat, m), _unit_near(flat, m.start(), m.end())) for m in _NUM.finditer(flat))


def same_measures(a: str, b: str) -> bool:
    """`a` and `b` state the same numbers with the same units. A rewording that keeps "10" but turns "10mm" into
    "10 cm" or "10" changes the measurement (`number_tokens` alone sees no difference)."""
    def measures(s):
        flat = _flat(s)
        values = []
        for m in _NUM.finditer(flat):
            unit = _unit_near(flat, m.start(), m.end())
            unknown = re.match(r"\s*([a-z]{1,5})\b", flat[m.end():])
            values.append((_signed(flat, m), unit or (unknown[1] if unknown else None)))
        return values, _RANGE.findall(flat)
    return measures(a) == measures(b)


def unit_grounded(value: str, unit: str, text: str) -> bool:
    """Every number the claim gives a unit to must carry that same unit somewhere in `text`.
    Catches "80 ft-lb" claimed from a source that says "80 in-lb" or "80 Nm" (spec_grounded only sees "80")."""
    if unit.strip() and not re.fullmatch(_U, _flat(unit.strip())):
        return False
    requested = _flat(f"{value} {unit}")
    # A range is one assertion. Two disconnected endpoints are insufficient.
    for span in _RANGE.finditer(requested):
        u = _unit_near(requested, span.start(2), span.end(2))
        if not any(s.groups() == span.groups() and (not u or _unit_near(_flat(text), s.start(2), s.end(2)) == u)
                         for s in _RANGE.finditer(_flat(text))):
            return False
    required = [(n, u) for n, u in numbers_with_units(f"{value} {unit}")
                if u is not None or n.startswith(("-", "+"))]
    if not required:
        return True
    have: dict[str, set[str | None]] = {}
    for num, u in numbers_with_units(text):
        have.setdefault(num, set()).add(u)
    return all(u in have.get(num, set()) for num, u in required)


def _engine_name(flat: str, start: int, end: int) -> bool:
    # Explicit fluid wording takes priority over a nearby engine identifier.
    if re.match(r"\s*(?:l|lit(?:er|re)s?|ltrs?)\b\s+(?:of\s+)?(?:engine\s+|motor\s+)?"
                r"(?:oil|coolant|fluid|water|fuel|atf)\b", flat[end:]):
        return False
    return bool(_ENGINE_BEFORE.search(flat[max(0, start - 20):start]) or _ENGINE_AFTER.match(flat, end))


def safety_values(text: str) -> set[tuple[str, str]]:
    """(number, unit) pairs in `text` whose unit is a torque, fluid-volume or pressure unit."""
    flat = _flat(text)
    out = set()
    for m in _NUM.finditer(flat):
        n, u = _signed(flat, m), _unit_near(flat, m.start(), m.end())
        if u in SAFETY_UNITS and not (u == "L" and (_engine_name(flat, m.start(), m.end()))):
            out.add((n, u))
    return out


_SMALL = ("zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve")


def numbers_grounded(candidate: str, text: str) -> bool:
    """Every number in reworded prose must appear in the source (a small count may appear spelled out)."""
    hay = _flat(text)
    flat = _flat(candidate)
    for m in _NUM.finditer(flat):
        tok = m.group()
        signed = _signed(flat, m)
        if signed != tok and not any(_signed(hay, n) == signed for n in _NUM.finditer(hay)):
            return False
        if _has_number(tok, hay) and any(_signed(hay, n) == signed for n in _NUM.finditer(hay)):
            continue
        if tok.isdigit() and int(tok) < len(_SMALL) and re.search(rf"\b{_SMALL[int(tok)]}\b", hay):
            continue
        return False
    return True


def _compact(s: str) -> str:
    return re.sub(r"[^0-9a-z]", "", s.lower())


def part_grounded(part_number: str, text: str) -> bool:
    pn = _compact(part_number)
    if len(pn) < 4:
        return False
    return pn in _compact(text)


def dtc_grounded(code: str, text: str) -> bool:
    code = code.strip()
    if not code:
        return False
    return re.search(rf"(?<![0-9a-z]){re.escape(code)}(?![0-9a-z])", text, re.I) is not None


# Find marker boundaries independently of URL validity, so malformed markers cannot become prose evidence.
_IMAGE_OPEN = re.compile(r"\[image:")
_PROSE_ADDRESS = re.compile(r"""(?<![\w/])https?://[^\s<>"'\[\]()]+""")
_IMAGE_ADDRESS = re.compile(r"""https?://[^\s<>"'\[\]()/\\?#]+(?:[/?#][^\s<>"'\[\]\\]*(?: +[^\s<>"'\[\]\\]+)*)?""")
_SECOND_ADDRESS = re.compile(r" +(?:[a-z][a-z0-9+.-]*:)?//", re.I)


def _http_address(url: str) -> bool:
    from urllib.parse import urlsplit
    try:
        parsed = urlsplit(url)
        return parsed.scheme in ("http", "https") and bool(parsed.hostname) and parsed.username is None
    except ValueError:
        return False


def _image_address(payload: str) -> str | None:
    """Validate the entire marker payload; encode spaces, never guess a shorter address."""
    address = payload.strip(" ")
    if (not _IMAGE_ADDRESS.fullmatch(address) or _SECOND_ADDRESS.search(address)
            or any(ord(c) < 32 or ord(c) == 127 for c in address)):
        return None
    encoded = address.replace(" ", "%20")
    return encoded if _http_address(encoded) else None


def _image_markers(text: str) -> Iterator[tuple[int, int, str | None]]:
    """Yield (start, end, complete payload or None). Nested brackets are invalid, but still masked.
    A multiline marker is invalid; an unclosed marker masks the remaining ambiguous text."""
    pos = 0
    while match := _IMAGE_OPEN.search(text, pos):
        start, end = match.span()
        depth = 1
        malformed = False
        while end < len(text):
            char = text[end]
            end += 1
            if char == "[":
                depth += 1
                malformed = True
            elif char in "\r\n":
                malformed = True
            elif char == "]":
                depth -= 1
                if not depth:
                    break
        yield start, end, text[match.end():end - 1] if not depth and not malformed else None
        pos = end


def link_address(link: str) -> str:
    """Normalize one diagram address, keeping the stored claim wording for verdict identity."""
    stripped = link.strip()
    if stripped.startswith("[image:"):
        start, end, payload = next(_image_markers(stripped))
        if start == 0 and end == len(stripped) and payload is not None:
            return _image_address(payload) or link
        return link
    # Do not silently strip padding on an unmarked address.
    return (_image_address(link) or link) if link == link.strip() else link


def link_grounded(url: str, text: str) -> bool:
    """Exact marker address or an unchanged whole prose URL; never a fragment of a marker."""
    if not _http_address(url):
        return False
    pos = 0
    for start, end, payload in _image_markers(text):
        if url in _PROSE_ADDRESS.findall(text[pos:start]):
            return True
        if payload is not None and _image_address(payload) == url:
            return True
        pos = end
    return url in _PROSE_ADDRESS.findall(text[pos:])


def spec_value_grounded(spec, text: str) -> bool:
    """A spec's value as far as the source can show it: every number in it appears in `text`, and a unit it gives is
    the unit `text` puts on that number. The model's `evidence` quote is not checked: decided 2026-10-16, only the
    value needs to be correct (a missing or paraphrased quote dropped 39 specs whose values were right). Whether the
    value belongs to that item is the verifier's and the reviewer's call; `evidence` only helps them find it."""
    if not spec.unit.strip() and re.search(r"\d\s*[a-zA-Z]", spec.value):
        if any(u is None for _, u in numbers_with_units(spec.value)):
            return False
    return spec_grounded(spec.value, spec.unit, text) and unit_grounded(spec.value, spec.unit, text)


# The per-post header crawl.build_spans writes: "### Post 24 by name (2013-11-23)", "... (thread author)" or "... (part 2 of 3)".
POST_HEADER = re.compile(r"^### Post \d+\b.*$", re.M)
def grounded_years(years: list[int], text: str) -> list[int]:
    """Keep only model years the source text states. A post header's date and its author's name are not the text:
    decided 2026-10-26, after facts from a first-gen thread took a 2013 post date as their model year."""
    body = POST_HEADER.sub("", text)
    return [y for y in years if str(y) in body]


# The factory trim names, keyed by the name lowercased with everything but letters and digits removed, with the spelling
# the curated reference pages use. The model fills `trims` with colours, the vehicle's own name, drivetrains, axle codes,
# fluids, brands and other vehicles ("Silver", "Xterra", "4x4", "M226", "Matic S"); only these names count as trims.
# Supercharged first-generation models are an engine, not a trim, and are not listed.
TRIM_SPELLINGS = {
    "x": "X", "s": "S", "se": "SE", "le": "LE", "xe": "XE", "offroad": "Off-Road", "or": "Off-Road", "nismo": "NISMO",
    "pro4x": "PRO-4X", "p4x": "PRO-4X", "desertrunner": "Desert Runner",
}


def factory_trim(trim: str) -> str | None:
    """The canonical spelling of a factory trim, or None for anything else. "OR" counts as Off-Road; a lowercase "or" is
    the word."""
    key = re.sub(r"[^a-z0-9]", "", trim.lower())
    if key == "or" and not re.fullmatch(r"\s*O/?R\s*", trim):
        return None
    return TRIM_SPELLINGS.get(key)


def canonical_trim(trim: str) -> str:
    return factory_trim(trim) or trim.strip()


def factory_trims(trims: list[str]) -> list[str]:
    """The factory trims among `trims`, each in the source's own spelling (front matter cites it; qa matches it)."""
    return [t for t in trims if factory_trim(t)]


# Real limits the model files under `trims`. Dropping them would make a 4x4-only report read as true of every truck.
_DRIVETRAIN_TRIM = re.compile(r"4x4|4x2|4wd|2wd", re.I)
_ENGINE_TRIM = re.compile(r"(?:non-?)?supercharged|s/?c|v6|vg33er?", re.I)


# A span of model years as owners write it ("pre-'08", "09+", "2009 and up", "02-04"). It is kept as written, never
# expanded into years the source does not state. The guards keep it from matching inside a date ("2013-02-04").
_YEAR = r"(?:(?:19|20)\d\d|'?\d\d)"
_YEAR_RANGE = re.compile(
    rf"(?<![\w/.-])(?:(?P<pre>pre|before)[\s-]*(?P<until>{_YEAR})|(?P<post>post|after)[\s-]*(?P<since>{_YEAR})"
    rf"|(?P<from>{_YEAR})\s*(?:\+|(?:and|&)\s+(?:up|newer|later|on)\b)"
    rf"|(?P<lo>{_YEAR})\s*-\s*(?P<hi>{_YEAR})|(?P<one>'\d\d))(?![\w+]|[-/.]\d)", re.I)


def _year(s: str) -> int:
    n = int(s.lstrip("'"))
    return n if n > 99 else n + (2000 if n < 50 else 1900)


def _year_ranges(text: str) -> list[tuple[str, tuple[int | None, int | None]]]:
    out = []
    for m in _YEAR_RANGE.finditer(re.sub("[\u2018\u2019]", "'", re.sub("[\u2013\u2014]", "-", text))):
        if m["pre"]:
            span = (None, _year(m["until"]) - 1)
        elif m["post"]:
            span = (_year(m["since"]) + 1, None)
        elif m["from"]:
            span = (_year(m["from"]), None)
        elif m["one"]:
            span = (_year(m["one"]),) * 2
        else:
            span = (_year(m["lo"]), _year(m["hi"]))
            if span[0] >= span[1]:
                continue
        out.append((m.group(), span))
    return out


def year_range(text: str) -> tuple[int | None, int | None] | None:
    """(first, last) model year when the whole of `text` is a span of years, None at an open end; else None."""
    found = _year_ranges(text.strip())
    return found[0][1] if len(found) == 1 and len(found[0][0]) == len(text.strip()) else None


def sort_applicability(fact: Fact, source: str) -> dict[str, list]:
    """The fact's years, year ranges, trims, engines and drivetrain, each value in its own field and in the source's
    spelling. A year, a span of years, a drivetrain or an engine filed as a trim moves, because dropping it would make a
    limited report read as true of every truck; anything else that is not a factory trim is dropped. A year or span
    counts only if `source` states it outside the post headers. Extract, export, review, routing and qa all use this,
    so a stored fact is sorted the same way everywhere."""
    def add(field: list[str], pattern: re.Pattern[str]) -> list[str]:
        return list(dict.fromkeys([*field, *(t for t in fact.trims if pattern.fullmatch(t.strip()))]))
    years = [*fact.years, *(int(t) for t in fact.trims if re.fullmatch(r"\s*(?:19|20)\d\d\s*", t))]
    ranges = [t.strip() for t in dict.fromkeys([*fact.year_ranges, *fact.trims]) if year_range(t)]
    stated = {span for _, span in _year_ranges(POST_HEADER.sub("", source))} if ranges else set()
    engines = add(fact.engines, _ENGINE_TRIM)
    return {"years": grounded_years(list(dict.fromkeys(years)), source),
            "year_ranges": [t for t in ranges if year_range(t) in stated],
            "trims": factory_trims(fact.trims),
            "engines": grounded_terms(engines, source) if fact.extraction_version >= 2 else engines,
            "drivetrain": add(fact.drivetrain, _DRIVETRAIN_TRIM)}


def grounded_terms(terms: list[str], text: str) -> list[str]:
    """Keep only terms (trims, engines, platforms) that the source text actually mentions."""
    out = []
    for t in terms:
        t = t.strip()
        # word-boundary match so a short trim like "SE" is not "found" inside "raise"
        if t and re.search(r"(?<![A-Za-z0-9])" + re.escape(t) + r"(?![A-Za-z0-9])", text, re.I):
            out.append(t)
    return out


def _words(s: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", s.lower())


def has_long_overlap(candidate: str, source: str, n: int = 12) -> bool:
    """True when `candidate` shares a run of `n` consecutive words with `source`."""
    cw = _words(candidate)
    if len(cw) < n:
        return False
    sw = _words(source)
    grams = {tuple(sw[i : i + n]) for i in range(len(sw) - n + 1)}
    return any(tuple(cw[i : i + n]) in grams for i in range(len(cw) - n + 1))


def _flags(items: Iterable[str], source: str) -> list[bool]:
    return [has_long_overlap(i, source) for i in items]


def clean_field(value, source):
    return (numbers_grounded(value, source) and unit_grounded(value, "", source)
            and not has_long_overlap(value, source))


def ground_fact(fact: Fact, text: str) -> dict:
    """Per-item grounding and copy flags, index-aligned with the lists inside `fact`."""
    return {
        "conditions": [bool(grounded_terms([condition], POST_HEADER.sub("", text))) and clean_field(condition, text)
                       for condition in fact.conditions],
        "outcome": fact.outcome is None or (
            not fact.outcome.duration
            or (bool(grounded_terms([fact.outcome.duration], POST_HEADER.sub("", text))) and clean_field(fact.outcome.duration, text))
        ),
        "specs": [spec_value_grounded(s, text) and clean_field(s.item, text) and not has_long_overlap(s.value, text) for s in fact.specs],
        "parts": [(not p.part_number or part_grounded(p.part_number, text)) and clean_field(p.notes, text)
                  and clean_field(p.name, text) for p in fact.parts],
        "dtcs": [dtc_grounded(d.code, text) and all(clean_field(v, text)
                 for v in [d.description, *d.causes, *d.tests, d.fix]) for d in fact.dtcs],
        "diagrams": [link_grounded(link_address(u), text) for u in fact.diagram_links],
        "numbers": {
            "summary": numbers_grounded(fact.summary, text),
            "symptoms": [numbers_grounded(i, text) for i in fact.symptoms],
            "steps": [numbers_grounded(i, text) for i in fact.steps],
            "tools": [numbers_grounded(i, text) and unit_grounded(i, "", text) for i in fact.tools],
            "tips": [numbers_grounded(i, text) for i in fact.tips],
            "mistakes": [numbers_grounded(i, text) for i in fact.mistakes],
        },
        "copied": {
            "tools": _flags(fact.tools, text),
            "summary": has_long_overlap(fact.summary, text),
            "symptoms": _flags(fact.symptoms, text),
            "steps": _flags(fact.steps, text),
            "tips": _flags(fact.tips, text),
            "mistakes": _flags(fact.mistakes, text),
        },
    }


# Distinguish position and component when checking a repeated safety measurement.
_COMPONENT = re.compile(r"\b(front|rear|left|right|upper|lower|inner|outer|pivot|caliper|wheel|lug|axle|hub|"
                        r"transmission|transfer|engine|oil|fluid|coolant|pinion|filter|diff(?:erential)?|brake|"
                        r"steering|control arm|tie rod|shock|strut|mount|drain|fill|plug|pan|rotor|bearing|"
                        r"bushing|spring|knuckle|spindle|manifold|spark|head|cover|clutch|flywheel|belt|pulley|"
                        r"shaft|sway|bracket|bolt|nut|tire|pump|radiator|hose|tank|battery)s?\b", re.I)


def components(text):
    return {name.lower().replace("differential", "diff") for name in _COMPONENT.findall(text)}


def component_match(prose, item):
    stated = components(prose)
    target = components(item)
    positions = {"front","rear","left","right","upper","lower","inner","outer"}
    specific = stated - positions - {"bolt", "nut", "plug", "fluid"}
    return bool(specific & target) and (stated & positions) <= target


def component_evidence(prose, source):
    """Look for the component in the clause actually stating the measurement."""
    clauses = re.split(r"(?<!\d)[.!?;\n]|[.!?;\n](?!\d)", source)
    for value in safety_values(prose):
        if not any(value in safety_values(section) and components(prose) <= components(section)
                   for section in clauses):
            return False
    return True

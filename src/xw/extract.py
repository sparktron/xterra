"""LLM extraction: one chunk in, validated + grounded facts out."""
from __future__ import annotations

import json
import re
import sqlite3
import time
from collections import Counter
from typing import Callable

from pydantic import ValidationError

from .config import Config
from .crawl import is_guide_chunk
from .db import now
from .evidence import select, split_posts
from .grounding import POST_HEADER, dtc_grounded, grounded_terms, ground_fact, has_long_overlap, same_measures, sort_applicability
from .llm import LLM, LLMError
from .manual import load_store
from .schemas import MAX_FACTS, Extraction, Fact, extraction_schema, remove_blank_items
from .topics import DEFAULT_GENERATION, TopicIndex
from . import generations

Log = Callable[[str], None]


def build_system_prompt(cfg: Config, topics: TopicIndex, generation: str = DEFAULT_GENERATION) -> str:
    """The extraction prompt for one generation: its vehicle, the other generation as off-topic, and its own topics."""
    g = generations.by_id(cfg)[generation]
    prompt = "extract_v2.md" if cfg.extract.get("version", 1) == 2 else "extract.md"
    base = (cfg.root / "prompts" / prompt).read_text(encoding="utf-8")
    base = base.replace("<<VEHICLE>>", g.prompt_vehicle).replace("<<OFFTOPIC>>", g.prompt_offtopic)
    vocabulary = sorted({(fact.component, fact.measure, fact.variant)
                         for group in load_store(cfg.root).values() for fact in group
                         if fact.generation == generation and fact.status != "drawing"})
    if vocabulary:
        base += "\nFactory mapping vocabulary (component, measure, variant):\n" + "\n".join(
            " | ".join(entry) for entry in vocabulary)
    return f"{base}\nKNOWN TOPICS (use the exact title when the content fits):\n{topics.titles_for_prompt(generation, hints=prompt == 'extract_v2.md')}\n"


def _user_message(source_name: str, thread_title: str, text: str, note: str = "") -> str:
    message = f"SOURCE: {source_name}\nTHREAD TITLE: {thread_title}\n\nTEXT:\n{text}"
    return f"{message}\n\n{note}" if note else message


# "1. Do this", "2) Then that", and the "Step 1" / "Step #2:" lines some write-ups use instead (the 2026-12-14 pilot
# lost a six-step reply because its "Step N" lines were not counted, so no retry or step call ever ran).
_NUMBERED = re.compile(r"^\s*(?:(\d{1,2})[.)]\s+\S|step\s*#?\s*(\d{1,2})\b)", re.M | re.I)
STEP_RETRIES = 2
GENERIC_VEHICLE = "Nissan Xterra"


def numbered_steps(text: str) -> int:
    """How many steps the source itself numbers: the longest 1, 2, 3, ... run of numbered lines (0 if none)."""
    n = 0
    for m in _NUMBERED.finditer(text):
        if int(m.group(1) or m.group(2)) == n + 1:
            n += 1
    return n


def _most_steps(result: Extraction) -> int:
    return max((len(f.steps) for f in result.facts), default=0)


def _extract_once(llm: LLM, system: str, schema: dict, source_name: str, thread_title: str, text: str,
                  note: str = "") -> Extraction:
    raw = llm.chat_json(system, _user_message(source_name, thread_title, text, note), schema)
    try:
        result = Extraction.model_validate(remove_blank_items(raw))
    except ValidationError as exc:
        raise LLMError(f"schema validation failed: {exc.errors()[:2]}") from exc
    # A looping reply repeats whole facts; keep the first copy of each. Servers that ignore `maxItems` are cut here.
    seen: set[str] = set()
    unique: list[Fact] = []
    for f in result.facts:
        key = f.model_dump_json()
        if key not in seen:
            seen.add(key)
            unique.append(f)
    result.facts = unique[:MAX_FACTS]
    return result


def _longest(result: Extraction) -> Fact | None:
    return max(result.facts, key=lambda f: len(f.steps), default=None)


CONTENT_FIELDS = ("steps", "specs", "tips", "mistakes", "symptoms", "tools", "parts", "dtcs")


def is_hollow_spec(fact: Fact) -> bool:
    """The v2 model files "values measured during diagnosis" as a `spec` record with no values and nothing else, one
    per thing it meant to list (28 such records from one chunk in the 2026-12-14 pilot). Nothing in it can be
    grounded or published as a value, so it is not stored."""
    return fact.kind == "spec" and not any(getattr(fact, f) for f in CONTENT_FIELDS)


def _scope(fact):
    return fact.model_dump(include={"category", "topic", "title", "kind", "posts", "years", "year_ranges", "trims", "engines",
                                    "drivetrain", "shared_platform", "conditions", "outcome", "est_time", "difficulty"})


def is_repeat(fact: Fact, kept: list[Fact]) -> bool:
    """Only punctuation-level summary edits may collapse otherwise identical payloads."""
    def payload(f):
        return f.model_dump(exclude={"summary"})
    def sentence(f):
        return re.sub(r",(?=\s)", "", f.summary.strip().rstrip(".!"))
    return any(payload(fact) == payload(other) and sentence(fact) == sentence(other)
               and same_measures(fact.summary, other.summary) for other in kept)


def job_key(fact: Fact) -> tuple:
    """What a record is about: its page, its title, its kind and the posts it cites. Two records with the same key
    describe the same job from the same posts; anything else is a different job."""
    return (fact.category, fact.topic, fact.title, fact.kind, tuple(sorted(set(fact.posts))))


def _merge_retry(best: Extraction, again: Extraction) -> Extraction:
    """The retry found a longer procedure. It replaces only the first run's record for the same job (`job_key`), and
    that record's tips, specs, parts and so on that the retry lacks are carried onto it (a retry may drop content).
    A longer procedure for a job the first run did not have is added on its own and inherits nothing; it never
    replaces, or takes content from, the record of another job (Task 16). Every other fact of the first run stays."""
    new = _longest(again)
    if new is None or not new.steps:
        return best
    same = [f for f in best.facts if job_key(f) == job_key(new)]
    if not same:
        if len(new.steps) <= _most_steps(best):
            return best
        return Extraction(relevant=True, facts=[*best.facts, new.model_copy(deep=True)])
    old = max(same, key=lambda f: len(f.steps))
    if len(new.steps) <= len(old.steps):
        return best
    merged = new.model_copy(deep=True)
    _carry_over(merged, old)
    merged.summary = merged.summary or old.summary
    return Extraction(relevant=True, facts=[merged if f is old else f for f in best.facts])


def _carry_over(merged: Fact, old: Fact) -> None:
    """Add to `merged` whatever `old` carried that `merged` lacks, except steps and summary."""
    for field in ("symptoms", "tools", "tips", "mistakes", "diagram_links", "conditions", "specs", "parts", "dtcs"):
        values = getattr(merged, field)
        for item in getattr(old, field):
            if item not in values:
                values.append(item)


GUIDE_PROMPT = (
    "You turn ONE forum write-up about a <<VEHICLE>> (a how-to guide, or a post that lists the steps of a job) into "
    "the numbered steps of a wiki procedure. "
    "List EVERY action the author performs or tells the reader to do, in the order the write-up gives them, from the "
    "first preparation to the final check. One action per step, a short imperative sentence in your own words; do not "
    "copy the author's sentences. Keep each number, size and unit exactly as written, and write no number the write-up "
    "does not give. Do not add steps from your own knowledge, do not merge the whole job into a few steps, and do not "
    "stop before the write-up's last step. Skip jokes, thanks and commentary. If the text is not a procedure, return "
    'an empty list. Reply with one JSON object: {"steps": ["...", "..."]}.'
)


def guide_system(vehicle: str = GENERIC_VEHICLE) -> str:
    """The step call's prompt for one generation's vehicle (`Generation.prompt_vehicle`): a first-gen guide is never
    described to the model as a second-gen one."""
    return GUIDE_PROMPT.replace("<<VEHICLE>>", vehicle)


GUIDE_SCHEMA = {"type": "object", "properties": {"steps": {"type": "array", "items": {"type": "string"}}}, "required": ["steps"]}


def guide_steps(llm: LLM, thread_title: str, text: str, vehicle: str = GENERIC_VEHICLE) -> list[str]:
    """The whole step list of a guide chunk, from one call that can only answer with steps. Asked for every field at
    once, the 9B model splits a long write-up into many two-step facts whatever the prompt says (live, 2026-10-14: a
    2wd-to-4x4 guide came back as 26 fragments; this call returned it as one 66-step list)."""
    try:
        out = llm.chat_json(guide_system(vehicle), f"THREAD TITLE: {thread_title}\n\nGUIDE:\n{text}", GUIDE_SCHEMA)
    except LLMError:
        return []
    steps = out.get("steps") if isinstance(out, dict) else None
    if not isinstance(steps, list):
        return []
    return [" ".join(s.split()) for s in steps if isinstance(s, str) and s.strip()]


REWORD_SYSTEM = (
    "Rewrite ONE instruction from a car-repair guide as a short imperative sentence in different words. Keep its "
    "meaning and every number and unit exactly; add nothing. Do not reuse the original's wording for more than a few "
    'words in a row. Reply with one JSON object: {"step": "..."}.'
)
REWORD_SCHEMA = {"type": "object", "properties": {"step": {"type": "string"}}, "required": ["step"]}


def reword_copied(llm: LLM, steps: list[str], text: str) -> list[str]:
    """The exporter drops a step that shares a 12-word run with the source, and with it the whole procedure. The guide
    call copies a few sentences of a long write-up, so each copied step gets one rewording call. A rewording that
    still copies, changes a number or its unit, or comes back empty is not used: the step stays as it was and stays
    withheld."""
    out = []
    for step in steps:
        if has_long_overlap(step, text):
            try:
                ans = llm.chat_json(REWORD_SYSTEM, step, REWORD_SCHEMA)
            except LLMError:
                ans = None
            new = ans.get("step") if isinstance(ans, dict) else None
            new = " ".join(new.split()) if isinstance(new, str) else ""
            if new and not has_long_overlap(new, text) and same_measures(new, step):
                step = new
        out.append(step)
    return out


def apply_guide_steps(result: Extraction, steps: list[str]) -> Extraction:
    """A guide chunk holds one write-up, so its procedure is one fact. When the focused call found more steps than the
    longest procedure the full extraction returned, and at least as many as all its procedure fragments together (a
    call that stopped early must not replace ten two-step fragments with three steps), the fragments become one fact
    with those steps; the tools, parts, specs and tips they carried are kept on it, and the facts without steps stay as
    they are. Nothing is waived: every step is grounded and verified, and `complete` is judged on the whole list."""
    procs = [f for f in result.facts if f.steps]
    longest, together = max((len(f.steps) for f in procs), default=0), sum(len(f.steps) for f in procs)
    if not result.relevant or not steps or len(steps) <= longest or len(steps) < together:
        return result
    if (not procs and len(result.facts) != 1) or any(_scope(f) != _scope(procs[0]) for f in procs):
        return result
    if not procs:
        # the guide's own fact, which the extractor gave no steps; never a story or an opinion (v1 facts have no kind)
        procs = [f for f in result.facts[:1] if f.kind in ("procedure", "")]
        if not procs:
            return result
    topics = Counter(f.topic for f in procs)
    base = max(procs, key=lambda f: (topics[f.topic], len(f.steps)))
    merged = base.model_copy(deep=True)
    merged.steps, merged.summary = list(steps), ""   # a fragment's summary describes the fragment; fill_summary redoes it
    for f in procs:
        if f is not base:
            _carry_over(merged, f)
    gone = {id(f) for f in procs if f is not base}
    facts = [merged if f is base else f for f in result.facts if id(f) not in gone]
    return Extraction(relevant=True, facts=facts)


def extract_chunk(llm: LLM, system: str, schema: dict, source_name: str, thread_title: str, text: str) -> Extraction:
    """One extraction. The local model sometimes stops a numbered procedure early; when the source numbers more steps
    than came back, retry (a few times) and swap in the run with the most steps (without losing the rest of the first run). Everything still goes through grounding
    and the verifier, so a retry can only add candidate steps, never skip a check."""
    best = _extract_once(llm, system, schema, source_name, thread_title, text)
    want = numbered_steps(text)
    for _ in range(STEP_RETRIES):
        if not want or _most_steps(best) >= want:
            break
        try:
            again = _extract_once(llm, system, schema, source_name, thread_title, text)
        except LLMError:
            continue
        best = _merge_retry(best, again)
    return best


SUMMARY_PROMPT = (
    "You write the one-line summary of a wiki page about a <<VEHICLE>> repair or modification. "
    "Write ONE short sentence (at most 25 words) that says what the job is, restating only what the title, steps, "
    "tips and values below say, in their words. Do not state a purpose, benefit, cause, result, tool or part that is "
    "not written in the input. Do not write a number or a count unless it appears as a digit in the input. Do not "
    'mention forum users. Reply with one JSON object: {"summary": "..."}.'
)


def summary_system(vehicle: str = GENERIC_VEHICLE) -> str:
    return SUMMARY_PROMPT.replace("<<VEHICLE>>", vehicle)


SUMMARY_SCHEMA = {"type": "object", "properties": {"summary": {"type": "string"}}, "required": ["summary"]}


def fill_summary(llm: LLM, fact: Fact, vehicle: str = GENERIC_VEHICLE) -> None:
    """The extractor leaves `summary` empty on a small model whatever the prompt says, so write it in a second, tiny
    call from what was already extracted. The verifier checks it against the source like any other claim."""
    if fact.summary.strip() or not (fact.steps or fact.tips or fact.specs or fact.symptoms or fact.tools or fact.parts
                                    or fact.mistakes or fact.dtcs):
        return
    lines = [f"TITLE: {fact.title}", f"TOPIC: {fact.topic}"]
    lines += [f"SYMPTOM: {t}" for t in fact.symptoms] + [f"STEP {i}: {t}" for i, t in enumerate(fact.steps, 1)]
    lines += [f"TOOL: {t}" for t in fact.tools] + [f"PART: {pt.name} {pt.part_number}".strip() for pt in fact.parts[:8]]
    lines += [f"TIP: {t}" for t in fact.tips] + [f"MISTAKE: {t}" for t in fact.mistakes]
    lines += [f"CODE: {d.code} {d.description}".strip() for d in fact.dtcs[:8]]
    lines += [f"VALUE: {sp.item}: {sp.value} {sp.unit}".strip() for sp in fact.specs[:6]]
    try:
        out = llm.chat_json(summary_system(vehicle), "\n".join(lines), SUMMARY_SCHEMA)
    except LLMError:
        return
    text = out.get("summary") if isinstance(out, dict) else None
    if isinstance(text, str) and text.strip():
        fact.summary = " ".join(text.split())[:400]


def post_scoped_steps(llm: LLM, result: Extraction, text: str, thread_title: str,
                      vehicle: str = GENERIC_VEHICLE) -> Extraction:
    """A reply that numbers the steps of a job is a write-up too, but only guide chunks got the focused step call: the
    2026-12-14 pilot stored the six-step upper-arm reply (chunk 1651, post 21) as a procedure with no steps. For each
    post that numbers at least three steps, when exactly one procedure record cites that post alone and has fewer
    steps, the step call reads that post (never the rest of the chunk) and its list replaces the record's steps if it
    is longer. No record is created, and every step is still grounded and verified like any other."""
    if not result.relevant:
        return result
    for number in sorted({p.number for p in split_posts(text)}):
        ev = select(text, [number])
        want = numbered_steps(ev.source) if ev.attributed else 0
        if want < 3:
            continue
        owners = [f for f in result.facts if f.kind == "procedure" and sorted(set(f.posts)) == [number]]
        if len(owners) != 1 or len(owners[0].steps) >= want:
            continue
        steps = reword_copied(llm, guide_steps(llm, thread_title, ev.labelled, vehicle), text)
        if len(steps) > len(owners[0].steps):
            owners[0].steps = steps
    return result


# Literal codes a structured record should carry: OBD trouble codes and Nissan engine codes. Post headers are not read.
_DTC_LITERAL = re.compile(r"(?<![0-9A-Za-z])[PBCU][0-3][0-9A-F]{3}(?![0-9A-Za-z])", re.I)
_ENGINE_LITERAL = re.compile(r"(?<![0-9A-Za-z])(?:VQ|VK|VG|KA|QR|YD|ZD)\d{2}[A-Z]{0,4}(?![0-9A-Za-z])", re.I)


def missing_literals(result: Extraction, text: str) -> tuple[list[str], list[str]]:
    """The trouble codes and engine codes the chunk states (outside its post headers) that no record lists."""
    body = POST_HEADER.sub("", text)
    codes = sorted({m.group(0).upper() for m in _DTC_LITERAL.finditer(body)})
    engines = sorted({m.group(0).upper() for m in _ENGINE_LITERAL.finditer(body)})
    have_codes = {d.code.strip().upper() for f in result.facts for d in f.dtcs}
    have_engines = {e.strip().upper() for f in result.facts for e in f.engines}
    return [c for c in codes if c not in have_codes], [e for e in engines if e not in have_engines]


def literal_note(codes: list[str], engines: list[str]) -> str:
    parts = []
    if codes:
        parts.append("trouble codes " + ", ".join(codes))
    if engines:
        parts.append("engine codes " + ", ".join(engines))
    return ("MISSED LITERALS: the text states " + " and ".join(parts) + ", which no record lists. Add each to the "
            "record of the post that states it, and only where that post says it applies. Do not add any code the text "
            "does not state.")


def merge_literals(best: Extraction, again: Extraction, codes: list[str], engines: list[str], text: str) -> list[str]:
    """Take from the targeted retry only the missing codes the chunk states: onto the first run's record for the same
    job (`job_key`), or, for a trouble code with no such record, as the retry's record carrying only that code. An
    invented code, a code the first run already had, and every other change the retry made are not used. Returns
    what was recovered."""
    body = POST_HEADER.sub("", text)
    want_codes = {c for c in codes if dtc_grounded(c, body)}
    want_engines = {e for e in engines if grounded_terms([e], body)}
    recovered: list[str] = []
    for fact in again.facts:
        add_codes = [d for d in fact.dtcs if d.code.strip().upper() in want_codes]
        add_engines = [e for e in fact.engines if e.strip().upper() in want_engines]
        if not add_codes and not add_engines:
            continue
        target = next((f for f in best.facts if job_key(f) == job_key(fact)), None)
        if target is None:
            if not add_codes:
                continue
            target = fact.model_copy(deep=True)
            target.dtcs, target.engines = [], [e for e in target.engines if e.strip().upper() not in want_engines]
            best.facts.append(target)
        for d in add_codes:
            target.dtcs.append(d.model_copy(deep=True))
            want_codes.discard(d.code.strip().upper())
            recovered.append(d.code.strip().upper())
        for e in add_engines:
            target.engines.append(e.strip())
            want_engines.discard(e.strip().upper())
            recovered.append(e.strip().upper())
    return recovered


def extract_pending(cfg: Config, conn: sqlite3.Connection, llm: LLM, topics: TopicIndex, *, source_id: str | None = None,
                    limit: int | None = None, log: Log = print) -> int:
    """Process pending chunks (highest-priority threads first). Returns the number of chunks processed."""
    schemas: dict[str, dict] = {}
    prompts: dict[str, str] = {}   # one per generation: a first-gen source's chunks get the first-gen prompt and topics
    version = cfg.extract.get("version", 1)
    where, args = "c.status='pending'", []
    if source_id:
        where += " AND t.source_id=?"
        args.append(source_id)
    # The queue holds ids only and stops at the limit in SQL; each chunk's text is read when it is processed, and a
    # chunk another consumer finished in the meantime is skipped (the status is re-checked).
    queue = [r[0] for r in conn.execute(
        f"""SELECT c.id FROM chunks c JOIN threads t ON t.id=c.thread_id
            WHERE {where} ORDER BY t.priority, t.views DESC, t.id, c.idx LIMIT ?""",
        (*args, limit if limit else -1),
    )]
    processed = failures = 0
    for cid in queue:
        row = conn.execute(
            """SELECT c.id AS cid, c.text, c.attempts, t.id AS tid, t.title, s.name AS sname, s.id AS sid
               FROM chunks c JOIN threads t ON t.id=c.thread_id JOIN sources s ON s.id=t.source_id
               WHERE c.id=? AND c.status='pending'""", (cid,)).fetchone()
        if row is None:
            continue
        started = time.monotonic()
        gen = generations.source_generation(cfg, row["sid"]) or DEFAULT_GENERATION
        if gen not in prompts:
            prompts[gen] = build_system_prompt(cfg, topics, gen)
            schemas[gen] = extraction_schema(version, topics.titles(gen))
        system, schema = prompts[gen], schemas[gen]
        vehicle = generations.by_id(cfg)[gen].prompt_vehicle
        try:
            result = extract_chunk(llm, system, schema, row["sname"], row["title"], row["text"])
            codes, engines = missing_literals(result, row["text"]) if result.relevant else ([], [])
            if codes or engines:
                # one targeted retry; only the missing codes the chunk states are taken from it (merge_literals)
                try:
                    again = _extract_once(llm, system, schema, row["sname"], row["title"], row["text"],
                                          literal_note(codes, engines))
                    recovered = merge_literals(result, again, codes, engines, row["text"])
                except LLMError:
                    recovered = []
                conn.execute("INSERT INTO log(ts, msg) VALUES(?, ?)", (now(), (
                    f"chunk {row['cid']}: literal codes missing from extraction: {', '.join(codes + engines)}; "
                    f"targeted retry recovered: {', '.join(recovered) or 'none'}")))
            if is_guide_chunk(row["text"]):
                steps = reword_copied(llm, guide_steps(llm, row["title"], row["text"], vehicle), row["text"])
                result = apply_guide_steps(result, steps)
            elif version == 2:
                result = post_scoped_steps(llm, result, row["text"], row["title"], vehicle)
        except LLMError as exc:
            failures += 1
            attempts = row["attempts"] + 1
            status = "error" if attempts >= 3 else "pending"
            conn.execute("UPDATE chunks SET attempts=?, status=?, error=? WHERE id=?", (attempts, status, str(exc)[:400], row["cid"]))
            if status == "error":  # surface permanent failures on the thread so run/status/open_questions see them
                conn.execute("UPDATE threads SET status='error', error=? WHERE id=?", (f"extraction failed: {str(exc)[:200]}", row["tid"]))
            conn.commit()
            log(f"  chunk {row['cid']}: {exc}")
            if failures >= cfg.extract.max_consecutive_failures:
                log("  too many consecutive LLM failures; stopping (is the model server running?)")
                break
            continue
        failures = 0
        stored = 0
        dropped = 0
        if result.relevant:
            kept: list[Fact] = []
            for fact in result.facts:
                source = row["text"]
                if version == 2:
                    fact.extraction_version = 2
                    fact.title = fact.topic
                    fact.posts = sorted(set(fact.posts))
                    # an invalid or ambiguous citation is kept as given: every later stage sees it as such
                    # (no attribution, posts claim unsupported) instead of mistaking it for "no citation"
                    ev = select(source, fact.posts)
                    source = ev.source if ev.attributed else POST_HEADER.sub("", source)
                # Applicability metadata is only kept when the source text itself mentions it.
                lo, hi = cfg.scope.years
                for field, values in sort_applicability(fact, source).items():
                    setattr(fact, field, values)
                stated = fact.years
                if stated and not any(lo <= y <= hi for y in stated):
                    continue  # only model years no generation of the wiki covers
                fact.years = [y for y in stated if lo <= y <= hi]
                fact.trims = grounded_terms(fact.trims, source)
                fact.engines = grounded_terms(fact.engines, source)
                fact.drivetrain = grounded_terms(fact.drivetrain, source)
                fact.shared_platform = grounded_terms(fact.shared_platform, source)  # type: ignore[assignment]
                if version == 2:
                    fact.conditions = grounded_terms(fact.conditions, source)
                    fact.dtcs = [d for d in fact.dtcs if dtc_grounded(d.code, source)]
                    if fact.outcome and not ground_fact(fact, source)["outcome"]:
                        fact.outcome.duration = ""
                    if fact.kind in ("experience", "opinion"):
                        fact.steps = []
                    if is_hollow_spec(fact) or is_repeat(fact, kept):
                        dropped += 1
                        continue
                    kept.append(fact)
                fill_summary(llm, fact, vehicle)
                conn.execute(
                    "INSERT INTO facts(thread_id, chunk_id, fact_json, grounding_json, created_at) VALUES(?,?,?,?,?)",
                    (row["tid"], row["cid"], fact.model_dump_json(), json.dumps(ground_fact(fact, source)), now()),
                )
                stored += 1
        conn.execute("UPDATE chunks SET status=?, error='' WHERE id=?", ("done" if stored else "irrelevant", row["cid"]))
        processed += 1
        conn.execute(
            """UPDATE threads SET status='extracted', error=''
               WHERE id=? AND status != 'revised' AND NOT EXISTS (SELECT 1 FROM chunks WHERE thread_id=? AND status IN ('pending','error'))""",
            (row["tid"], row["tid"]),
        )
        conn.commit()
        note = f", {dropped} empty or repeated record(s) dropped" if dropped else ""
        log(f"  chunk {row['cid']}: {stored} fact(s){note} in {time.monotonic() - started:.0f}s  [{row['title'][:50]}]")
    return processed


def resummarize(conn: sqlite3.Connection, llm: LLM, *, redo: bool = False, log: Log = print,
                cfg: Config | None = None) -> int:
    """Write (or with `redo`, rewrite) the summary of stored facts. A changed summary loses its verdicts (they judged
    the old text), so the next `xw verify` re-checks it. Returns the number of summaries changed. With `cfg`, each
    summary call names the vehicle of the fact's source generation, as extraction does."""
    from .verify import claims_for_fact
    changed = 0
    vehicles = {g.id: g.prompt_vehicle for g in generations.load(cfg)} if cfg is not None else {}
    for row in conn.execute("""SELECT f.id, f.fact_json, t.source_id FROM facts f JOIN threads t ON t.id=f.thread_id
                               ORDER BY f.id""").fetchall():
        fact = Fact.model_validate_json(row["fact_json"])
        if fact.summary.strip() and not redo:
            continue
        vehicle = GENERIC_VEHICLE
        if cfg is not None:
            vehicle = vehicles.get(generations.source_generation(cfg, row["source_id"]) or DEFAULT_GENERATION, vehicle)
        before = dict(claims_for_fact(fact))
        old, fact.summary = fact.summary, ""
        fill_summary(llm, fact, vehicle)
        if not fact.summary or fact.summary == old:
            fact.summary = old
            continue
        conn.execute("UPDATE facts SET fact_json=? WHERE id=?", (fact.model_dump_json(), row["id"]))
        after = dict(claims_for_fact(fact))   # every claim whose text embeds the summary (kind, job, posts, ...) changed too
        stale = [k for k in before.keys() | after.keys() if before.get(k) != after.get(k)]
        conn.executemany("DELETE FROM verdicts WHERE fact_id=? AND claim_key=?", [(row["id"], k) for k in stale])
        conn.commit()
        changed += 1
        log(f"  fact {row['id']}: {fact.summary[:100]}")
    return changed

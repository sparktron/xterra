"""Second pass: the local model fact-checks every claim another call extracted, against the source text.

A model checking its own work is a filter, not proof (it can repeat the same mistake), so this layer
is combined with deterministic evidence checks (grounding.py), multi-thread agreement for
safety-critical values (export.py) and an optional Claude review of source excerpts (review.py).
The verifier fails closed: a claim it does not explicitly return as "supported" is not supported.

Decoys: every call also carries one or two planted false claims (a real claim with one number changed to a
number the source never states, or a real claim with an invented torque step appended). A verifier that calls a
decoy "supported" is rubber-stamping, so that call's verdicts are discarded; after a second failed attempt every
claim in it is stored as `decoy_failed` and withheld. `decoy_checks` records the rate per fact (`xw status`).
"""
from __future__ import annotations

import random
import re
import sqlite3
from collections import defaultdict
from typing import Any, Callable

from .config import Config
from .db import now
from .evidence import select
from .grounding import sort_applicability, spec_grounded
from .llm import LLM, LLMError
from .schemas import Fact
from .topics import DEFAULT_GENERATION, TopicIndex

Log = Callable[[str], None]

VERDICTS = ("supported", "partial", "unsupported")
DECOY_FAILED = "decoy_failed"   # stored local verdict: the call judging this claim also accepted a planted false claim
VERIFY_SCHEMA = {
    "type": "object",
    "properties": {
        "verdicts": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"id": {"type": "integer"}, "verdict": {"type": "string", "enum": list(VERDICTS)}},
                "required": ["id", "verdict"],
            },
        }
    },
    "required": ["verdicts"],
}
MAX_CLAIMS_PER_CALL = 30
DECOY_ATTEMPTS = 2
DIFFICULTY_WORDS = {1: "very easy", 2: "easy", 3: "moderate", 4: "hard", 5: "very hard"}
_NUM = re.compile(r"\d+(?:\.\d+)?")


def claims_for_fact(fact: Fact) -> list[tuple[str, str]]:
    """(claim_key, claim_text) for everything the exporter publishes from a fact: prose, values and metadata."""
    out: list[tuple[str, str]] = []
    if fact.summary:
        out.append(("summary", fact.summary))
    if fact.kind:
        out.append(("kind", f"The source presents this information as {fact.kind}: {fact.summary or fact.topic}"))
    out += [(f"condition:{i}", f"This report applies under these conditions: {condition}")
            for i, condition in enumerate(fact.conditions)]
    if fact.outcome and fact.outcome.status != "unknown":
        duration = f" (follow-up: {fact.outcome.duration})" if fact.outcome.duration else ""
        out.append(("outcome", f"The source reports that this fix {fact.outcome.status}{duration}."))
    if fact.extraction_version >= 2 and fact.topic.strip():
        # the page a v2 fact lands on (Task 08); a rejected `job` claim sends the fact to the unrouted queue
        # the title is ours, so the claim asks where the report belongs, not whether the author used those words
        out.append(("job", f"This report belongs on the wiki page \"{fact.topic.strip()}\": " + (fact.summary or "")))
    if fact.posts:
        out.append(("posts", "The supplied post bodies support this report: " + (fact.summary or fact.topic)))
    out += [(f"symptom:{i}", t) for i, t in enumerate(fact.symptoms)]
    out += [(f"step:{i}", t) for i, t in enumerate(fact.steps)]
    if fact.steps:
        # each step can be true while the list still drops one; the procedure publishes only if this holds too
        out.append(("complete", "These steps are the whole procedure the source gives for this job, with no step, "
                                "precaution or required part left out: " + "; ".join(fact.steps)))
    out += [(f"tool:{i}", f"Tool needed: {t}") for i, t in enumerate(fact.tools)]
    out += [(f"tip:{i}", t) for i, t in enumerate(fact.tips)]
    out += [(f"mistake:{i}", t) for i, t in enumerate(fact.mistakes)]
    out += [(f"spec:{i}", f"{s.item}: {s.value} {s.unit}".strip()) for i, s in enumerate(fact.specs)]
    out += [(f"spec-map:{i}", f"The source states {s.item}: {s.value} {s.unit} as a specification for "
             f"{s.mapping.component}, measurement {s.mapping.measure}, vehicle variant {s.mapping.variant}.")
            for i, s in enumerate(fact.specs) if s.mapping]
    out += [(f"part:{i}", _part_claim(p)) for i, p in enumerate(fact.parts)]
    out += [(f"dtc:{i}", _dtc_claim(d)) for i, d in enumerate(fact.dtcs)]
    out += [(f"diagram:{i}", f"The source identifies this exact link as a parts or service diagram: {url}")
            for i, url in enumerate(fact.diagram_links)]
    applies = _applies_claim(fact)
    if applies:
        out.append(("applies", applies))
    if fact.shared_platform:
        out.append(("platform", "The same part or procedure also applies to the Nissan " + " and the Nissan ".join(fact.shared_platform) + "."))
    if fact.difficulty:
        out.append(("difficulty", f"The source indicates this job is {DIFFICULTY_WORDS[fact.difficulty]}."))
    if fact.est_time:
        out.append(("time", f"The job takes about {fact.est_time}."))
    return [(key, _one_line(text)) for key, text in out]


def shown_claims(fact: Fact, text: str) -> list[tuple[str, str]]:
    """The claims as they publish: `export.load_rows` sorts the applicability fields against the fact's evidence in chunk
    `text`, so the verifier, the reviewer, a person and the verdict's identity must all use the same sorted claim, not
    the stored fact's."""
    return claims_for_fact(fact.model_copy(update=sort_applicability(fact, select(text, fact.posts).source)))


def _one_line(text: str) -> str:
    return " ".join(str(text).split())


def _applies_claim(fact: Fact) -> str:
    """Years, trims, engines and drivetrain are printed in each page's front matter, so they are claims too."""
    parts = []
    if fact.years or fact.year_ranges:
        parts.append("model years " + ", ".join([*map(str, fact.years), *fact.year_ranges]))
    for label, values in (("trims", fact.trims), ("engines", fact.engines), ("drivetrain", fact.drivetrain)):
        if values:
            parts.append(f"{label} " + ", ".join(values))
    return f"This repair, part or information applies to {'; '.join(parts)}." if parts else ""


def _part_claim(p) -> str:
    """Everything the exporter publishes about a part (name, number AND notes) must be verified."""
    claim = f"Part: {p.name} {p.part_number}".strip()
    return _one_line(claim + (f". Note: {p.notes}" if p.notes else ""))


def _dtc_claim(d) -> str:
    """Everything the DTC table publishes (description, causes, tests, fix) must be verified."""
    claim = f"Trouble code {d.code}: {d.description}".strip()
    if d.causes:
        claim += ". Possible causes: " + "; ".join(d.causes)
    if d.tests:
        claim += ". Tests: " + "; ".join(d.tests)
    if d.fix:
        claim += f". Fix: {d.fix}"
    return _one_line(claim)


def _with_scope(claims: list[tuple[str, str]], topic: str, index: TopicIndex, generation: str) -> list[tuple[str, str]]:
    """The claims as sent to the verifier: the `job` claim also says what its page covers, as the extractor was told.
    Our page description is not part of the claim, so it is never stored and does not change a verdict's identity."""
    title = topic.strip()
    scope = next((t.scope for t in index.topics_for(generation) if t.title == title), "")
    return [(k, c.replace(f'"{title}":', f'"{title}" (which also covers: {scope}):', 1) if k == "job" and scope else c)
            for k, c in claims]


# ---- decoys ---------------------------------------------------------------------------------------
def _fresh_number(tok: str, source_text: str, rng: random.Random) -> str:
    """A number near `tok`, in the same format, that does not appear anywhere in the source."""
    decimals = len(tok.split(".")[1]) if "." in tok else 0
    base = float(tok)
    for _ in range(100):
        delta = rng.choice((1, 2, 3, 5, 7, 10, 15, 20, 25, 40)) * (0.5 if decimals else 1)
        cand = base - delta if base - delta > 0 and rng.random() < 0.4 else base + delta
        text = f"{cand:.{decimals}f}"
        if text != tok and not spec_grounded(text, "", source_text):
            return text
    return f"{base + 997:.{decimals}f}"


def make_decoy(claim: str, source_text: str, rng: random.Random) -> str:
    """A claim that is false against `source_text` by construction: it states a number the source never states."""
    nums = list(_NUM.finditer(claim))
    if nums:
        m = rng.choice(nums)
        return claim[: m.start()] + _fresh_number(m.group(), source_text, rng) + claim[m.end():]
    n = _fresh_number(str(rng.randint(20, 90)), source_text, rng)
    return f"{claim.rstrip('. ')}, then torque the bolts to {n} ft-lb."


def _new_stats() -> dict[str, int]:
    return {"calls": 0, "decoys": 0, "accepted": 0, "discarded": 0}


def _judge(llm: LLM, system: str, source_text: str, batch: list[tuple[str, str]], attempt: int,
           stats: dict[str, int]) -> tuple[dict[str, str], bool]:
    """One verifier call over `batch` plus planted decoys. Returns (verdicts for real claims, decoys all caught)."""
    rng = random.Random("\x1f".join([source_text, *(t for _, t in batch), str(attempt)]))
    # a page title with one number changed is still a filing question, not a false statement about the source
    real = [text for key, text in batch if key != "job"] or ["The source supports this report"]
    decoys = [make_decoy(rng.choice(real), source_text, rng) for _ in range(1 if len(batch) < 10 else 2)]
    items: list[tuple[str | None, str]] = list(batch) + [(None, d) for d in decoys]
    rng.shuffle(items)
    listing = "\n".join(f"{n}. {text}" for n, (_, text) in enumerate(items, 1))
    raw = llm.chat_json(system, f"SOURCE TEXT:\n{source_text}\n\nCLAIMS:\n{listing}", VERIFY_SCHEMA)
    got: dict[int, str] = {}
    responses = raw.get("verdicts") if isinstance(raw, dict) else None
    if not isinstance(responses, list) or len(responses) != len(items):
        raise LLMError("Missing or extra verifier responses")
    for item in responses:
        if not isinstance(item, dict) or type(item.get("id")) is not int:
            raise LLMError("Malformed verifier response")
        idx = item["id"] - 1
        if idx in got or not 0 <= idx < len(items) or item.get("verdict") not in VERDICTS:
            raise LLMError("Duplicate or invalid verifier response")
        got[idx] = item["verdict"]
    accepted = sum(1 for i, (key, _) in enumerate(items) if key is None and got.get(i) == "supported")
    stats["calls"] += 1
    stats["decoys"] += len(decoys)
    stats["accepted"] += accepted
    return {items[i][0]: v for i, v in got.items() if items[i][0] is not None}, accepted == 0  # type: ignore[misc]


def _verify_once(llm: LLM, system: str, source_text: str, claims: list[tuple[str, str]], stats: dict[str, int],
                 salt: int) -> dict[str, str]:
    """One full pass over `claims`: malformed batches retry, then remain incomplete; anything judged in a call that
    also accepted a decoy (twice) is 'decoy_failed'. `salt` changes the planted decoys between passes."""
    verdicts = {key: "unsupported" for key, _ in claims}
    for start in range(0, len(claims), MAX_CLAIMS_PER_CALL):
        batch = claims[start : start + MAX_CLAIMS_PER_CALL]
        for attempt in range(DECOY_ATTEMPTS):
            try:
                result, clean = _judge(llm, system, source_text, batch, attempt + DECOY_ATTEMPTS * salt, stats)
            except LLMError:
                stats["discarded"] += 1
                if attempt + 1 == DECOY_ATTEMPTS:
                    raise
                continue
            if clean:
                verdicts.update(result)
                break
            stats["discarded"] += 1
        else:
            verdicts.update({key: DECOY_FAILED for key, _ in batch})
    return verdicts


def consensus(passes: list[dict[str, str]]) -> dict[str, str]:
    """Combine verifier passes. `supported` only when EVERY pass said supported. A decoy failure in any pass stands.
    Passes that disagree where one said supported are `partial` (the verifier cannot decide); passes that all
    refused agree on the worse of what they said."""
    out: dict[str, str] = {}
    for key in passes[0]:
        vs = [p.get(key, "unsupported") for p in passes]
        if DECOY_FAILED in vs:
            out[key] = DECOY_FAILED
        elif len(set(vs)) == 1:
            out[key] = vs[0]
        elif "supported" in vs:
            out[key] = "partial"
        else:
            out[key] = "unsupported" if "unsupported" in vs else "partial"
    return out


def verify_claims(llm: LLM, system: str, source_text: str, claims: list[tuple[str, str]],
                  stats: dict[str, int] | None = None, runs: int = 1) -> dict[str, str]:
    """Return {claim_key: verdict}. With `runs` > 1 the whole judgement is repeated (every pass shuffles the claims and
    plants its own decoys) and a claim is 'supported' only if every pass supported it: a single run of the small
    local model flips about 30% of its answers."""
    stats = stats if stats is not None else _new_stats()
    passes = [_verify_once(llm, system, source_text, claims, stats, n) for n in range(max(1, runs))]
    return passes[0] if len(passes) == 1 else consensus(passes)


def decoy_stats(conn: sqlite3.Connection) -> dict[str, Any]:
    r = conn.execute("SELECT COALESCE(SUM(calls),0) c, COALESCE(SUM(decoys),0) d, COALESCE(SUM(accepted),0) a, "
                     "COALESCE(SUM(discarded),0) x FROM decoy_checks").fetchone()
    return {"calls": r["c"], "decoys": r["d"], "accepted": r["a"], "discarded_calls": r["x"],
            "decoy_accept_rate": (r["a"] / r["d"]) if r["d"] else None}


def verify_pending(cfg: Config, conn: sqlite3.Connection, llm: LLM, *, limit: int | None = None, redo: bool = False,
                   log: Log = print, source=None) -> int:
    """Verify every claim that has no local verdict yet (so claims added to `claims_for_fact` later get checked on
    existing facts). `redo` re-verifies everything. Returns the number of facts verified."""
    system = (cfg.root / "prompts" / "verify.md").read_text(encoding="utf-8")
    runs = int(cfg.verify.get("consensus_runs") or 1)
    from .generations import source_generation
    from .identity import identities, invalid
    index = TopicIndex(cfg.topics)
    if redo:
        # Commit invalidation before any calls, even if the process stops on the first one.
        conn.execute("DELETE FROM verdict_identity WHERE by='local' AND (? IS NULL OR fact_id IN "
                     "(SELECT f.id FROM facts f JOIN threads t ON t.id=f.thread_id WHERE t.source_id=?))", (source, source))
        conn.commit()
    expired = invalid(conn, runs)
    have: dict[int, set[str]] = defaultdict(set)
    if not redo:
        stale = 0
        for v in conn.execute("SELECT v.fact_id, v.claim_key, v.verdict, COALESCE(r.runs, 1) AS runs FROM verdicts v "
                              "LEFT JOIN verdict_runs r ON r.fact_id=v.fact_id AND r.claim_key=v.claim_key WHERE v.by='local'"):
            if v["runs"] >= runs and (v["fact_id"], v["claim_key"], "local") not in expired:
                if v["verdict"] in VERDICTS:
                    have[v["fact_id"]].add(v["claim_key"])
            else:
                stale += 1
        if stale:
            log(f"  {stale} stored verdict(s) no longer count (fewer than {runs} pass(es), or the claim or source changed)")
    from .jobs import deferred
    skip = deferred(cfg, conn, source)   # v2 facts with no job: no verifier calls until their job exists
    if skip:
        log(f"  deferring {len(skip)} fact(s) with no job in their generation; they are verified once topics.yaml has their job")
    # Queue: ids and fact JSON only; a fact's chunk text is read when that fact is verified, so a limit or an early
    # stop never loads every chunk.
    queue = conn.execute("SELECT f.id, f.fact_json FROM facts f JOIN threads t ON t.id=f.thread_id "
                         "WHERE (? IS NULL OR t.source_id=?) ORDER BY f.id", (source, source)).fetchall()
    done = failures = 0
    for head in queue:
        if limit and done >= limit:
            break
        if head["id"] in skip:
            continue
        fact = Fact.model_validate_json(head["fact_json"])
        # sorting the applicability needs the chunk, but it can only reword or remove `applies`, never add a claim
        stored = [key for key, _ in claims_for_fact(fact)]
        if ("_none" in have[head["id"]] if not stored else all(key in have[head["id"]] for key in stored)):
            continue
        row = conn.execute("SELECT f.id, f.fact_json, c.text, t.source_id FROM facts f JOIN chunks c ON c.id=f.chunk_id "
                           "JOIN threads t ON t.id=f.thread_id WHERE f.id=?", (head["id"],)).fetchone()
        if row is None or row["fact_json"] != head["fact_json"]:
            continue   # deleted or rewritten since the queue was read; the next run sees the current version
        all_claims = shown_claims(fact, row["text"])
        claims = [c for c in all_claims if c[0] not in have[row["id"]]]
        if not all_claims and "_none" not in have[row["id"]]:
            conn.execute("INSERT OR REPLACE INTO verdicts(fact_id, claim_key, by, verdict, created_at) VALUES(?,?,?,?,?)",
                         (row["id"], "_none", "local", "supported", now()))
            conn.execute("INSERT OR REPLACE INTO verdict_runs(fact_id, claim_key, runs) VALUES(?,?,?)", (row["id"], "_none", runs))
            conn.commit()
            done += 1
            continue
        if not claims:
            continue
        stats = _new_stats()
        try:
            # the cited posts with their headers, so the verifier sees who said what; an invalid or ambiguous
            # citation is judged against the whole chunk and its posts claim is unsupported without a model call
            ev = select(row["text"], fact.posts)
            unattributed = bool(fact.posts) and not ev.attributed
            if unattributed:
                claims = [(key, claim) for key, claim in claims if key != "posts"]
            claims = _with_scope(claims, fact.topic, index, source_generation(cfg, row["source_id"]) or DEFAULT_GENERATION)
            verdicts = verify_claims(llm, system, ev.labelled, claims, stats, runs=runs) if claims else {}
            if unattributed and "posts" not in have[row["id"]]:
                verdicts["posts"] = "unsupported"
        except LLMError as exc:
            failures += 1
            conn.execute("INSERT INTO log(ts,msg) VALUES(?,?)", (now(), f"verification failed for fact {row['id']}"))
            conn.commit()
            log(f"  fact {row['id']}: {exc}")
            if failures >= cfg.extract.max_consecutive_failures:
                log("  too many consecutive LLM failures; stopping verification")
                break
            continue
        failures = 0
        conn.executemany(
            "INSERT OR REPLACE INTO verdicts(fact_id, claim_key, by, verdict, created_at) VALUES(?,?,?,?,?)",
            [(row["id"], key, "local", verdict, now()) for key, verdict in verdicts.items()],
        )
        conn.executemany("INSERT OR REPLACE INTO verdict_runs(fact_id, claim_key, runs) VALUES(?,?,?)",
                         [(row["id"], key, runs) for key in verdicts])
        # Bind the snapshot actually sent, even if an editor changed it during inference.
        hashes = identities(row["fact_json"], row["text"])
        conn.executemany("INSERT OR REPLACE INTO verdict_identity VALUES(?,?,?,?)",
                         [(row["id"], key, "local", hashes[key]) for key in verdicts])
        conn.execute("INSERT INTO decoy_checks(fact_id, calls, decoys, accepted, discarded, created_at) VALUES(?,?,?,?,?,?)",
                     (row["id"], stats["calls"], stats["decoys"], stats["accepted"], stats["discarded"], now()))
        conn.commit()
        done += 1
        counts = {v: list(verdicts.values()).count(v) for v in (*VERDICTS, DECOY_FAILED)}
        decoy_note = f"; decoys accepted {stats['accepted']}/{stats['decoys']}" if stats["accepted"] else ""
        log(f"  fact {row['id']}: {counts['supported']} supported, {counts['partial']} partial, {counts['unsupported']} unsupported"
            + (f", {counts[DECOY_FAILED]} discarded (verifier accepted a decoy)" if counts[DECOY_FAILED] else "") + decoy_note)
    from .triage import reapply_decisions

    reapply_decisions(conn)   # new facts (after a re-extraction) inherit the human's earlier decisions
    return done

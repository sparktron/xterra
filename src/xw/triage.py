"""Human triage: you confirm or reject whatever the pipeline is not sure about.

`xw triage` walks the low-confidence claims one at a time, with the source excerpt next to each, and stores your
answer as a `human` verdict, which outranks Claude's and the local verifier's (`export.gate`). Low confidence means:

  0. Claude reviewed it and answered `needs_human`, or it is a safety-critical value held in pending_verification.md
  1. the local verifier answered `partial`, or could not be trusted on that call (it accepted a planted false claim),
     or Claude found a procedure's steps right but its list possibly incomplete (it shows as [Partial])

Claims Claude approved or rejected, claims you already decided, and claims the verifier called `supported` are not
shown, and nothing that fails the deterministic evidence checks (a number or part number that is not in the source,
copied text) is ever shown: no answer from anyone can publish those.

Decisions have an append-only history. They carry across re-extraction and `verify --redo` when the claim,
evidence and applicability still match. Replacements and withdrawals link to the previous answer.

Answers: `a` approve, `r` reject, `p` (completeness claims only) the steps are right but the list may be incomplete,
so the procedure publishes marked [Partial]; anything typed after the letter is stored as your note. `s` skips,
`u` undoes your last answer, `q` quits.

A Claude correction that changes a number (corrections.py) is shown first, as kind `correction`, with the extracted
wording and Claude's beside the excerpt: `a` lets the correction stand, `r` throws it away (the claim keeps its old
wording and verdicts).
"""
from __future__ import annotations

import re
import sqlite3
import textwrap
from collections import Counter
from typing import Any, Callable

from . import corrections
from .config import Config
from .corrections import claim_hash  # noqa: F401  (kept for callers using the correction content key)
from .db import now
from .identity import decision_claims
from .review import build_queue
from .schemas import Fact
from .topics import TopicIndex

Out = Callable[[str], None]
PRIORITY_LABELS = {0: "Claude was unsure, a safety value awaits corroboration, or Claude's correction changes a number",
                   1: "verifier answered partial / could not be trusted, or a procedure is published as [Partial]"}
WIDTH = 100


def _split(item_id: str) -> tuple[int, str]:
    m = re.match(r"^f(\d+):(.+)$", item_id)
    assert m, item_id
    return int(m.group(1)), m.group(2)


def triage_queue(cfg: Config, conn: sqlite3.Connection, topics: TopicIndex, *, kinds: set[str] | None = None,
                 page: str | None = None) -> list[dict[str, Any]]:
    reapply_decisions(conn)
    items = build_queue(cfg, conn, topics, triage=True)
    if kinds:
        items = [i for i in items if i["kind"] in kinds]
    if page:
        items = [i for i in items if page.lower() in i["page"].lower()]
    table = corrections.load_accepted(conn)
    for item in items:
        if item["kind"] != "correction":
            entry = _decision_context(conn, item, table)
            item["decision_signature"] = entry[2] if entry else ""
    # same page together, so the source context carries over from one claim to the next
    items.sort(key=lambda i: (i["priority"], i["page"], _split(i["id"])[0], _split(i["id"])[1]))
    return items


def summarize_queue(items: list[dict[str, Any]]) -> str:
    if not items:
        return "Nothing is waiting for a human decision."
    lines = [f"{len(items)} claim(s) waiting for a human decision:"]
    for prio, n in sorted(Counter(i["priority"] for i in items).items()):
        lines.append(f"  {n:4d}  {PRIORITY_LABELS.get(prio, prio)}")
    lines.append("by kind: " + ", ".join(f"{k} {n}" for k, n in sorted(Counter(i["kind"] for i in items).items())))
    risky = Counter(i["risk"] for i in items if i["risk"])
    if risky:
        lines.append("take extra care with: " + ", ".join(f"{n} {k}" for k, n in risky.most_common()))
    lines.append("pages with the most: " + "; ".join(f"{p} ({n})" for p, n in Counter(i["page"] for i in items).most_common(5)))
    return "\n".join(lines)


# ---- decisions --------------------------------------------------------------------------------------------
def _decision_context(conn, item, table):
    fid, key = _split(item["id"])
    row = conn.execute("SELECT f.fact_json, f.thread_id, c.text, c.revision_id FROM facts f "
                       "JOIN chunks c ON c.id=f.chunk_id WHERE f.id=?", (fid,)).fetchone()
    if row and row["thread_id"] == item["thread_id"]:
        fact = Fact.model_validate_json(row["fact_json"])
        claim, signature = decision_claims(fact, row["thread_id"], row["text"], row["revision_id"], table).get(key, ("", ""))
        if signature and claim == item["claim"] and item.get("decision_signature", signature) == signature:
            return fid, key, signature
    return None


def _append_event(conn, item, key, signature, verdict, note, created):
    thread = item["thread_id"]
    conn.execute(
        "INSERT INTO human_decision_events(thread_id,claim_key,signature,claim_text,verdict,note,created_at,supersedes_id) "
        "VALUES(?,?,?,?,?,?,?,(SELECT id FROM human_decision_events WHERE thread_id=? AND claim_key=? AND signature=? "
        "ORDER BY id DESC LIMIT 1))",
        (thread, key, signature, item["claim"], verdict, note, created, thread, key, signature))


def _materialize(conn, fid, key, claim, signature, verdict, note, created):
    if key == "complete":
        corrections.record_judged_list(conn, fid, "human", claim)
    conn.execute("INSERT OR REPLACE INTO verdicts(fact_id,claim_key,by,verdict,note,created_at) VALUES(?,?,'human',?,?,?)",
                 (fid, key, verdict, note, created))
    conn.execute("INSERT OR REPLACE INTO verdict_identity VALUES(?,?,'human',?)", (fid, key, signature))


def decide(conn: sqlite3.Connection, item: dict[str, Any], verdict: str, note: str = "") -> bool:
    if item["kind"] == "correction":
        corrections.decide_pending(conn, item["thread_id"], item["claim_kind"], item["claim_hash"], verdict == "approve", note)
        return True
    with conn:
        if not conn.in_transaction:
            conn.execute("BEGIN IMMEDIATE")
        entry = _decision_context(conn, item, corrections.load_accepted(conn))
        if entry is None:
            return False
        fid, key, signature = entry
        created, note = now(), note[:500]
        _append_event(conn, item, key, signature, verdict, note, created)
        _materialize(conn, fid, key, item["claim"], signature, verdict, note, created)
    return True


def undo(conn: sqlite3.Connection, item: dict[str, Any]) -> None:
    if item["kind"] == "correction":
        corrections.reopen(conn, item["thread_id"], item["claim_kind"], item["claim_hash"])
        return
    with conn:
        if not conn.in_transaction:
            conn.execute("BEGIN IMMEDIATE")
        entry = _decision_context(conn, item, corrections.load_accepted(conn))
        if entry is None:
            return
        _, key, signature = entry
        _append_event(conn, item, key, signature, None, "", now())
        conn.execute("DELETE FROM verdicts WHERE by='human' AND claim_key=? AND fact_id IN "
                     "(SELECT fact_id FROM verdict_identity WHERE by='human' AND claim_key=? AND signature=?)",
                     (key, key, signature))
        conn.execute("DELETE FROM verdict_identity WHERE by='human' AND claim_key=? AND signature=?", (key, signature))


def reapply_decisions(conn: sqlite3.Connection) -> int:
    """Materialize the latest active decision for each matching context."""
    with conn:
        if not conn.in_transaction:
            conn.execute("BEGIN IMMEDIATE")
        saved = {(thread, key, sig): (verdict, note, created)
                 for thread, key, sig, verdict, note, created in conn.execute(
                     "SELECT thread_id,claim_key,signature,verdict,note,created_at FROM human_decision_events e "
                     "WHERE verdict IS NOT NULL AND NOT EXISTS "
                     "(SELECT 1 FROM human_decision_events WHERE supersedes_id=e.id)")}
        if not saved:
            return 0
        have = {(fid, key): (sig, verdict, note, created)
                for fid, key, sig, verdict, note, created in conn.execute(
                    "SELECT fact_id,claim_key,signature,verdict,note,created_at FROM verdicts "
                    "JOIN verdict_identity USING(fact_id,claim_key,by) WHERE by='human'")}
        added, table = 0, corrections.load_accepted(conn)
        for fid, thread, raw, source, revision in conn.execute(
                "SELECT f.id,f.thread_id,f.fact_json,c.text,c.revision_id FROM facts f "
                "JOIN chunks c ON c.id=f.chunk_id WHERE f.thread_id IN "
                "(SELECT thread_id FROM human_decision_events)"):
            fact = Fact.model_validate_json(raw)
            for key, (claim, sig) in decision_claims(fact, thread, source, revision, table).items():
                hit = saved.get((thread, key, sig))
                if hit and have.get((fid, key)) != (sig, *hit):
                    _materialize(conn, fid, key, claim, sig, *hit)
                    added += 1
        return added


# ---- the interactive loop -----------------------------------------------------------------------------------
def render(item: dict[str, Any], pos: int, total: int, excerpt_chars: int = 1200) -> str:
    wrap = lambda t, ind="": textwrap.fill(t, WIDTH, initial_indent=ind, subsequent_indent=ind)  # noqa: E731
    lines = ["", "=" * WIDTH, f"[{pos}/{total}]  {item['page']}   ({item['kind']}, local verifier: {item['local_verdict']})",
             f"why asked: {item['why_queued']}"]
    if item["risk"]:
        lines.append(f"!! {item['risk'].upper()}: your approval publishes it" + (" without a second source." if item["risk"] ==
                                                                                 "safety-critical value" else "."))
    if item["kind"] == "correction":
        lines += ["", "CLAIM AS EXTRACTED:", wrap(item["claim"], "  "), "", "CLAUDE'S CORRECTION:", wrap(item["corrected"], "  ")]
    else:
        lines += ["", "CLAIM:", wrap(item["claim"], "  ")]
    if item["evidence_quote"]:
        lines += ["", "QUOTE THE MODEL GAVE:", wrap(item["evidence_quote"], "  ")]
    lines += ["", f"SOURCE EXCERPT ({item['thread_title'][:60]}):", wrap(item["excerpt"][:excerpt_chars], "  "), f"  {item['source_url']}"]
    return "\n".join(lines)


def run_triage(cfg: Config, conn: sqlite3.Connection, topics: TopicIndex, *, kinds: set[str] | None = None, page: str | None = None,
               limit: int | None = None, input_fn: Callable[[str], str] = input, out: Out = print) -> Counter:
    items = triage_queue(cfg, conn, topics, kinds=kinds, page=page)
    if limit:
        items = items[:limit]
    out(summarize_queue(items))
    counts: Counter = Counter()
    done: list[tuple[dict[str, Any], str]] = []
    i = 0
    while True:
        if i >= len(items):
            if not done:
                break
            try:   # the last answer is not final until you say so
                raw = input_fn("\nend of the queue. [u]ndo your last answer, or anything else to finish\n> ").strip()
            except EOFError:
                break
            if raw.lower() == "u":
                last, verdict = done.pop()
                undo(conn, last)
                counts[verdict] -= 1
                i = items.index(last)
                continue
            break
        item = items[i]
        out(render(item, i + 1, len(items), int(cfg.review.excerpt_chars) * (2 if item["kind"] == "complete" else 1)))
        options = ("[a]ccept the correction  [r]eject it" if item["kind"] == "correction" else "[a]pprove  [r]eject") \
            + ("  [p]artial: steps right, list may be incomplete" if item["kind"] == "complete" else "") + "  [s]kip  [u]ndo  [q]uit"
        try:
            raw = input_fn(f"\n{options}\n> ").strip()
        except EOFError:
            break
        cmd, _, note = raw.partition(" ")
        cmd = cmd.lower()
        verdict = {"a": "approve", "r": "reject", "p": "needs_human" if item["kind"] == "complete" else ""}.get(cmd, "")
        if verdict:
            if not decide(conn, item, verdict, note.strip()):
                out("Claim or evidence changed. Reopen triage to review the current version.")
                counts["skipped"] += 1
                i += 1
                continue
            done.append((item, verdict))
            counts[verdict] += 1
            i += 1
        elif cmd == "s":
            counts["skipped"] += 1
            i += 1
        elif cmd == "u":
            if not done:
                out("nothing to undo")
                continue
            last, verdict = done.pop()
            undo(conn, last)
            counts[verdict] -= 1
            i = items.index(last)
        elif cmd == "q":
            break
        else:
            out("answer a, r, " + ("p, " if item["kind"] == "complete" else "") + "s, u or q")
    left = len(items) - i
    out(f"\nstopped: {counts['approve']} approved, {counts['reject']} rejected, {counts['needs_human']} marked partial, "
        f"{counts['skipped']} skipped, {left} not reached.\nNow run `xw export && xw qa` to publish what you confirmed.")
    return counts

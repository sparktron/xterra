"""Bind an approval to one assertion in one revision of its source."""
from hashlib import sha256
import json

from .schemas import Fact


def identities(raw, source, stored=False, *, claims=None):
    """Sign the exact claim wording, applicability and source snapshot."""
    from .verify import claims_for_fact, shown_claims
    fact = raw if isinstance(raw, Fact) else Fact.model_validate_json(raw)
    context = [fact.posts, fact.extraction_version, fact.topic, fact.category, fact.years,
               fact.engines, fact.trims, fact.drivetrain, fact.conditions]
    if fact.year_ranges:
        context.append(fact.year_ranges)
    evidence = sha256(source.encode()).hexdigest()
    if claims is None:
        claims = claims_for_fact(fact) if stored else shown_claims(fact, source)
    return {key: _signature([key, claim, context, evidence]) for key, claim in claims}


def _signature(value):
    return sha256(json.dumps(value).encode()).hexdigest()


def decision_claims(fact, thread_id, source, revision, table):
    """Return the exact reviewed text and its context signature, independent of fact ID."""
    from .corrections import apply, shown_claims
    corrected, _ = apply(fact, thread_id, source, table) if table else (fact, {})
    claims = shown_claims(corrected, source)
    hashes = identities(fact, source, claims=claims)
    return {key: (claim, _signature(["decision-v1", thread_id, revision, hashes[key]])) for key, claim in claims}


def _verdict_hashes(fact, thread_id, source, revision, table, by, decisions):
    from .corrections import apply, local_claims, shown_claims
    if by == "human" and decisions:
        return {key: sig for key, (_, sig) in decision_claims(fact, thread_id, source, revision, table).items()}
    if not table or by == "human":
        return identities(fact, source)
    corrected, _ = apply(fact, thread_id, source, table)
    claims = local_claims(fact, corrected, source) if by == "local" else shown_claims(corrected, source)
    return identities(fact, source, claims=claims)


def bind(conn, fid, by, keys):
    from .corrections import load_accepted
    row = conn.execute("SELECT f.fact_json,c.text,f.thread_id,c.revision_id FROM facts f "
                       "JOIN chunks c ON c.id=f.chunk_id WHERE f.id=?", (fid,)).fetchone()
    if row:
        raw, source, thread_id, revision = row
        fact, table = Fact.model_validate_json(raw), load_accepted(conn)
        hashes = _verdict_hashes(fact, thread_id, source, revision, table, by, True)
        conn.executemany("INSERT OR REPLACE INTO verdict_identity VALUES(?,?,?,?)",
                         [(fid, key, by, hashes[key]) for key in keys if key in hashes])


def adopt(conn):
    from .corrections import action_dependent
    # Historical rows predate source hashes. Anchor to the migration snapshot,
    # never infer a pass count or create a verdict. They judged the claims as extracted, so one whose applicability
    # is now sorted into a different claim expires instead of vouching for text nobody judged.
    for fid, raw, source in conn.execute("SELECT f.id,f.fact_json,c.text FROM facts f JOIN chunks c ON c.id=f.chunk_id"):
        hashes = identities(raw, source, stored=True)
        conn.executemany("INSERT OR IGNORE INTO verdict_identity VALUES(?,?,?,?)", [
            (fid, key, by, hashes[key]) for key, by in conn.execute(
                "SELECT claim_key,by FROM verdicts WHERE fact_id=?", (fid,))
            if key in hashes and by != "human" and not action_dependent(key)])


def invalid(conn, runs):
    """Also usable by the read-only census before a legacy database is opened for migration."""
    from .corrections import action_dependent, load_accepted
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    bound = "verdict_identity" in tables
    decisions = "human_decision_events" in tables
    table = load_accepted(conn) if "corrections" in tables else {}
    stale = set()
    last = None
    sql = ("SELECT v.fact_id,v.claim_key,v.by,coalesce(r.runs,1),"
           + ("i.signature" if bound else "NULL")
           + " FROM verdicts v LEFT JOIN verdict_runs r USING(fact_id,claim_key) "
           + ("LEFT JOIN verdict_identity i USING(fact_id,claim_key,by) " if bound else "")
           + "ORDER BY v.fact_id")
    for fid, key, by, count, signature in conn.execute(sql):
        needs_signature = by == "local" or (by == "human" and decisions) or action_dependent(key)
        if (by == "local" and count < runs) or (bound and key != "_none" and needs_signature and not signature):
            stale.add((fid, key, by))
            continue
        if not signature:
            continue
        if fid != last:
            row = conn.execute("SELECT f.fact_json,c.text,f.thread_id,"
                               + ("c.revision_id" if decisions else "NULL")
                               + " FROM facts f JOIN chunks c ON c.id=f.chunk_id WHERE f.id=?", (fid,)).fetchone()
            hashes = {}
            if row:
                raw, source, thread_id, revision = row
                fact = Fact.model_validate_json(raw)
            last = fid
        if by not in hashes:
            hashes[by] = _verdict_hashes(fact, thread_id, source, revision, table, by, decisions) if row else {}
        if key != "_none" and signature != hashes[by].get(key):
            stale.add((fid, key, by))
    return stale

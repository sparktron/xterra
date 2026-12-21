"""Bind an approval to one assertion in one revision of its source."""
from hashlib import sha256
import json

from .schemas import Fact


def identities(raw, source, stored=False):
    """{claim_key: signature} of the claims as they are judged and published (`verify.shown_claims`), or with `stored`
    of the claims as extracted. Only a claim whose text sorting changes has two different signatures."""
    from .verify import claims_for_fact, shown_claims
    fact = Fact.model_validate_json(raw)
    context = [fact.posts, fact.extraction_version, fact.topic, fact.category, fact.years,
               fact.engines, fact.trims, fact.drivetrain, fact.conditions]
    evidence = sha256(source.encode()).hexdigest()
    return {key: sha256(json.dumps([key, claim, context, evidence]).encode()).hexdigest()
            for key, claim in (claims_for_fact(fact) if stored else shown_claims(fact, source))}


def bind(conn, fid, by, keys):
    row = conn.execute("SELECT f.fact_json,c.text FROM facts f JOIN chunks c ON c.id=f.chunk_id WHERE f.id=?",
                       (fid,)).fetchone()
    if row:
        hashes = identities(*row)
        conn.executemany("INSERT OR REPLACE INTO verdict_identity VALUES(?,?,?,?)",
                         [(fid, key, by, hashes[key]) for key in keys if key in hashes])


def adopt(conn):
    # Historical rows predate source hashes. Anchor to the migration snapshot,
    # never infer a pass count or create a verdict. They judged the claims as extracted, so one whose applicability
    # is now sorted into a different claim expires instead of vouching for text nobody judged.
    for fid, raw, source in conn.execute("SELECT f.id,f.fact_json,c.text FROM facts f JOIN chunks c ON c.id=f.chunk_id"):
        hashes = identities(raw, source, stored=True)
        conn.executemany("INSERT OR IGNORE INTO verdict_identity VALUES(?,?,?,?)", [
            (fid, key, by, hashes[key]) for key, by in conn.execute(
                "SELECT claim_key,by FROM verdicts WHERE fact_id=?", (fid,)) if key in hashes])


def invalid(conn, runs):
    """Also usable by the read-only census before a legacy database is opened for migration."""
    bound = conn.execute("SELECT 1 FROM sqlite_master WHERE name='verdict_identity'").fetchone()
    stale = set()
    last = None
    sql = ("SELECT v.fact_id,v.claim_key,v.by,coalesce(r.runs,1),"
           + ("i.signature" if bound else "NULL")
           + " FROM verdicts v LEFT JOIN verdict_runs r USING(fact_id,claim_key) "
           + ("LEFT JOIN verdict_identity i USING(fact_id,claim_key,by) " if bound else "")
           + "ORDER BY v.fact_id")
    for fid, key, by, count, signature in conn.execute(sql):
        if fid != last:
            row = conn.execute("SELECT f.fact_json,c.text FROM facts f JOIN chunks c ON c.id=f.chunk_id WHERE f.id=?",
                               (fid,)).fetchone()
            hashes = identities(*row) if row else {}
            last = fid
        if (by == "local" and count < runs) or (bound and key != "_none" and
                ((by == "local" and not signature) or (signature and signature != hashes.get(key)))):
            stale.add((fid, key, by))
    return stale

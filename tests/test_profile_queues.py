"""Task 15: faster topic resolution with identical results, SQL-limited work queues, deferral of facts that have no
job before they cost verifier calls, a single writer per database, and stage profiling."""
from __future__ import annotations

import random
from difflib import SequenceMatcher

import yaml

from xw import topics as topics_mod
from xw.topics import Topic, TopicIndex, _tokens


def _reference_score(a: str, b: str) -> float:
    ta, tb = _tokens(a), _tokens(b)
    ratio = SequenceMatcher(None, " ".join(sorted(ta)), " ".join(sorted(tb))).ratio() if ta and tb else 0.0
    jac = len(ta & tb) / len(ta | tb) if ta and tb else 0.0
    return max(ratio, jac)


class _ReferenceIndex(TopicIndex):
    """The resolver as it was before Task 15: every pair scored with SequenceMatcher."""

    def resolve(self, suggested, category, generation=topics_mod.DEFAULT_GENERATION):
        best = (0.0, None)
        for t in self.topics:
            if t.category != category or t.generation != generation:
                continue
            names = [t.title, t.slug.replace("-", " "), *t.aliases]
            exact = any(suggested.strip().lower() == n.lower() for n in names)
            score = 1.0 if exact else max(_reference_score(suggested, n) for n in names)
            if score > best[0]:
                best = (score, t)
        if best[1] is not None and best[0] >= self.THRESHOLD:
            return best[1]
        slug = topics_mod.slugify(suggested)
        for t in self.topics:
            if t.category == category and t.slug == slug and t.generation == generation:
                return t
        new = Topic(category, slug, suggested.strip() or slug, seeded=False, generation=generation)
        self.topics.append(new)
        return new


def _suggestions(spec, n=1500, seed=7):
    rng = random.Random(seed)
    words = sorted({w for g in spec.values() for c in g["categories"].values() for t in c["topics"]
                    for w in t["title"].replace(",", "").split()})
    words += ["noise", "clunk", "rear", "front", "2nd", "gen", "leak", "bolt", "torque", "upgrade", "LED", "lift"]
    titles = [t["title"] for g in spec.values() for c in g["categories"].values() for t in c["topics"]]
    out = []
    for _ in range(n):
        r = rng.random()
        if r < 0.3:
            base = rng.choice(titles).split()
            rng.shuffle(base)
            out.append(" ".join(base[: rng.randint(1, len(base))]))
        elif r < 0.5:
            out.append(rng.choice(titles) + " " + rng.choice(words))
        else:
            out.append(" ".join(rng.choice(words) for _ in range(rng.randint(1, 6))))
    return out


def test_fast_score_bound_never_hides_a_score_at_or_above_the_threshold():
    spec = yaml.safe_load(open("config/topics.yaml"))["generations"]
    names = [t["title"] for g in spec.values() for c in g["categories"].values() for t in c["topics"]]
    for s in _suggestions(spec, 400):
        for n in names:
            assert topics_mod._reaches(s, n, 0.8) == (_reference_score(s, n) >= 0.8), (s, n)


def test_fast_resolver_matches_the_reference_resolver_in_order_including_new_topics():
    spec = yaml.safe_load(open("config/topics.yaml"))["generations"]
    fast, ref = TopicIndex({g: dict(b) for g, b in spec.items()}), _ReferenceIndex({g: dict(b) for g, b in spec.items()})
    rng = random.Random(3)
    cats = sorted({c for g in spec.values() for c in g["categories"]})
    for s in _suggestions(spec):
        cat, gen = rng.choice(cats), rng.choice(sorted(spec))
        a, b = fast.resolve(s, cat, gen), ref.resolve(s, cat, gen)
        assert (a.category, a.slug, a.title, a.seeded, a.generation) == (b.category, b.slug, b.title, b.seeded, b.generation)
    assert len(fast.topics) == len(ref.topics)


# --- deferral of facts with no job, before they cost verifier calls -------------------------------------------------

import os
import socket

import pytest

from test_jobs import _fact, _first_gen
from test_pipeline import FakeVerifier


def test_verify_defers_v2_facts_with_no_job_and_requeues_them_when_the_job_appears(cfg, conn):
    from xw.census import verification
    from xw.export import load_rows, route_rows
    from xw.jobs import deferred
    from xw.verify import verify_pending
    src = _first_gen(cfg)
    conn.execute("DELETE FROM verdicts")
    routed = _fact(conn, src, "Tires, wheels and fitment", "mods")
    lost = _fact(conn, src, "Snorkel plumbing for deep water", "mods")
    conn.execute("DELETE FROM verdicts")
    conn.commit()
    got = deferred(cfg, conn)
    assert set(got) == {lost} and got[lost].startswith("unknown")
    # the same decision as export routing makes
    _, unrouted = route_rows(cfg, load_rows(conn))
    assert {r.id for r, _ in unrouted} == {lost}
    llm = FakeVerifier(cfg)
    assert verify_pending(cfg, conn, llm, log=lambda m: None) == 1
    assert {r[0] for r in conn.execute("SELECT DISTINCT fact_id FROM verdicts")} == {routed}
    work = verification(conn, cfg.verify.consensus_runs, cfg=cfg)
    assert work["complete"] and work["deferred"] == 1
    # without cfg the old accounting is kept: the deferred fact still counts as missing work
    assert not verification(conn, cfg.verify.consensus_runs)["complete"]
    # a registry change requeues it
    cfg.topics["first-gen"]["categories"]["mods"]["topics"].append({"slug": "snorkel", "title": "Snorkel plumbing for deep water"})
    assert deferred(cfg, conn) == {}
    assert not verification(conn, cfg.verify.consensus_runs, cfg=cfg)["complete"]
    assert verify_pending(cfg, conn, llm, log=lambda m: None) == 1
    assert verification(conn, cfg.verify.consensus_runs, cfg=cfg)["complete"]


def test_deferral_can_be_switched_off_and_never_touches_legacy_facts(cfg, conn):
    from xw.jobs import deferred
    src = _first_gen(cfg)
    lost = _fact(conn, src, "Snorkel plumbing for deep water", "mods")
    v1 = _fact(conn, src, "Snorkel plumbing for deep water", "mods", {"extraction_version": 1})
    assert set(deferred(cfg, conn)) == {lost}
    cfg.verify._d["defer_unmatched"] = False
    assert deferred(cfg, conn) == {}
    assert v1


# --- SQL-limited queues ----------------------------------------------------------------------------------------------

def test_extract_and_verify_read_only_the_work_a_limit_allows(cfg, conn, tmp_path):
    from xw.extract import extract_pending
    from xw.topics import TopicIndex
    from xw.verify import verify_pending
    from test_pipeline import FakeLLM, add_notes
    add_notes(cfg, conn, tmp_path, [(f"n{i}", f"Note {i}: enough text about the xterra to become a chunk. " * 12, "")
                                    for i in range(6)])
    texts = []
    conn.set_trace_callback(texts.append)
    assert extract_pending(cfg, conn, FakeLLM(cfg, []), TopicIndex(cfg.topics), limit=2, log=lambda m: None) == 2
    conn.set_trace_callback(None)
    select = next(t for t in texts if "c.status='pending'" in t and "SELECT" in t)
    assert "LIMIT" in select and "c.text" not in select.split("FROM")[0]
    src = _first_gen(cfg)
    for _ in range(4):
        _fact(conn, src, "Tires, wheels and fitment", "mods")
    conn.execute("DELETE FROM verdicts")
    conn.commit()
    texts.clear()
    conn.set_trace_callback(texts.append)
    assert verify_pending(cfg, conn, FakeVerifier(cfg), limit=1, log=lambda m: None) == 1
    conn.set_trace_callback(None)
    # the job-deferral scan reads v2 chunk text to ground years (routing needs it); the queue itself does not
    reads = [t for t in texts if t.lstrip().upper().startswith("SELECT") and "c.text" in t and "json_extract" not in t]
    assert len(reads) == 1 and "f.id=" in reads[0].replace(" ", "")   # chunk text only for the fact being verified


# --- one writer per stage ----------------------------------------------------------------------------------------------

def test_a_second_writer_is_refused_while_the_first_holds_the_stage(cfg, conn):
    from xw import db
    from xw.lease import LeaseHeld, hold
    other = db.connect(cfg.db_path)
    with hold(conn, "verify"):
        with pytest.raises(LeaseHeld, match="verify"):
            with hold(other, "verify"):
                pass
        with hold(other, "extract"):      # a different stage is not blocked
            pass
    with hold(other, "verify"):           # released on exit
        pass


def test_a_lease_left_by_a_dead_process_is_taken_over(cfg, conn):
    from xw.lease import hold
    conn.execute("INSERT INTO leases(name, owner, pid, host, acquired_at, heartbeat) VALUES('verify', 'gone', ?, ?, '', 0)",
                 (2 ** 22 + 12345, socket.gethostname()))
    conn.commit()
    with hold(conn, "verify") as lease:
        assert lease.pid == os.getpid()
    assert conn.execute("SELECT count(*) FROM leases").fetchone()[0] == 0


def test_the_cli_refuses_a_concurrent_verify(cfg, conn, capsys):
    from xw.cli import main
    from xw.lease import hold
    with hold(conn, "verify"):
        assert main(["--root", str(cfg.root), "verify"]) == 75
    assert "already running" in capsys.readouterr().out


# --- profiling ---------------------------------------------------------------------------------------------------------

def test_profile_reports_time_memory_sql_and_model_calls(cfg, conn):
    from xw.profile import Profile
    with Profile(conn) as p:
        conn.execute("SELECT 1").fetchall()
        p.count("llm_calls")
    r = p.report()
    assert r["sql_statements"] >= 1 and r["llm_calls"] == 1 and r["wall_s"] >= 0 and r["peak_rss_mb"] > 0


# --- grounding speed-ups keep the exact answers -----------------------------------------------------------------------

def _reference_signed(flat, match):
    import re
    before = flat[:match.start()]
    sign = re.search(r"([+−-])\s*$", before)
    if sign and not re.search(r"(?:\d\s*|[a-z])$", before[:sign.start()]):
        return sign[1].replace("−", "-") + match.group()
    return match.group()


def test_windowed_sign_detection_matches_the_full_prefix_search():
    from xw.grounding import _NUM, _flat, _signed
    rng = random.Random(15)
    alphabet = list("0123456789-+−az.x \n\t,%") + ["  ", " - ", "ft-lb ", " ", "to "]
    texts = ["torque -5 to +10 ft-lb, 3-4 qt; −40 f; m12x1.25 - 80 nm; a -3 b  - 7", "-1", " -2", "x-3", "5 -6"]
    texts += ["".join(rng.choice(alphabet) for _ in range(rng.randint(1, 60))) for _ in range(20000)]
    for raw in texts:
        for flat in (raw, _flat(raw)):
            for m in _NUM.finditer(flat):
                assert _signed(flat, m) == _reference_signed(flat, m), (flat, m.group())

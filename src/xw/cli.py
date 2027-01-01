"""`xw` command line interface."""
from __future__ import annotations

import argparse
import shutil
import sqlite3
import sys
import time
from pathlib import Path

from . import db, doctor as doctor_mod, manual
from .config import Config
from .crawl import SourceInvalid, discover, harvest, requeue_failed
from .export import export_all
from .publish import PublishError
from .extract import extract_pending, resummarize
from .fetch import Blocked, Fetcher, FetchError, BudgetExceeded, PolicyError
from .stages import StageResult, State, inspect_source
from .census import verification
from .ingest import MANUAL_SOURCE, ingest_file
from .lease import LeaseHeld, hold
from .llm import LLM
from .profile import Profile
from .qa import check_wiki
from .review import apply_reviews, export_review
from .topics import TopicIndex
from .triage import run_triage, summarize_queue, triage_queue
from .verify import decoy_stats, verify_pending


def _open(args: argparse.Namespace) -> tuple[Config, sqlite3.Connection]:
    cfg = Config.load(args.root)
    cfg.ensure_dirs()
    conn = db.connect(cfg.db_path)
    db.seed_sources(conn, cfg.sources)
    return cfg, conn


def _sources(conn: sqlite3.Connection, only: str | None, include_blocked: bool = False) -> list[sqlite3.Row]:
    rows = conn.execute("SELECT * FROM sources WHERE enabled=1 ORDER BY rank").fetchall()
    if only:
        rows = [r for r in rows if r["id"] == only]
    if not include_blocked:
        rows = [r for r in rows if r["status"] != "blocked"]
    return rows


def cmd_init(args: argparse.Namespace) -> int:
    cfg, conn = _open(args)
    print(f"initialised {cfg.db_path} with {conn.execute('SELECT COUNT(*) FROM sources').fetchone()[0]} sources")
    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    return doctor_mod.run(Config.load(args.root), smoke=args.smoke, net=args.net)


def cmd_status(args: argparse.Namespace) -> int:
    cfg, conn = _open(args)
    queries = {
        "threads": "SELECT COUNT(*) FROM threads WHERE source_id=?",
        "queued": "SELECT COUNT(*) FROM threads WHERE source_id=? AND status='queued'",
        "todo": "SELECT COUNT(*) FROM chunks c JOIN threads t ON t.id=c.thread_id WHERE t.source_id=? AND c.status='pending'",
        "facts": "SELECT COUNT(*) FROM facts f JOIN threads t ON t.id=f.thread_id WHERE t.source_id=?",
    }
    print(f"{'source':<22}{'status':<13}{'fetched':>8}{'threads':>9}{'queued':>8}{'chunks todo':>13}{'facts':>7}  note")
    for s in conn.execute("SELECT * FROM sources ORDER BY rank").fetchall():
        n = {k: conn.execute(sql, (s["id"],)).fetchone()[0] for k, sql in queries.items()}
        status = s["status"] if s["enabled"] else "(disabled)"
        print(f"{s['id']:<22}{status:<13}{s['fetch_count']:>8}{n['threads']:>9}{n['queued']:>8}{n['todo']:>13}{n['facts']:>7}  {s['reason']}")
    _print_decoys(conn)
    return 0


def cmd_collect(args: argparse.Namespace) -> int:
    cfg, conn = _open(args)
    fetcher = Fetcher(cfg, conn)
    sources = _sources(conn, args.source, include_blocked=True)
    failed = not sources
    for source in sources:
        sid = source["id"]
        if source["status"] == "blocked":
            failed = True
            continue
        try:
            if args.cmd == "discover":
                timed_stage("discover", sid, discover, cfg, conn, fetcher, source)
            else:
                timed_stage("harvest", sid, harvest, cfg, conn, fetcher, source, limit=args.limit)
                result = inspect_source(cfg, conn, sid, crawl_only=True)
                if result.state != State.COMPLETE:
                    db.set_source_status(conn, sid, result.state.value, result.reason)
                    failed = True
        except (Blocked, FetchError, BudgetExceeded) as exc:
            state = State.BLOCKED if isinstance(exc, Blocked) else State.RETRY
            db.set_source_status(conn, sid, state.value, str(exc))
            print(sid, state.value, exc)
            failed = True
        except SourceInvalid as exc:
            db.set_source_status(conn, sid, State.FAILED.value, f"invalid source: {exc}")
            print(sid, "invalid source:", exc)
            failed = True
        except PolicyError as exc:
            print(f"not collecting: {exc}")
            return 2
    return int(failed)


def _extract(cfg: Config, conn: sqlite3.Connection, source: str | None, limit: int | None) -> int:
    topics = TopicIndex(cfg.topics)
    return extract_pending(cfg, conn, LLM(cfg), topics, source_id=source, limit=limit)


def _verify(cfg: Config, conn: sqlite3.Connection, limit: int | None = None, redo: bool = False, source=None) -> int:
    model = cfg.verify.get("verify_model") or None
    return verify_pending(cfg, conn, LLM(cfg, model=model), limit=limit, redo=redo, source=source)


def _print_decoys(conn: sqlite3.Connection) -> None:
    d = decoy_stats(conn)
    if d["decoy_accept_rate"] is None:
        print("verifier decoys: none run yet")
        return
    print(f"verifier decoys: accepted {d['accepted']}/{d['decoys']} ({d['decoy_accept_rate']:.0%}) over {d['calls']} call(s); "
          f"{d['discarded_calls']} call(s) discarded")


def cmd_summarize(args: argparse.Namespace) -> int:
    cfg, conn = _open(args)
    with hold(conn, "summarize"):
        n = resummarize(conn, LLM(cfg), redo=args.redo, cfg=cfg)
    print(f"summarized {n} fact(s); run `xw verify` to check the new summaries")
    return 0


def cmd_triage(args: argparse.Namespace) -> int:
    cfg, conn = _open(args)
    topics = TopicIndex(cfg.topics)
    kinds = {k.strip() for k in args.kind.split(",") if k.strip()} if args.kind else None
    if args.list:
        print(summarize_queue(triage_queue(cfg, conn, topics, kinds=kinds, page=args.page)))
        return 0
    if not sys.stdin.isatty():
        print("xw triage is interactive: run it in a terminal (or use --list for the queue).")
        return 1
    run_triage(cfg, conn, topics, kinds=kinds, page=args.page, limit=args.limit)
    return 0


def cmd_verify(args: argparse.Namespace) -> int:
    cfg, conn = _open(args)
    with hold(conn, "verify"):
        n = _verify(cfg, conn, args.limit, args.redo)
    print(f"verified {n} fact(s)")
    _print_decoys(conn)
    return int(not verification(conn, cfg.verify.consensus_runs, cfg=cfg)["complete"])


def cmd_review_export(args: argparse.Namespace) -> int:
    cfg, conn = _open(args)
    files = export_review(cfg, conn, TopicIndex(cfg.topics))
    if not files:
        print("nothing to review (run `xw verify` first, or everything is already reviewed)")
        return 0
    for f in files:
        print(f"wrote {f}")
    print("\nNext: in Claude Code, run /review-wiki (or ask the wiki-reviewer agent to review these batches), then `xw review-apply`.")
    return 0


def cmd_review_apply(args: argparse.Namespace) -> int:
    cfg, conn = _open(args)
    stats = apply_reviews(cfg, conn, [Path(p) for p in args.paths] or None, by=args.by)
    rate = stats["verifier_false_accept_rate"]
    print(f"applied {stats['applied']} verdict(s); {stats['invalid']} invalid entr{'y' if stats['invalid'] == 1 else 'ies'} ignored")
    if stats["stale"]:
        print(f"skipped {stats['stale']} verdict(s) whose claim text has changed since it was reviewed (they will be queued again)")
    if stats["corrected"] or stats["pending"] or stats["refused"]:
        print(f"corrections: {stats['corrected']} accepted, {stats['pending']} waiting for a person in `xw triage` (they change a "
              f"number), {stats['refused']} refused (a number not in the source, or copied text)")
    if rate is None:
        print("no audited claims yet, so the local verifier's reliability is not measured")
    else:
        print(f"local verifier false-accept rate: {rate:.0%} ({stats['audited_rejected']}/{stats['audited_supported']} reviewed 'supported' claims rejected)")
        if rate > 0.10:
            print("WARNING: above 10%. Keep verify.require_local_pass on, raise review.audit_rate, or try a second model in verify.verify_model.")
    return 0


def projection(cfg, directory, create=False):
    root = Path(directory).resolve()
    if create:
        root.mkdir(parents=True, exist_ok=False)
        for gen in cfg.generations:
            curated = cfg.wiki_dir / gen / "vehicle"
            if curated.is_dir():
                shutil.copytree(curated, root / "wiki" / gen / "vehicle")
    return Config(cfg.root, {**cfg.raw, "paths": {"wiki_dir": str(root/"wiki"), "data_dir": str(root/"data")}},
                  cfg.sources, cfg.topics)


def _report(profile: Profile | None, stage: str) -> None:
    if profile is not None:
        import json
        print(json.dumps({"stage": stage, **profile.report()}), file=sys.stderr)


def cmd_qa(args: argparse.Namespace) -> int:
    cfg, conn = _open(args)
    with Profile(conn) if getattr(args, "profile", False) else _nothing() as prof:
        bad = check_wiki(projection(cfg, args.preview) if args.preview else cfg, conn)
        _, manual_errors = manual.check_store(cfg.root, cfg.data_dir)
        bad.extend(manual_errors)
    _report(prof, "qa")
    for v in bad:
        print(f"VIOLATION: {v}")
    print(f"qa: {'FAILED, ' + str(len(bad)) + ' violation(s)' if bad else 'passed'}")
    return 1 if bad else 0


def cmd_extract(args: argparse.Namespace) -> int:
    cfg, conn = _open(args)
    def failed():
        # An explicit limit may leave untouched chunks. A failed attempt is different.
        return int(conn.execute(
            "SELECT 1 FROM chunks c JOIN threads t ON c.thread_id=t.id "
            "WHERE (? IS NULL OR t.source_id=?) AND (c.status='error' OR "
            "(c.status='pending' AND (c.attempts>0 OR ? IS NULL))) LIMIT 1",
            (args.source, args.source, args.limit)).fetchone() is not None)

    with hold(conn, "extract"):
        if not args.watch:
            timed_stage("extract", args.source or "all", _extract, cfg, conn, args.source, args.limit)
            return failed()
        idle = 0
        while idle < args.idle_polls:  # run alongside `xw run --crawl-only` to keep the GPU busy
            n = _extract(cfg, conn, args.source, args.limit)
            idle = idle + 1 if n == 0 else 0
            if n == 0:
                time.sleep(args.poll_s)
        return failed()


def cmd_ingest(args: argparse.Namespace) -> int:
    cfg, conn = _open(args)
    if args.url and len(args.paths) > 1:
        print(f"not ingested: --url names one thread, but {len(args.paths)} files were given; ingest them one at a time")
        return 2
    count = 0
    for p in args.paths:
        try:
            tid = ingest_file(cfg, conn, Path(p), url=args.url, title=args.title, author=args.author, posted=args.date,
                              source=args.source)
        except ValueError as exc:
            print(f"not ingested: {exc}")
            continue
        print(f"{'ingested' if tid else 'nothing usable in'} {p}" + (f" (thread t{tid})" if tid else ""))
        count += 1 if tid else 0
    return 0 if count else 1


def cmd_export(args: argparse.Namespace) -> int:
    cfg, conn = _open(args)
    if getattr(args, "preview", None):
        cfg = projection(cfg, args.preview, create=True)
    elif (not cfg.verify.require_local_pass or not verification(conn, cfg.verify.consensus_runs, cfg=cfg)["complete"]
          or conn.execute("SELECT 1 FROM threads WHERE status IN ('queued','error','skipped','revised')").fetchone()
          or conn.execute("SELECT 1 FROM threads t JOIN thread_revisions r ON t.revision_id=r.id "
                          "WHERE r.complete=0 LIMIT 1").fetchone()
          or conn.execute("SELECT 1 FROM thread_acquisitions WHERE state != 'complete' LIMIT 1").fetchone()
          or conn.execute("SELECT 1 FROM chunks WHERE status NOT IN ('done','irrelevant')").fetchone()
          or conn.execute("SELECT 1 FROM sources WHERE enabled AND status IN "
                          "('failed','blocked','zero-yield','incomplete','retryable','in-progress')").fetchone()):
        print("Incomplete work. Use export --preview NEW_DIRECTORY for an isolated inspection.")
        return 1

    def validate(staged, models):
        view = Config(cfg.root, {**cfg.raw, "paths": {"wiki_dir": str(staged), "data_dir": str(models.parent)}},
                      cfg.sources, cfg.topics)
        for gen in cfg.generations:
            curated = cfg.wiki_dir / gen / "vehicle"
            if curated.is_dir():
                shutil.copytree(curated, staged / gen / "vehicle")
        bad = check_wiki(view, conn) + manual.check_store(cfg.root, cfg.data_dir)[1]
        for gen in cfg.generations:
            curated = staged / gen / "vehicle"
            if curated.is_dir():
                shutil.rmtree(curated)
        for issue in bad:
            print(f"VIOLATION: {issue}")
        return not bad

    with (_nothing() if getattr(args, "preview", None) else hold(conn, "export")), \
            (Profile(conn) if getattr(args, "profile", False) else _nothing()) as prof:
        try:
            result = export_all(cfg, conn, TopicIndex(cfg.topics),
                                validate=None if getattr(args, "preview", None) else validate)
        except PublishError as refused:
            for problem in refused.problems:
                print(f"VIOLATION: {problem}")
            print("export refused: the staged pages failed validation; nothing was published", file=sys.stderr)
            result = None
    _report(prof, "export")
    if result is None:
        return 1
    print(f"exported {result['pages']} page(s) from {result['facts']} fact(s); {result['dtc_codes']} DTC row(s); "
          f"{result['dropped']} item(s) withheld; {result['partial']} item(s) published marked [Partial]; "
          f"{result['unconfirmed']} safety value(s) published unconfirmed (marked); {result['pending']} safety value(s) withheld; "
          f"{result['disputes']} dispute(s); {result['missing_topics']} topic(s) uncovered; "
          f"{result['unrouted']} fact(s) in no generation's section")
    for gid, r in result["generations"].items():
        print(f"  {gid}: {r['pages']} page(s) from {r['facts']} fact(s), {r['dropped']} withheld")
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    cfg, conn = _open(args)
    fetcher = Fetcher(cfg, conn)
    sources = _sources(conn, args.source, include_blocked=True)
    if not sources:
        print("No enabled source selected")
        return 1
    errors = {}
    try:
        for s in sources:
            sid = s["id"]
            if s["status"] == "blocked":
                errors[sid] = StageResult(sid, State.BLOCKED, s["reason"])
            else:
                db.set_source_status(conn, sid, "in-progress")
                try:
                    if s["type"] != "manual":
                        timed_stage("discover", sid, discover, cfg, conn, fetcher, s)
                        timed_stage("harvest", sid, harvest, cfg, conn, fetcher, s)
                except Blocked as exc:
                    errors[sid] = StageResult(sid, State.BLOCKED, exc.reason)
                    db.set_source_status(conn, sid, "blocked", exc.reason)
                except (FetchError, BudgetExceeded) as exc:
                    errors[sid] = StageResult(sid, State.RETRY, str(exc))
                except SourceInvalid as exc:
                    errors[sid] = StageResult(sid, State.FAILED, f"invalid source: {exc}")
                except PolicyError as exc:
                    db.set_source_status(conn, sid, "queued", str(exc))
                    print(f"not collecting: {exc}")
                    return 2
            if not args.crawl_only:
                with hold(conn, "extract"):
                    timed_stage("extract", sid, _extract, cfg, conn, sid, None)
        if not args.crawl_only:
            with hold(conn, "verify"):
                timed_stage("verify", args.source or "all", _verify, cfg, conn, source=args.source)
        results = []
        for s in sources:
            sid = s["id"]
            result = errors.get(sid) or inspect_source(cfg, conn, sid, args.crawl_only)
            db.set_source_status(conn, sid, result.state.value, result.reason)
            results.append(result)
            print(sid, result.state.value, result.reason)
        if any(r.state != State.COMPLETE for r in results):
            return 1
        if not args.crawl_only:
            # Export is global. A scoped run may finish local work while other
            # inputs would still replace the release with incomplete output.
            return cmd_export(args)
        return 0
    except KeyboardInterrupt:
        print("interrupted; state saved, nothing exported during processing")
        return 130


def _nothing():
    from contextlib import nullcontext
    return nullcontext()


def timed_stage(stage, sid, fn, *args, **kwargs):
    start = time.monotonic()
    n = fn(*args, **kwargs)
    elapsed = time.monotonic() - start
    print(f"{stage} {sid}: {n} in {elapsed:.3f}s ({n/max(elapsed,1e-9):.2f}/s)")


def cmd_reset_source(args: argparse.Namespace) -> int:
    _, conn = _open(args)
    db.set_source_status(conn, args.source, "queued")
    conn.execute("UPDATE sources SET fetch_count=0, listing_count=0 WHERE id=?", (args.source,))
    conn.commit()
    print(f"{args.source} reset to queued (status and request counters cleared; budgets are per run)")
    return 0


def cmd_retry_errors(args: argparse.Namespace) -> int:
    _, conn = _open(args)
    if args.source and not conn.execute("SELECT 1 FROM sources WHERE id=?", (args.source,)).fetchone():
        print(f"no such source: {args.source}")
        return 1
    rows = requeue_failed(conn, args.source, args.limit, dry_run=args.dry_run)
    for r in rows:
        print(f"  t{r['id']} {r['source_id']}: {r['title'][:70]} ({r['error'][:80]})")
    print(f"{'would requeue' if args.dry_run else 'requeued'} {len(rows)} thread(s)"
          + ("" if args.dry_run or not rows else "; `xw harvest` downloads them"))
    return 0


def _at_least_one(text: str) -> int:
    n = int(text)
    if n < 1:
        raise argparse.ArgumentTypeError("must be 1 or more")
    return n


def cmd_jobs(args: argparse.Namespace) -> int:
    import json as _json
    from .jobs import record_assignments, routing_report
    cfg, conn = _open(args)
    report = routing_report(cfg, conn)
    if args.record:
        report["recorded"] = record_assignments(cfg, conn)
    if not args.detail:
        report.pop("detail")
    print(_json.dumps(report, indent=2, ensure_ascii=False))
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="xw", description="Xterra wiki research pipeline (local LLM)")
    p.add_argument("--root", help="repo root (default: current directory, or $XW_ROOT)")
    sub = p.add_subparsers(dest="cmd", required=True)
    from .coverage import add_coverage_parser
    from .search import add_search_parser
    add_coverage_parser(sub)
    add_search_parser(sub)
    from . import reconcile
    audit = sub.add_parser("reconcile", help="compare legacy thread evidence with cached pages offline")
    audit.add_argument("--source", help="restrict the audit to one source ID")
    audit.add_argument("--detail", action="store_true", help="emit thread IDs, page hashes and results as JSON lines")
    audit.set_defaults(fn=reconcile.command)
    from .census import command
    census = sub.add_parser("census", help="read-only JSON manifest of database and saved artifacts")
    census.add_argument("--calls", help="optional matching pilot call log")
    census.set_defaults(fn=command)
    jb = sub.add_parser("jobs", help="job routing report: each fact's closed-list assignment (Task 08)")
    jb.add_argument("--record", action="store_true", help="store current assignments in job_assignments (history kept)")
    jb.add_argument("--detail", action="store_true", help="list every non-exact assignment")
    jb.set_defaults(fn=cmd_jobs)

    sub.add_parser("init", help="create data dir + database and load sources").set_defaults(fn=cmd_init)
    d = sub.add_parser("doctor", help="check Python, config, GPU and the LLM server")
    d.add_argument("--smoke", action="store_true", help="also run a structured-output test against the model")
    d.add_argument("--net", action="store_true", help="also probe each enabled source's home page")
    d.set_defaults(fn=cmd_doctor)
    sub.add_parser("status", help="per-source progress").set_defaults(fn=cmd_status)
    manual.add_parser(sub)

    for name, fn, helptext in (("discover", cmd_collect, "queue threads from forum listings"),
                               ("harvest", cmd_collect, "fetch queued threads and build text chunks")):
        sp = sub.add_parser(name, help=helptext)
        sp.add_argument("--source")
        if name == "harvest":
            sp.add_argument("--limit", type=int)
        sp.set_defaults(fn=fn)

    e = sub.add_parser("extract", help="run the local LLM over pending chunks")
    e.add_argument("--source")
    e.add_argument("--limit", type=int)
    e.add_argument("--watch", action="store_true", help="keep polling for new chunks (pair with `run --crawl-only`)")
    e.add_argument("--poll-s", type=int, default=30)
    e.add_argument("--idle-polls", type=int, default=10)
    e.set_defaults(fn=cmd_extract)

    i = sub.add_parser("ingest", help="add pages/notes you saved yourself (html, txt, md)")
    i.add_argument("paths", nargs="+")
    i.add_argument("--url", default="", help="original URL, used for attribution (single file)")
    i.add_argument("--title", default="")
    i.add_argument("--source", default=MANUAL_SOURCE, help="manual source to file it under: `manual` (second-gen) or `manual-gen1`")
    i.add_argument("--author", default="", help="public handle of the original poster")
    i.add_argument("--date", default="")
    i.set_defaults(fn=cmd_ingest)

    v = sub.add_parser("verify", help="local-model fact-check of every extracted claim against its source text")
    v.add_argument("--limit", type=int)
    v.add_argument("--redo", action="store_true", help="re-verify every claim, not only claims without a local verdict")
    v.set_defaults(fn=cmd_verify)

    sm = sub.add_parser("summarize", help="write the summary of facts that lack one (from their steps), without re-extracting")
    sm.add_argument("--redo", action="store_true", help="rewrite every summary; changed ones lose their verdicts")
    sm.set_defaults(fn=cmd_summarize)

    tr = sub.add_parser("triage", help="confirm or reject the claims the pipeline is not sure about (interactive; decisions persist)")
    tr.add_argument("--list", action="store_true", help="only show what is waiting, do not prompt")
    tr.add_argument("--limit", type=int, help="stop after this many claims")
    tr.add_argument("--kind", help="comma-separated claim kinds, e.g. step,spec,complete,summary")
    tr.add_argument("--page", help="only pages whose title contains this text")
    tr.set_defaults(fn=cmd_triage)

    export = sub.add_parser("export", help="build wiki/ from verified facts")
    export.add_argument("--preview", help="write a partial preview into a new directory")
    export.add_argument("--profile", action="store_true", help="print wall/CPU time, peak memory and SQL statements as JSON on stderr")
    export.set_defaults(fn=cmd_export)

    sub.add_parser("review-export", help="write claim+excerpt batches for Claude review (data/review/)").set_defaults(fn=cmd_review_export)
    ra = sub.add_parser("review-apply", help="load reviewer verdict files (*.verdicts.json)")
    ra.add_argument("paths", nargs="*")
    ra.add_argument("--by", choices=["claude", "human"], default="claude")
    ra.set_defaults(fn=cmd_review_apply)
    qa = sub.add_parser("qa", help="check the published wiki against raw source text")
    qa.add_argument("--preview", help="inspect an isolated preview")
    qa.add_argument("--profile", action="store_true", help="print wall/CPU time, peak memory and SQL statements as JSON on stderr")
    qa.set_defaults(fn=cmd_qa)

    r = sub.add_parser("run", help="discover -> harvest -> extract per source in rank order, then export (resumable)")
    r.add_argument("--source")
    r.add_argument("--crawl-only", action="store_true", help="skip LLM extraction and export")
    r.set_defaults(fn=cmd_run)

    rs = sub.add_parser("reset-source", help="clear blocked status and fetch budget for a source")
    rs.add_argument("source")
    rs.set_defaults(fn=cmd_reset_source)
    re_ = sub.add_parser("retry-errors", help="requeue threads whose download failed, for the next harvest (no requests)")
    re_.add_argument("--source")
    re_.add_argument("--limit", type=_at_least_one, help="requeue at most this many")
    re_.add_argument("--dry-run", action="store_true", help="only list the threads")
    re_.set_defaults(fn=cmd_retry_errors)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return int(args.fn(args) or 0)
    except LeaseHeld as exc:
        print(f"{exc}; not started (exit 75). Wait for it, or if that process is gone the next start takes over.")
        return 75
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())

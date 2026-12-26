#!/usr/bin/env python3
"""Inventory and preserve image originals referenced by the Xterra parts reports."""
import argparse
import fcntl
import hashlib
import io
import ipaddress
import json
import os
import re
import socket
import sqlite3
import sys
import tempfile
import time
from collections import Counter, defaultdict
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextlib import closing
from datetime import datetime, timezone
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote, urljoin, urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

ROOT = Path(__file__).resolve().parents[1]
GENERATIONS = ("first-gen", "second-gen")
ENTRY = re.compile(r"- (.+?) ((?:\[t\d+\]\s*)+)")
MAX_BYTES = 32 * 1024 * 1024
BLOCKS = {401, 402, 403, 429, 503}
RIGHTS_BASES = {"owned", "permission", "license", "public-domain", "other-permitted-use"}


def timestamp():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def read_json(path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def write_atomic(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as file:
        temp = Path(file.name)
        try:
            file.write(data)
            file.flush()
            os.fsync(file.fileno())
            file.close()
            temp.replace(path)
        finally:
            temp.unlink(missing_ok=True)


def save_manifest(path, manifest):
    write_atomic(path, (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode())


def canonical_url(raw):
    if raw.startswith("www."):
        raw = "https://" + raw
    try:
        link = urlsplit(raw)
        if (link.scheme not in {"http", "https"} or not link.hostname
                or link.username is not None or link.port not in {None, 80, 443}
                or any(c.isspace() for c in link.netloc)
                or "\\" in raw or any(ord(c) < 32 for c in raw)):
            return None
    except ValueError:
        return None
    return urlunsplit((
        link.scheme, link.netloc.lower(),
        quote(link.path, safe="/:@!$&'()*+,;=-._~%[]"),
        quote(link.query, safe=":/?@!$&'()*+,;=-._~%[]"),
        "",
    ))


def inventory(root):
    db = (root / "data/xw.sqlite").resolve()
    threads = {}
    if db.exists():
        with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as conn:
            threads = dict(conn.execute("SELECT id, url FROM threads"))
    entries, unresolved = {}, []
    for generation in GENERATIONS:
        report = Path("wiki") / generation / "parts_diagrams.md"
        topic = None
        for line_number, line in enumerate((root / report).read_text(encoding="utf-8").splitlines(), 1):
            if line.startswith("## "):
                topic = line[3:]
            if not line.startswith("- "):
                continue
            match = ENTRY.fullmatch(line)
            label, citations = match.groups() if match else (line[2:], "")
            raw = label.removeprefix("[Partial] ")
            if raw.startswith("[image: ") and raw.endswith("]"):
                raw = raw[len("[image: "):-1]
            elif raw.startswith("<") and raw.endswith(">"):
                raw = raw[1:-1]
            url = canonical_url(raw)
            ids = [int(thread_id) for thread_id in re.findall(r"\[t(\d+)\]", citations)]
            reference = {
                "generation": generation, "topic": topic, "report": str(report), "line": line_number,
                "listed_as": label, "threads": [{"id": num, "url": threads.get(num)} for num in ids],
            }
            if url is None:
                unresolved.append(reference)
            else:
                entries.setdefault(url, []).append(reference)
    return entries, unresolved


def update_manifest(manifest, entries, unresolved, rights):
    manifest["unresolved_entries"] = unresolved
    for url, record in manifest["images"].items():
        record["listed"] = url in entries
    for url, references in entries.items():
        record = manifest["images"].setdefault(url, {"result": {"status": "pending"}})
        record["listed"] = True
        # Keep source references for captures even after a later export drops them.
        for reference in record.get("references", []):
            if reference not in references:
                references.append(reference)
        record["references"] = references
        record["rights"] = rights.get(url, {"basis": "unknown"})


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class Capture:
    def __init__(self, contact):
        self.user_agent = f"XterraWiki-ImageArchive/1.0 (+{contact})"
        self.opener = build_opener(ProxyHandler({}), NoRedirect())
        self.last = {}
        self.blocked = {}
        self.network_failures = Counter()

    def fetch(self, url):
        from PIL import Image

        original = urlsplit(url)
        host = original.hostname
        if host in self.blocked:
            return dict(self.blocked[host])
        for _ in range(5):
            try:
                addresses = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
                if not all(ipaddress.ip_address(record[4][0]).is_global for record in addresses):
                    return {"status": "blocked", "detail": "non-public host"}
                now = time.monotonic()
                time.sleep(max(0, self.last.get(host, now - 2) + 2 - now))
                self.last[host] = time.monotonic()
                request = Request(url, headers={"User-Agent": self.user_agent, "Accept": "image/*"})
                with self.opener.open(request, timeout=20) as response:
                    if response.status != 200:
                        return {"status": "http-error", "http_status": response.status}
                    data = response.read(MAX_BYTES + 1)
            except HTTPError as error:
                self.network_failures[host] = 0
                code = error.code
                location = error.headers.get("Location")
                error.close()
                if code in BLOCKS:
                    result = {"status": "blocked", "http_status": code}
                    self.blocked[host] = result
                    return result
                if code in {301, 302, 303, 307, 308} and location:
                    redirected = canonical_url(urljoin(url, location))
                    if redirected:
                        target = urlsplit(redirected)
                        if (target.hostname == host
                                and target.port in (None, 443 if target.scheme == "https" else 80)
                                and (urlsplit(url).scheme == "http" or target.scheme == "https")):
                            url = redirected
                            continue
                    return {"status": "redirect-review", "http_status": code, "location": location}
                return {"status": "missing" if code in {404, 410} else "http-error", "http_status": code}
            except (OSError, HTTPException, ValueError) as error:
                result = {"status": "network-error", "detail": str(error)}
                self.network_failures[host] += 1
                if self.network_failures[host] >= 3:
                    self.blocked[host] = {"status": "host-unavailable", "detail": str(error)}
                return result

            self.network_failures[host] = 0
            if len(data) > MAX_BYTES:
                return {"status": "too-large"}
            try:
                with Image.open(io.BytesIO(data)) as image:
                    if Image.MAX_IMAGE_PIXELS and image.width * image.height > Image.MAX_IMAGE_PIXELS:
                        return {"status": "too-large"}
                    image.verify()
                with Image.open(io.BytesIO(data)) as image:
                    image.load()
                    media_type = image.get_format_mimetype()
                    size = list(image.size)
            except (OSError, ValueError, SyntaxError, Image.DecompressionBombError, Image.DecompressionBombWarning):
                return {"status": "invalid-image", "http_status": 200, "final_url": url}
            return {
                "status": "saved", "sha256": hashlib.sha256(data).hexdigest(),
                "bytes": len(data), "media_type": media_type, "dimensions": size,
                "http_status": 200, "final_url": url, "data": data,
            }
        return {"status": "redirect-review", "detail": "too many redirects"}


def blob_path(archive, digest):
    if not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise ValueError("Invalid SHA-256 in manifest")
    return archive / "objects" / digest[:2] / digest


def capture_pending(archive, manifest_path, manifest, contact, retry, *, local_backup=False,
                    retry_redirects=False):
    stopped = {urlsplit(record["result"].get("capture_url", url)).hostname: record["result"]
               for url, record in manifest["images"].items()
               if record["result"]["status"] in {"blocked", "host-unavailable"}}
    by_host = defaultdict(list)
    for url, record in manifest["images"].items():
        result = record["result"]
        if not record["listed"] or (not local_backup and record["rights"]["basis"] == "unknown"):
            continue
        target = url
        if retry_redirects:
            if result["status"] != "redirect-review" or not result.get("location"):
                continue
            previous = urlsplit(result.get("capture_url", url))
            target = canonical_url(result["location"])
            if not target:
                continue
            next_hop = urlsplit(target)
            if (next_hop.hostname == previous.hostname or next_hop.hostname in stopped
                    or previous.scheme == "https" and next_hop.scheme != "https"):
                continue
        elif result["status"] != "pending" and (not retry or result["status"] == "saved"):
            continue
        by_host[urlsplit(target).hostname].append((url, target))
    pending = sum(map(len, by_host.values()))
    if not pending:
        return
    if not contact or any(ord(c) < 32 for c in contact):
        raise ValueError("--capture requires --contact with a crawler contact URL or email")
    downloader = Capture(contact)
    completed = Counter()
    pool = ThreadPoolExecutor(max_workers=12 if local_backup else 1)
    try:
        work = {}
        for urls in sorted(by_host.values(), key=len, reverse=True):
            queue = iter(urls)
            url, target = next(queue)
            work[pool.submit(downloader.fetch, target)] = (url, target, queue)
        print(f"Checking {pending} URLs across {len(by_host)} hosts.", flush=True)
        while work:
            done, _ = wait(work, return_when=FIRST_COMPLETED)
            for task in done:
                url, target, queue = work.pop(task)
                result = task.result()
                if result["status"] == "saved":
                    data = result.pop("data")
                    path = blob_path(archive, result["sha256"])
                    path.parent.mkdir(parents=True, exist_ok=True)
                    if not path.exists() or path.read_bytes() != data:
                        write_atomic(path, data)
                result["checked_at"] = timestamp()
                if local_backup:
                    result["capture_mode"] = "local-backup"
                if target != url:
                    result["capture_url"] = target
                manifest["images"][url]["result"] = result
                save_manifest(manifest_path, manifest)
                completed[result["status"]] += 1
                count = completed.total()
                if count % 50 == 0 or count == pending:
                    print(f"Checked {count}/{pending} URLs, saved {completed['saved']} responses.", flush=True)
                following = next(queue, None)
                if following is not None:
                    next_url, next_target = following
                    work[pool.submit(downloader.fetch, next_target)] = (next_url, next_target, queue)
    finally:
        pool.shutdown(cancel_futures=True)


def verify(archive, manifest):
    digests = {record["result"]["sha256"] for record in manifest["images"].values()
               if record["result"]["status"] == "saved"}
    for digest in sorted(digests):
        path = blob_path(archive, digest)
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError(f"Missing or corrupted object: {path}")
    print(f"Verified SHA-256 for {len(digests)} archived objects.")


def main():
    parser = argparse.ArgumentParser(
        description=__doc__,
        epilog='For capture, install Pillow and add reviewed URLs to ARCHIVE/rights.json. '
               'Use exact manifest URL keys and values like {"basis": "permission", '
               '"evidence": "Permission email, YYYY-MM-DD"}. Allowed bases: '
               + ", ".join(sorted(RIGHTS_BASES)),
    )
    parser.add_argument("--archive", type=Path, default=ROOT / "data/image-archive")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--capture", action="store_true", help="Fetch URLs reviewed in rights.json")
    mode.add_argument("--local-backup", action="store_true",
                      help="Save public image originals locally, retaining unknown rights labels")
    mode.add_argument("--verify", action="store_true", help="Check local objects against the manifest")
    parser.add_argument("--contact", help="Contact email or URL for the archive crawler User-Agent")
    retry_mode = parser.add_mutually_exclusive_group()
    retry_mode.add_argument("--retry", action="store_true", help="Retry previously unsuccessful captures")
    retry_mode.add_argument("--retry-redirects", action="store_true",
                            help="Check the destinations of recorded cross-host redirects")
    args = parser.parse_args()
    if (args.retry or args.retry_redirects) and not (args.capture or args.local_backup):
        parser.error("--retry and --retry-redirects require --capture or --local-backup")
    archive = args.archive
    manifest_path = archive / "manifest.json"
    try:
        if args.verify and not manifest_path.is_file():
            raise ValueError(f"Archive manifest not found at {manifest_path}")
        archive.mkdir(parents=True, exist_ok=True)
        with (archive / ".lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            manifest = read_json(manifest_path, {"version": 1, "images": {}, "unresolved_entries": []})
            if args.verify:
                verify(archive, manifest)
                return
            rights = read_json(archive / "rights.json", {})
            if not isinstance(rights, dict) or any(
                not isinstance(rule, dict) or rule.get("basis") not in RIGHTS_BASES
                or not isinstance(rule.get("evidence"), str) or not rule["evidence"].strip()
                for rule in rights.values()
            ):
                raise ValueError("Each rights.json URL needs an allowed basis and supporting evidence")
            entries, unresolved = inventory(ROOT)
            update_manifest(manifest, entries, unresolved, rights)
            save_manifest(manifest_path, manifest)
            if args.capture or args.local_backup:
                capture_pending(archive, manifest_path, manifest, args.contact, args.retry,
                                local_backup=args.local_backup, retry_redirects=args.retry_redirects)
            listed = [record for record in manifest["images"].values() if record["listed"]]
            unknown = sum(record["rights"]["basis"] == "unknown" for record in listed)
            hosts = Counter(urlsplit(url).hostname for url in entries)
            statuses = Counter(record["result"]["status"] for record in listed)
            references = sum(len(record["references"]) for record in listed)
            print(f"{len(listed)} distinct HTTP(S) URLs across {len(hosts)} hosts from "
                  f"{references} references. {len(unresolved)} unresolved references.")
            print(f"Rights review needed: {unknown}. Current capture results: {dict(statuses)}.")
            print("Largest hosts: " + ", ".join(f"{host} ({count})" for host, count in hosts.most_common(10)))
            print(f"Manifest: {manifest_path}")
    except (OSError, ValueError, sqlite3.Error, ImportError) as error:
        parser.exit(1, f"archive_images: {error}\n")


if __name__ == "__main__":
    main()

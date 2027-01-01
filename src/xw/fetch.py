"""Cache-first HTTP fetcher with per-host rate limiting.

Rules enforced here (not left to the caller):
  * honest User-Agent (with contact info when configured)
  * robots.txt enforcement is optional (config.crawl.respect_robots); default is off
  * per-host delay with jitter; Retry-After / backoff on 429 and 503
  * a hard stop on 401/402/403 (configurable): the source is marked blocked and not retried
  * off-site redirects are refused (e.g. a bot-paywall redirect), never followed
  * when supplied, the configured source site bounds the initial URL and every redirect
  * bot-challenge / interstitial pages (captcha, "just a moment", payment walls) are treated as blocks
  * per-source fetch budgets, per run, separate for listings and thread pages (Task 09)
  * every physical request (each redirect hop and each 429/503 retry) is throttled per host and counted
  * no network request without `crawl.contact` (the User-Agent must say who is asking)
  * successful response text is cached by content hash; a listing's copy expires after `crawl.listing_ttl_h` and a 404/410
    after `crawl.negative_ttl_h`, then is re-requested conditionally (ETag / Last-Modified) where the site allows
"""
from __future__ import annotations

import hashlib
import random
import re
import sqlite3
import time
from datetime import datetime, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Callable, NamedTuple
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import httpx

from .config import Config
from .db import now
from .parse.base import same_site


class FetchError(Exception):
    """Transient or per-URL failure. The caller may skip the URL."""


class Disallowed(FetchError):
    """robots.txt disallows this URL."""


class PolicyError(Exception):
    """Collection is not allowed to start (e.g. no contact configured). Nothing was requested."""


class BudgetExceeded(Exception):
    """The per-source fetch budget is used up."""


class Blocked(Exception):
    """The site refuses automated access. Stop using this source."""

    def __init__(self, reason: str, status: int | None = None):
        super().__init__(reason)
        self.reason = reason
        self.status = status


class FetchResult(NamedTuple):
    url: str
    status: int
    text: str
    from_cache: bool


_CHALLENGE = re.compile(
    r"(captcha|cf-chl|just a moment|attention required|verify you are (a )?human|"
    r"payment required|tollbit|access denied|bot (detection|protection))",
    re.I,
)


def looks_like_challenge(text: str) -> bool:
    return len(text) < 6000 and bool(_CHALLENGE.search(text))


def _age_s(stamp: str | None) -> float:
    """Seconds since an ISO `fetched_at` stamp; a missing or unreadable stamp counts as very old."""
    try:
        t = datetime.strptime(stamp or "", "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return float("inf")
    return (datetime.now(timezone.utc) - t).total_seconds()


def _retry_after(resp: httpx.Response) -> float:
    raw = resp.headers.get("retry-after", "")
    try:
        return min(float(raw), 120.0)
    except ValueError:
        return 0.0


def _web_url(url: str) -> httpx.URL:
    parsed = httpx.URL(url)
    if parsed.scheme not in ("http", "https") or not parsed.host or parsed.userinfo:
        raise httpx.InvalidURL("expected an absolute HTTP(S) URL without credentials")
    return parsed


class Fetcher:
    def __init__(
        self,
        cfg: Config,
        conn: sqlite3.Connection,
        client: httpx.Client | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ):
        self.cfg = cfg
        self.c = cfg.crawl
        self.conn = conn
        self.sleep = sleep
        self.clock = clock
        self.ua = self.c.user_agent + (f" (+{self.c.contact})" if self.c.contact else "")
        self.client = client or httpx.Client(
            headers={"User-Agent": self.ua, "Accept": "text/html,application/xhtml+xml"},
            timeout=self.c.timeout_s,
            follow_redirects=False,
        )
        self._last: dict[str, float] = {}
        self._robots: dict[tuple[str, bool], RobotFileParser] = {}
        self._consecutive: dict[str, int] = {}   # 429/503 in a row, per host
        self.requests: dict[str, int] = {}       # physical requests this run, per host
        self._spent: dict[tuple[str, str], int] = {}   # (source, kind) -> physical requests this run

    # -- politeness -------------------------------------------------------------------------
    def _throttle(self, host: str) -> None:
        delay = self.c.min_delay_s + random.uniform(0, self.c.jitter_s)
        last = self._last.get(host)
        now_t = self.clock()
        if last is not None and now_t - last < delay:
            self.sleep(delay - (now_t - last))
        self._last[host] = self.clock()

    def _request(self, url: str, *, base_url: str, source_id: str = "", kind: str = "thread",
                 budget: int | None = None, headers: dict[str, str] | None = None) -> tuple[httpx.Response, str]:
        """One logical fetch: every hop is throttled for its own host and counted as a request."""
        if base_url and not same_site(base_url, url):
            raise PolicyError(f"request URL {url!r} is outside the configured source site {base_url!r}")
        key = (source_id, kind)
        for _ in range(6):
            spent = self._spent.get(key, 0)
            if budget is not None and spent >= budget:
                raise BudgetExceeded(f"{kind} fetch budget {budget} reached for {source_id} in this run")
            host = _web_url(url).host
            self._throttle(host)
            self._spent[key] = spent + 1
            self.requests[host] = self.requests.get(host, 0) + 1
            if source_id:
                col = "listing_count" if kind == "listing" else "fetch_count"
                self.conn.execute(f"UPDATE sources SET {col} = {col} + 1 WHERE id=?", (source_id,))
            resp = self.client.get(url, headers=headers or None, follow_redirects=False)
            if resp.status_code in (301, 302, 303, 307, 308):
                loc = resp.headers.get("location")
                if not loc:
                    raise FetchError(f"redirect without Location from {url}")
                try:
                    nxt = str(_web_url(urljoin(url, loc)))
                except (ValueError, httpx.InvalidURL) as exc:
                    raise Blocked(f"invalid redirect from {url} to {loc!r}", resp.status_code) from exc
                if base_url and not same_site(base_url, nxt):
                    raise Blocked(f"redirected off-site to {nxt}", resp.status_code)
                url = nxt
                continue
            return resp, url
        raise FetchError("too many redirects")

    def allowed(self, url: str, *, base_url: str = "", source_id: str = "", kind: str = "thread",
                budget: int | None = None) -> bool:
        p = urlparse(url)
        origin = f"{p.scheme}://{p.netloc}"
        key = (origin, bool(base_url))
        rp = self._robots.get(key)
        if rp is None:
            self._require_contact()
            rp = RobotFileParser()
            try:
                resp, _ = self._request(f"{origin}/robots.txt", base_url=base_url, source_id=source_id,
                                        kind=kind, budget=budget)
                if resp.status_code in self.c.stop_statuses:
                    raise Blocked(f"HTTP {resp.status_code}: site refuses automated access", resp.status_code)
                if resp.status_code == 200:
                    rp.parse(resp.text.splitlines())
                elif resp.status_code >= 500:
                    rp.disallow_all = True
                else:
                    rp.parse([])
            except (httpx.HTTPError, FetchError):
                rp.disallow_all = True
            finally:
                if source_id:
                    self.conn.commit()
            rp.modified()  # without this can_fetch() answers False after parse()
            self._robots[key] = rp
        return rp.can_fetch(self.ua, url)

    def _require_contact(self) -> None:
        if not self.c.contact:
            raise PolicyError("crawl.contact is empty: set an email or URL in config/settings.local.yaml before "
                              "collecting, so site admins can reach you")

    # -- cache ------------------------------------------------------------------------------
    def _store_content(self, text: str) -> Path:
        content = text.encode("utf-8")
        path = self.cfg.cache_dir / (hashlib.sha256(content).hexdigest() + ".html")
        if path.exists():
            return path
        path.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=path.parent) as temp:
            temp.write(content)
            temp.flush()
            # Link only the complete file, and leave another writer's identical blob in place.
            try:
                path.hardlink_to(temp.name)
            except FileExistsError:
                pass
        return path

    def _backoff(self, attempt: int) -> float:
        return float(min(self.c.retry_delay_s * (2 ** attempt), self.c.max_retry_delay_s))

    def _cached(self, row: sqlite3.Row, max_age: float | None) -> str | None:
        """The cached text of a fetch row, or None when it must be requested again: the file is gone, a negative
        result is older than the negative TTL, or the copy is older than `max_age` seconds."""
        age = _age_s(row["fetched_at"])
        if int(row["status"]) in (404, 410):
            return "" if age < self.c.negative_ttl_h * 3600 else None
        if max_age is not None and age >= max_age:
            return None
        if not row["path"]:
            return ""
        path = Path(row["path"])
        try:
            return path.read_bytes().decode("utf-8", errors="replace")
        except FileNotFoundError:
            return None

    # -- main entry -------------------------------------------------------------------------
    def get(self, url: str, source_id: str, *, budget: int | None = None, refresh: bool = False,
            kind: str = "thread", max_age: float | None = None, base_url: str | None = None) -> FetchResult:
        """`kind` is "listing" or "thread": each has its own per-run budget and counter. `max_age` (seconds) lets a
        cached copy expire (listings); thread pages are kept until refreshed explicitly. Pass the configured
        `base_url` to constrain the initial URL and every hop to that site."""
        try:
            request_url = str(_web_url(url))
            site = str(_web_url(base_url)) if base_url is not None else request_url
        except httpx.InvalidURL as exc:
            raise PolicyError(f"invalid request URL {url!r} or source base URL {base_url!r}: {exc}") from exc
        if not same_site(site, request_url):
            raise PolicyError(f"request URL {url!r} is outside the configured source site {base_url!r}")

        row = self.conn.execute("SELECT * FROM fetches WHERE url=?", (url,)).fetchone()
        if row and not refresh:
            text = self._cached(row, max_age)
            if text is not None:
                return FetchResult(url, int(row["status"]), text, True)

        self._require_contact()
        if self.c.respect_robots and not self.allowed(request_url, base_url=site if base_url is not None else "",
                                                    source_id=source_id, kind=kind, budget=budget):
            raise Disallowed(f"robots.txt disallows {url}")

        conditional: dict[str, str] = {}
        if row and row["path"] and Path(row["path"]).exists() and int(row["status"]) == 200:
            if row["etag"]:
                conditional["If-None-Match"] = row["etag"]
            if row["last_modified"]:
                conditional["If-Modified-Since"] = row["last_modified"]

        resp: httpx.Response | None = None
        tries = max(1, int(self.c.max_attempts))
        last = ""
        for attempt in range(tries):
            try:
                resp, final = self._request(request_url, base_url=site, source_id=source_id, kind=kind,
                                            budget=budget, headers=conditional)
            except httpx.TransportError as exc:     # timeout, reset, DNS: transient
                last = f"{type(exc).__name__}: {exc}"
                resp = None
                if attempt + 1 < tries:
                    self.sleep(self._backoff(attempt))
                continue
            except httpx.HTTPError as exc:
                self.conn.commit()
                raise FetchError(f"{type(exc).__name__}: {exc}") from exc
            except (Blocked, BudgetExceeded, FetchError):
                self.conn.commit()
                raise
            host = _web_url(final).host
            status = resp.status_code
            if status in (500, 502, 504):
                last = f"HTTP {status}"
                if attempt + 1 < tries:
                    self.sleep(self._backoff(attempt))
                continue
            if status in self.c.stop_statuses:
                self.conn.commit()
                raise Blocked(f"HTTP {status}: site refuses automated access", status)
            if status in (429, 503):
                n = self._consecutive[host] = self._consecutive.get(host, 0) + 1
                if n >= self.c.max_consecutive_429:
                    self.conn.commit()
                    raise Blocked(f"HTTP {status} {n}x in a row from {host}: rate-limited", status)
                last = f"HTTP {status}"
                if attempt + 1 < tries:
                    self.sleep(_retry_after(resp) or self._backoff(attempt))   # a site's Retry-After is honoured in full
                continue
            break
        else:
            self.conn.commit()
            raise FetchError(f"transient: {last} on {url} after {tries} attempts")
        assert resp is not None
        self._consecutive[host] = 0

        status = resp.status_code
        if status == 304 and conditional:
            self.conn.execute("UPDATE fetches SET fetched_at=?, kind=? WHERE url=?", (now(), kind, url))
            self.conn.commit()
            return FetchResult(url, int(row["status"]), Path(row["path"]).read_bytes().decode("utf-8", errors="replace"), True)
        if status in (404, 410):
            self._record(url, source_id, status, None, kind)
            return FetchResult(url, status, "", False)
        if status >= 400 or status == 304:
            self.conn.commit()
            raise FetchError(f"HTTP {status} for {url}")

        text = resp.text
        if looks_like_challenge(text):
            self.conn.commit()
            raise Blocked("bot-challenge or access-wall page returned", status)
        path = self._store_content(text)
        self._record(url, source_id, status, str(path), kind, resp.headers.get("etag", ""),
                     resp.headers.get("last-modified", ""))
        return FetchResult(url, status, text, False)

    def _record(self, url: str, source_id: str, status: int, path: str | None, kind: str = "thread",
                etag: str = "", last_modified: str = "") -> None:
        self.conn.execute(
            "INSERT OR REPLACE INTO fetches(url, source_id, status, path, fetched_at, kind, etag, last_modified) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (url, source_id, status, path, now(), kind, etag, last_modified),
        )
        self.conn.commit()

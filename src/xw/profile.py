"""Stage profiling (Task 15): wall and CPU time, peak memory, SQL statements and named counters (model calls,
tokens) for one stage. `xw export --profile` and `xw qa --profile` print it as JSON on stderr."""
from __future__ import annotations

import resource
import sqlite3
import sys
import time
from collections import Counter
from typing import Any


class Profile:
    def __init__(self, conn: sqlite3.Connection | None = None):
        self.conn, self.counters = conn, Counter()
        self._start = self._cpu = 0.0
        self.wall = self.cpu = 0.0

    def _trace(self, statement: str) -> None:
        self.counters["sql_statements"] += 1

    def count(self, name: str, n: int = 1) -> None:
        self.counters[name] += n

    def __enter__(self) -> "Profile":
        self._start, self._cpu = time.perf_counter(), time.process_time()
        if self.conn is not None:
            self.conn.set_trace_callback(self._trace)
        return self

    def __exit__(self, *exc: Any) -> None:
        self.wall, self.cpu = time.perf_counter() - self._start, time.process_time() - self._cpu
        if self.conn is not None:
            self.conn.set_trace_callback(None)

    def report(self) -> dict[str, Any]:
        rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        peak_mb = rss / (1024 * 1024) if sys.platform == "darwin" else rss / 1024   # bytes on macOS, KiB on Linux
        return {"wall_s": round(self.wall, 3), "cpu_s": round(self.cpu, 3), "peak_rss_mb": round(peak_mb, 1),
                "sql_statements": self.counters.get("sql_statements", 0),
                **{k: v for k, v in sorted(self.counters.items()) if k != "sql_statements"}}

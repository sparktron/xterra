"""One writer per stage (Task 15). `extract`, `verify`, `summarize` and a non-preview `export` each hold a named lease
in the database while they run, so two processes never take the same queue or replace the wiki at the same time.

A lease is taken in a write transaction. A lease left behind is taken over when its process is gone (same host:
the pid no longer exists) or its heartbeat is older than `STALE_S` (another host, where the pid cannot be checked).
"""
from __future__ import annotations

import os
import socket
import sqlite3
import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Iterator

from .db import now

STALE_S = 6 * 3600


class LeaseHeld(RuntimeError):
    pass


@dataclass
class Lease:
    name: str
    owner: str
    pid: int
    host: str


def _alive(pid: int, host: str, heartbeat: float) -> bool:
    if host != socket.gethostname():
        return time.time() - heartbeat < STALE_S
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        pass
    return time.time() - heartbeat < STALE_S


def acquire(conn: sqlite3.Connection, name: str) -> Lease:
    lease = Lease(name, uuid.uuid4().hex, os.getpid(), socket.gethostname())
    if conn.in_transaction:
        conn.commit()
    conn.execute("BEGIN IMMEDIATE")
    try:
        held = conn.execute("SELECT owner, pid, host, acquired_at, heartbeat FROM leases WHERE name=?", (name,)).fetchone()
        if held and _alive(held["pid"], held["host"], held["heartbeat"]):
            raise LeaseHeld(f"{name} is already running (pid {held['pid']} on {held['host']} since {held['acquired_at']})")
        conn.execute("INSERT OR REPLACE INTO leases(name, owner, pid, host, acquired_at, heartbeat) VALUES(?,?,?,?,?,?)",
                     (name, lease.owner, lease.pid, lease.host, now(), time.time()))
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    return lease


def release(conn: sqlite3.Connection, lease: Lease) -> None:
    if conn.in_transaction:
        conn.commit()
    conn.execute("DELETE FROM leases WHERE name=? AND owner=?", (lease.name, lease.owner))
    conn.commit()


def beat(conn: sqlite3.Connection, lease: Lease) -> None:
    conn.execute("UPDATE leases SET heartbeat=? WHERE name=? AND owner=?", (time.time(), lease.name, lease.owner))


@contextmanager
def hold(conn: sqlite3.Connection, name: str) -> Iterator[Lease]:
    lease = acquire(conn, name)
    try:
        yield lease
    finally:
        release(conn, lease)

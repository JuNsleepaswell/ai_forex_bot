"""Append-only, hash-chained JSON-lines log for forward test F1.

Each line: {seq, ts_utc, kind, payload, rules_sha, git_head, prev, hash}.  hash = sha256(canonical JSON of the line WITHOUT 'hash'); prev = the previous line's hash (genesis f1_rules.LOG_GENESIS).
Editing, deleting or reordering any line breaks verify().  Lines are flushed and fsynced before append() returns."""
import contextlib
import hashlib
import json
import os
import subprocess
import time
from datetime import datetime, timezone

try:
    import msvcrt
except ImportError:                              # not Windows
    msvcrt = None
    import fcntl

import f1_rules as R

LOCK_TIMEOUT_S = 60.0


class LogLockTimeout(RuntimeError):
    pass


@contextlib.contextmanager
def file_lock(path: str, timeout_s: float | None = None):
    """Cross-process exclusive lock on <path>.lock (one byte lock, polled).  EVERY read and write of a shared log file goes through it, so two jobs can never interleave a write or read a half-written line.
    Not re-entrant: code holding the lock must use the *_nolock helpers."""
    lp = path + ".lock"
    os.makedirs(os.path.dirname(os.path.abspath(lp)), exist_ok=True)
    fd = os.open(lp, os.O_RDWR | os.O_CREAT)
    t0 = time.monotonic()
    limit = LOCK_TIMEOUT_S if timeout_s is None else timeout_s
    try:
        while True:
            try:
                if msvcrt:
                    os.lseek(fd, 0, 0)
                    msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
                else:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if time.monotonic() - t0 > limit:
                    raise LogLockTimeout(f"could not lock {os.path.basename(path)} within {limit:.0f} s")
                time.sleep(0.02)
        try:
            yield
        finally:
            if msvcrt:
                os.lseek(fd, 0, 0)
                msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        os.close(fd)


def append_fault(path: str, rec: dict) -> None:
    """The faults file is a plain append-only JSON-lines file (NOT hash-chained, so a broken chain elsewhere can never stop a fault from being recorded).  Locked like every other shared file."""
    with file_lock(path):
        with open(path, "a", encoding="utf-8", newline="\n") as f:
            f.write(canonical(rec) + "\n")
            f.flush()
            os.fsync(f.fileno())


def read_faults(path: str) -> list:
    if not os.path.exists(path):
        return []
    with file_lock(path):
        lines = open(path, encoding="utf-8").read().split("\n")
    out = []
    for ln in lines:
        if ln.strip():
            try:
                out.append(json.loads(ln))
            except ValueError:
                out.append({"kind": "LOG_FAULT", "job": "?", "log": os.path.basename(path), "problem": "unparseable faults line"})
    return out


def canonical(d: dict) -> str:
    return json.dumps(d, sort_keys=True, separators=(",", ":"), ensure_ascii=True, default=str)


def line_hash(rec: dict) -> str:
    return hashlib.sha256(canonical({k: v for k, v in rec.items() if k != "hash"}).encode("utf-8")).hexdigest()


def git_head(repo: str = R.REPO) -> str:
    try:
        h = subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True, check=True).stdout.strip()
        dirty = subprocess.run(["git", "status", "--porcelain", "--", "src/f1_rules.py"], cwd=repo, capture_output=True, text=True, check=True).stdout.strip()
        return h + ("+dirty-rules" if dirty else "")
    except Exception:
        return "unknown"


class ChainLog:
    def __init__(self, path: str, rules_sha: str | None = None, head: str | None = None, clock=None):
        self.path = path
        self.rules_sha = rules_sha or R.rules_sha()
        self.head = head if head is not None else git_head()
        self.clock = clock or (lambda: datetime.now(timezone.utc))
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)

    def _records_nolock(self) -> list:
        if not os.path.exists(self.path):
            return []
        with open(self.path, encoding="utf-8") as f:
            return [json.loads(ln) for ln in f if ln.strip()]

    def records(self) -> list:
        with file_lock(self.path):
            return self._records_nolock()

    def last_hash(self) -> str:
        recs = self.records()
        return recs[-1]["hash"] if recs else R.LOG_GENESIS

    def append(self, kind: str, payload: dict) -> dict:
        with file_lock(self.path):                    # read the tail, build the link and write the line as ONE locked step
            return self._append_nolock(kind, payload)

    def _append_nolock(self, kind: str, payload: dict) -> dict:
        recs = self._records_nolock()
        rec = {"seq": len(recs), "ts_utc": self.clock().strftime("%Y-%m-%dT%H:%M:%S.%fZ"), "kind": kind, "payload": payload,
               "rules_sha": self.rules_sha, "git_head": self.head, "prev": recs[-1]["hash"] if recs else R.LOG_GENESIS}
        rec["hash"] = line_hash(rec)
        with open(self.path, "a", encoding="utf-8", newline="\n") as f:
            f.write(canonical(rec) + "\n")
            f.flush()
            os.fsync(f.fileno())
        return rec

    def verify_detail(self) -> dict:
        """{ok, line, problem}: walks the RAW file, so an unparseable or stray line is reported (1-based file line number) instead of raising.  Checks JSON, seq, prev link and hash of every line (a fork shows as a repeated seq or a broken prev)."""
        if not os.path.exists(self.path):
            return {"ok": True, "line": None, "problem": ""}
        with file_lock(self.path):
            lines = open(self.path, encoding="utf-8").read().split("\n")
        prev, n = R.LOG_GENESIS, 0
        for lineno, ln in enumerate(lines, 1):
            if not ln.strip():
                continue
            try:
                rec = json.loads(ln)
            except ValueError:
                return {"ok": False, "line": lineno, "problem": "unparseable (stray or partial) line"}
            if not isinstance(rec, dict):
                return {"ok": False, "line": lineno, "problem": "not a record"}
            if rec.get("seq") != n:
                return {"ok": False, "line": lineno, "problem": f"seq {rec.get('seq')} where {n} expected"}
            if rec.get("prev") != prev:
                return {"ok": False, "line": lineno, "problem": "broken prev link"}
            if rec.get("hash") != line_hash(rec):
                return {"ok": False, "line": lineno, "problem": "hash mismatch"}
            prev, n = rec["hash"], n + 1
        return {"ok": True, "line": None, "problem": ""}

    def verify(self) -> tuple:
        """(ok, problem) -- checks seq, prev links and every hash."""
        d = self.verify_detail()
        return d["ok"], ("" if d["ok"] else f"line {d['line']}: {d['problem']}")

    def has_key(self, key: str) -> bool:
        return any(r["payload"].get("key") == key for r in self.records())

    def find(self, key: str, kind: str | None = None) -> list:
        return [r for r in self.records() if r["payload"].get("key") == key and (kind is None or r["kind"] == kind)]

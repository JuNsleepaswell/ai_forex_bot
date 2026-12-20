"""Append-only, hash-chained JSON-lines log for forward test F1.

Each line: {seq, ts_utc, kind, payload, rules_sha, git_head, prev, hash}.  hash = sha256(canonical JSON of the line WITHOUT 'hash'); prev = the previous line's hash (genesis f1_rules.LOG_GENESIS).
Editing, deleting or reordering any line breaks verify().  Lines are flushed and fsynced before append() returns."""
import hashlib
import json
import os
import subprocess
from datetime import datetime, timezone

import f1_rules as R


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

    def records(self) -> list:
        if not os.path.exists(self.path):
            return []
        with open(self.path, encoding="utf-8") as f:
            return [json.loads(ln) for ln in f if ln.strip()]

    def last_hash(self) -> str:
        recs = self.records()
        return recs[-1]["hash"] if recs else R.LOG_GENESIS

    def append(self, kind: str, payload: dict) -> dict:
        recs = self.records()
        rec = {"seq": len(recs), "ts_utc": self.clock().strftime("%Y-%m-%dT%H:%M:%S.%fZ"), "kind": kind, "payload": payload,
               "rules_sha": self.rules_sha, "git_head": self.head, "prev": recs[-1]["hash"] if recs else R.LOG_GENESIS}
        rec["hash"] = line_hash(rec)
        with open(self.path, "a", encoding="utf-8", newline="\n") as f:
            f.write(canonical(rec) + "\n")
            f.flush()
            os.fsync(f.fileno())
        return rec

    def verify(self) -> tuple:
        """(ok, problem) -- checks seq, prev links and every hash."""
        prev = R.LOG_GENESIS
        for i, rec in enumerate(self.records()):
            if rec.get("seq") != i:
                return False, f"line {i}: seq {rec.get('seq')}"
            if rec.get("prev") != prev:
                return False, f"line {i}: broken prev link"
            if rec.get("hash") != line_hash(rec):
                return False, f"line {i}: hash mismatch"
            prev = rec["hash"]
        return True, ""

    def has_key(self, key: str) -> bool:
        return any(r["payload"].get("key") == key for r in self.records())

    def find(self, key: str, kind: str | None = None) -> list:
        return [r for r in self.records() if r["payload"].get("key") == key and (kind is None or r["kind"] == kind)]

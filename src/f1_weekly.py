#!/usr/bin/env python3
"""Weekly commit of the F1 dry-run record (automatic, Mondays).  Commits ONLY the tracked dry-run signal log and the spread table (market data and RUN records, no account data), with NO Co-Authored-By trailer,
then pushes the current branch.  Never touches the private logs (gitignored), the live signal log, code or rules.  Read-only towards the terminal (it only refreshes the spread table, which reads D1 bars).

Registered as the task F1_WeeklyCommit (Mondays 10:30 MYT: after the entry job at 06:00-07:00 and the last spread sample at 10:00:20).  A broken hash chain, or a failed push, is written to the faults file and the
script still exits 0."""
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pandas as pd  # noqa: E402

import f1_log as LOG  # noqa: E402
import f1_rules as R  # noqa: E402

ALLOWED = ("forward_f1/dryrun/signals.jsonl", "forward_f1/reports/spread_table.md")      # the ONLY paths this script may commit
MESSAGE = "Weekly commit of the tracked F1 dry-run signal log and spread table (automatic, Monday): market data and RUN records only, no account data; no rule, pin or code change"


def _git(repo: str, *args: str):
    return subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True)


def weekly(repo: str = R.REPO, push: bool = True, today=None, refresh: bool = True, force: bool = False, faults_path: str | None = None) -> dict:
    faults_path = faults_path or os.path.join(repo, "forward_f1", "faults.jsonl")
    today = pd.Timestamp(today) if today is not None else pd.Timestamp.now()
    if today.weekday() != 0 and not force:
        return {"state": "NOT_MONDAY"}
    sig_path = os.path.join(repo, "forward_f1", "dryrun", "signals.jsonl")
    d = LOG.ChainLog(sig_path).verify_detail()
    if not d["ok"]:                                                       # never commit a broken chain: record the fault and stop
        LOG.append_fault(faults_path, {"kind": "LOG_FAULT", "job": "weekly", "time_utc": pd.Timestamp.utcnow().tz_localize(None).isoformat(), "log": "dryrun/signals.jsonl", "first_bad_line": d["line"], "problem": d["problem"]})
        return {"state": "LOG_FAULT"}
    if refresh:
        try:                                                              # best effort: a failed refresh never stops the commit of the log
            subprocess.run([sys.executable, os.path.join(repo, "src", "f1_jobs.py"), "spreadtable", "--i-understand-this-trades"], cwd=repo, capture_output=True, timeout=180)
        except Exception:
            pass
    branch = _git(repo, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
    if not branch or branch == "HEAD":
        return {"state": "DETACHED_HEAD"}
    paths = [p for p in ALLOWED if os.path.exists(os.path.join(repo, p))]
    with LOG.file_lock(sig_path):                                         # no job may append while git reads the log
        _git(repo, "add", "--", *paths)
    if not _git(repo, "diff", "--cached", "--name-only", "--", *paths).stdout.strip():
        return {"state": "NOTHING_TO_COMMIT"}
    c = _git(repo, "commit", "-m", MESSAGE, "--only", "--", *paths)       # --only: whatever else is staged or dirty is left alone; no trailer is ever added
    if c.returncode != 0:
        LOG.append_fault(faults_path, {"kind": "WEEKLY_FAULT", "job": "weekly", "time_utc": pd.Timestamp.utcnow().tz_localize(None).isoformat(), "problem": "commit failed: " + c.stderr.strip()[:200]})
        return {"state": "COMMIT_FAILED"}
    res = {"state": "COMMITTED", "branch": branch, "pushed": False}
    if push:
        p = _git(repo, "push", "origin", branch)
        res["pushed"] = p.returncode == 0
        if p.returncode != 0:
            LOG.append_fault(faults_path, {"kind": "WEEKLY_FAULT", "job": "weekly", "time_utc": pd.Timestamp.utcnow().tz_localize(None).isoformat(), "problem": "push failed: " + p.stderr.strip()[:200]})
            res["state"] = "PUSH_FAILED"
    return res


if __name__ == "__main__":
    print(weekly(force="--force" in sys.argv, push="--no-push" not in sys.argv))
    sys.exit(0)

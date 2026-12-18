#!/usr/bin/env python3
"""study35_fetch.py -- polite fetcher for official central-bank pages (Study 35, Step 1).
Rules: robots.txt honoured where one exists; >= 5 s between requests to the same host (the ECB crawl-delay is 5 s);
raw pages cached under data/study35_raw/ (gitignored, never committed); non-commercial research use only (BoE, BoJ terms)."""
import hashlib
import os
import time
import urllib.request
import urllib.robotparser as rp
from urllib.parse import urlparse

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(REPO, "data", "study35_raw")
UA = "research-client (non-commercial academic research; polite, 5s delay)"
MIN_DELAY = 5.0
_last = {}
_robots = {}


def _allowed(url: str) -> bool:
    u = urlparse(url)
    base = f"{u.scheme}://{u.netloc}"
    if base not in _robots:
        p = rp.RobotFileParser()
        try:
            raw = urllib.request.urlopen(urllib.request.Request(base + "/robots.txt", headers={"User-Agent": UA}), timeout=30).read().decode("utf-8", "replace")
            p.parse(raw.splitlines())
        except Exception:
            p.parse([])                    # no readable robots.txt (404): nothing disallowed
        _robots[base] = p
    return _robots[base].can_fetch(UA, url) and _robots[base].can_fetch("*", url)


def fetch(url: str) -> str:
    os.makedirs(RAW, exist_ok=True)
    path = os.path.join(RAW, hashlib.sha1(url.encode()).hexdigest() + ".html")
    if os.path.exists(path):
        return open(path, encoding="utf-8").read()
    if not _allowed(url):
        raise PermissionError("robots.txt disallows " + url)
    host = urlparse(url).netloc
    wait = MIN_DELAY - (time.time() - _last.get(host, 0))
    if wait > 0:
        time.sleep(wait)
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en"})
    t = urllib.request.urlopen(req, timeout=60).read().decode("utf-8", "replace")
    _last[host] = time.time()
    open(path, "w", encoding="utf-8").write(t)
    return t


def fetch_bytes(url: str) -> bytes:
    """Binary variant (PDF) with the same politeness rules; cached as <sha1(url)>.bin."""
    os.makedirs(RAW, exist_ok=True)
    path = os.path.join(RAW, hashlib.sha1(url.encode()).hexdigest() + ".bin")
    if os.path.exists(path):
        return open(path, "rb").read()
    if not _allowed(url):
        raise PermissionError("robots.txt disallows " + url)
    host = urlparse(url).netloc
    wait = MIN_DELAY - (time.time() - _last.get(host, 0))
    if wait > 0:
        time.sleep(wait)
    b = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en"}), timeout=60).read()
    _last[host] = time.time()
    open(path, "wb").write(b)
    return b

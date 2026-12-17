#!/usr/bin/env python3
"""
study30_data.py -- Study 30 data loader: Binance official public data (data.binance.vision), spot daily klines (1d), BTCUSDT and ETHUSDT.

Only that host is used (monthly zips + their .CHECKSUM files, sha256 verified).  Raw files live under data/crypto/raw/ (git-ignored).  Nothing here computes a
strategy result; the loader normalises timestamps, checks the bars and reports gaps.  Missing days are NEVER forward-filled.

Prices are in USDT; Malaysian exchanges quote MYR.  The strategy and its buy-and-hold benchmark share the same currency, so the comparison is like for like; the
MYR/USD exposure is a stated limitation, not tested (see results/study30/NOTE.md).
"""
import hashlib
import io
import os
import time
import zipfile

import numpy as np
import pandas as pd

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW_DIR = os.path.join(REPO, "data", "crypto", "raw")
HOST = "https://data.binance.vision"
URL_FMT = HOST + "/data/spot/monthly/klines/{sym}/{iv}/{sym}-{iv}-{ym}.zip"
FIRST_MONTH = "2017-08"
MS_PER_DAY = 86_400_000
COLS = ["open_time", "open", "high", "low", "close", "volume", "close_time", "quote_volume", "trades", "taker_base", "taker_quote", "ignore"]
MAX_GAP_DAYS_HOLDOUT = 3          # a run of MORE than this many missing days inside the holdout is a hard failure


class DataError(RuntimeError):
    pass


def months(first: str, last: str) -> list:
    return [p.strftime("%Y-%m") for p in pd.period_range(first, last, freq="M")]


# ---- download and checksum -------------------------------------------------------------------------------------------------------------------------------
def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def parse_checksum(text: str, filename: str) -> str:
    """Binance .CHECKSUM files hold '<sha256>  <filename>'."""
    parts = text.strip().split()
    if len(parts) < 2 or len(parts[0]) != 64:
        raise DataError(f"malformed checksum file for {filename}: {text[:80]!r}")
    if os.path.basename(parts[1].lstrip("*")) != filename:
        raise DataError(f"checksum file names {parts[1]!r}, expected {filename!r}")
    return parts[0].lower()


def verify_zip(zip_bytes: bytes, checksum_text: str, filename: str) -> None:
    want = parse_checksum(checksum_text, filename)
    got = sha256_bytes(zip_bytes)
    if got != want:
        raise DataError(f"CHECKSUM MISMATCH for {filename}: expected {want}, got {got}")


def _get(url: str, tries: int = 4, timeout: int = 60) -> bytes:
    import requests
    last = None
    for k in range(tries):
        try:
            r = requests.get(url, timeout=timeout)
            if r.status_code == 200:
                return r.content
            last = f"HTTP {r.status_code}"
            if r.status_code == 404:
                break
        except Exception as e:  # noqa: BLE001
            last = repr(e)
        time.sleep(2 * (k + 1))
    raise DataError(f"download failed for {url}: {last}")


def download_month(sym: str, ym: str, raw_dir: str = RAW_DIR, interval: str = "1d") -> str:
    """Download one monthly zip and its checksum, verify, keep both under raw_dir/sym/.  A file already on disk is re-verified, not re-downloaded."""
    d = os.path.join(raw_dir, sym) if interval == "1d" else os.path.join(raw_dir, interval, sym)      # 1d keeps its Study 30 location
    os.makedirs(d, exist_ok=True)
    name = f"{sym}-{interval}-{ym}.zip"
    zp, cp = os.path.join(d, name), os.path.join(d, name + ".CHECKSUM")
    if not (os.path.exists(zp) and os.path.exists(cp)):
        url = URL_FMT.format(sym=sym, iv=interval, ym=ym)
        zb, cb = _get(url), _get(url + ".CHECKSUM")
        verify_zip(zb, cb.decode("utf-8"), name)
        open(zp, "wb").write(zb)
        open(cp, "wb").write(cb)
    else:
        verify_zip(open(zp, "rb").read(), open(cp, encoding="utf-8").read(), name)
    return zp


# ---- parsing -----------------------------------------------------------------------------------------------------------------------------------------------
def to_ms(ts: np.ndarray, name: str = "") -> np.ndarray:
    """Normalise one file's open_time column to milliseconds.  13-digit values are ms, 16-digit values are microseconds (Binance switched spot files to
    microseconds in 2025).  A file that mixes units, or any other magnitude, is an error."""
    ts = np.asarray(ts, dtype=np.int64)
    digits = np.array([len(str(abs(int(x)))) for x in ts])
    units = set(digits.tolist())
    if units == {13}:
        return ts
    if units == {16}:
        return ts // 1000
    raise DataError(f"mixed or unknown timestamp units in {name}: digit counts {sorted(units)}")


def parse_zip(zip_bytes: bytes, name: str = "", align_ms: int = MS_PER_DAY, on_misaligned: str = "raise") -> pd.DataFrame:
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as z:
        members = z.namelist()
        if len(members) != 1:
            raise DataError(f"{name}: expected one csv in the zip, found {members}")
        raw = z.read(members[0]).decode("utf-8")
    first = raw.lstrip().split("\n", 1)[0]
    df = pd.read_csv(io.StringIO(raw), header=0 if first[:1].isalpha() else None, names=COLS if not first[:1].isalpha() else None)
    if list(df.columns[:6]) != COLS[:6]:
        df.columns = COLS[:len(df.columns)]
    ms = to_ms(df["open_time"].values, name)
    off = ms % align_ms != 0
    dropped = []
    if off.any():
        if on_misaligned != "drop":
            raise DataError(f"{name}: open_time not aligned to the bar start (UTC)")
        dropped = [pd.Timestamp(int(x), unit="ms") for x in ms[off]]          # logged by the caller, never snapped to the grid
        df, ms = df[~off], ms[~off]
    out = df[["open", "high", "low", "close", "volume"]].astype(float).copy()
    out.index = pd.to_datetime(ms, unit="ms", utc=True).tz_localize(None)
    if align_ms == MS_PER_DAY:
        out.index = out.index.normalize()
    out.index.name = "date"
    out.attrs["dropped_off_grid"] = dropped
    return out


def load_raw(sym: str, first: str, last: str, raw_dir: str = RAW_DIR) -> pd.DataFrame:
    """Concatenate the monthly files (checksum-verified), month by month; units are normalised per file."""
    frames = []
    for ym in months(first, last):
        zp = download_month(sym, ym, raw_dir)
        frames.append(parse_zip(open(zp, "rb").read(), os.path.basename(zp)))
    return pd.concat(frames)


# ---- checks ------------------------------------------------------------------------------------------------------------------------------------------------
def check_bars(df: pd.DataFrame, name: str = "") -> None:
    if df.index.has_duplicates:
        raise DataError(f"{name}: duplicate timestamps: {df.index[df.index.duplicated()][:5].tolist()}")
    if not df.index.is_monotonic_increasing:
        raise DataError(f"{name}: timestamps not strictly increasing")
    if df.isna().any().any():
        raise DataError(f"{name}: NaN in bars")
    bad = ((df["low"] > df["open"]) | (df["low"] > df["close"]) | (df["high"] < df["open"]) | (df["high"] < df["close"]) | (df["low"] > df["high"])
           | (df[["open", "high", "low", "close"]] <= 0).any(axis=1) | (df["volume"] <= 0))
    if bad.any():
        raise DataError(f"{name}: {int(bad.sum())} bars fail the OHLC/volume sanity check, first {df.index[bad][0].date()}")


def find_gaps(df: pd.DataFrame) -> pd.DataFrame:
    """Runs of missing calendar days: columns start, end, n_missing.  Nothing is filled."""
    full = pd.date_range(df.index.min(), df.index.max(), freq="D")
    missing = full.difference(df.index)
    if len(missing) == 0:
        return pd.DataFrame(columns=["start", "end", "n_missing"])
    runs, start, prev = [], missing[0], missing[0]
    for d in missing[1:]:
        if (d - prev).days != 1:
            runs.append((start, prev, (prev - start).days + 1))
            start = d
        prev = d
    runs.append((start, prev, (prev - start).days + 1))
    return pd.DataFrame(runs, columns=["start", "end", "n_missing"])


def check_holdout_gaps(gaps: pd.DataFrame, holdout_start: str, holdout_end: str, max_gap: int = MAX_GAP_DAYS_HOLDOUT, name: str = "") -> None:
    """A run of more than `max_gap` missing days that overlaps the holdout is a hard failure."""
    if gaps.empty:
        return
    hs, he = pd.Timestamp(holdout_start), pd.Timestamp(holdout_end)
    inside = gaps[(gaps["end"] >= hs) & (gaps["start"] <= he)]
    big = inside[inside["n_missing"] > max_gap]
    if len(big):
        raise DataError(f"{name}: gap(s) longer than {max_gap} days in the holdout: {big.to_dict('records')}")


def load_asset(sym: str, last_month: str = "2026-11", data_end: str = "2026-11-30", holdout=("2022-01-01", "2026-11-30"), raw_dir: str = RAW_DIR) -> tuple:
    """Verified, checked daily bars up to data_end, and the gap table (logged, not filled)."""
    df = load_raw(sym, FIRST_MONTH, last_month, raw_dir)
    df = df.loc[:pd.Timestamp(data_end)]
    check_bars(df, sym)
    gaps = find_gaps(df)
    check_holdout_gaps(gaps, holdout[0], holdout[1], name=sym)
    return df, gaps


if __name__ == "__main__":
    for s in ("BTCUSDT", "ETHUSDT"):
        d, g = load_asset(s)
        print(s, len(d), d.index.min().date(), d.index.max().date(), "gaps:", len(g))
        if len(g):
            print(g.to_string())

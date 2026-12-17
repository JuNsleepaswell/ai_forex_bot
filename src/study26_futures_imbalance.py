#!/usr/bin/env python3
"""
study26_futures_imbalance.py -- Study 26: top-of-book imbalance screen on CME Euro FX futures (6E and M6E).  ONE SCREEN.

Hypothesis ("who loses"), stated before any data: when the resting size at the best bid greatly exceeds the size at the best ask, the next
short-horizon price move tends to be up (and the reverse), because the side with the thin queue gets run over by incoming market orders;
passive quoters who leave the thin side exposed lose to anyone who reads the imbalance.  Whether a retail trader 500 ms away from the matching
engine can still collect that edge after crossing the spread and paying commission is exactly what this screen asks.

HISTORY OF THIS STUDY, for the record: it was first specified on Dukascopy FX ticks.  Dukascopy's Terms of Use bar scraper / robot / bot access
to site data without prior express written consent and do not expressly allow bulk tick download, so the study was NOT run on that data and
nothing was downloaded.  It is specified here on licensed CME data from Databento instead.

STATUS OF THIS FILE AT FIRST COMMIT: constants and gates ONLY.  Nothing has been downloaded, no price has been read, no cost estimate has been
requested.  The implementation (including the spending guard) is added in a LATER commit; tests/test_study26_futures_imbalance.py fails if the
constants block changes after the gates commit.  Decisions made after results are recorded ONLY as dated AMENDMENTS outside the constants block.

Points the brief left open, resolved here BEFORE any data (listed so they can be challenged):
  1. "4 quarters" cannot exist in a 3-month sample: O4 uses FOUR EQUAL CONSECUTIVE BLOCKS of CME trading days (about 16 days each).
  2. The gates are evaluated per (instrument, horizon) CELL: 2 instruments x 3 horizons = 6 cells x 4 gates = 24 gates, all counted.
  3. The closing rule is evaluated over the 6 cells: KILLED unless at least one cell passes both O1 and O3.
  4. Decision times are a fixed grid and one position per cell at a time (below), so overlapping holds never stack.
"""
import os
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(REPO, "src")

# =============================================================================================
# PRE-COMMITTED CONSTANTS AND GATES  (dated 2026-12-17; committed BEFORE any download or cost estimate)
# =============================================================================================

# ---- data (Databento, CME Globex) -------------------------------------------------------------------------------
DATASET = "GLBX.MDP3"
SCHEMA = "mbp-1"                        # top of book with sizes, plus trades.  mbp-10 is NOT used, to keep the cost down (a depth beyond the best level is not tested)
SYMBOLS = (("6E", "6E.v.0", 125_000.0, 2.50),      # (label, Databento continuous symbol = front month ranked by VOLUME, USD per 1.00 of price, USD commission per side per contract)
           ("M6E", "M6E.v.0", 12_500.0, 1.50))
STYPE_IN = "continuous"
DATA_START = "2026-09-17"               # the most recent 3 calendar months ending at the last complete UTC day before the study was specified (2026-12-16 inclusive)
DATA_END_EXCLUSIVE = "2026-12-17"
API_KEY_ENV = "DATABENTO_API_KEY"       # read from the environment only; never committed, logged, printed or written to a file
CACHE_DIR = "results/study26/cache"     # gitignored
# Contract roll: the continuous '.v.0' symbol follows the contract with the highest volume; each record carries its own instrument_id and the signal is
# computed per instrument_id, so a roll never mixes two contracts inside one imbalance average or one trade.

# ---- SPENDING GUARD (applied before any download) ---------------------------------------------------------------
MAX_SPEND_USD = 25.0
# Before any download: metadata.get_cost for exactly the request that would be downloaded.  The download is REFUSED if the estimated total exceeds
# min(MAX_SPEND_USD, the owner's remaining free credits).  The remaining free credits are not readable through the API; they must be supplied in the
# environment variable below, and if it is missing the download is refused.  The estimate is reported to the owner first and nothing is downloaded
# without the owner's go-ahead.
FREE_CREDITS_ENV = "DATABENTO_FREE_CREDITS_USD"

# ---- signal (fixed) ---------------------------------------------------------------------------------------------
# At every moment the book state is the last mbp-1 quote update (best bid, best ask, bid_size, ask_size).  Valid state: both sides present (size > 0,
# price > 0) and bid < ask.  imbalance(t) = (bid_size - ask_size) / (bid_size + ask_size) of the state in force at t.  The signal at decision time t is the
# TIME-WEIGHTED average of imbalance over the trailing window (t - IMB_WINDOW_S, t] (each state weighted by how long it was in force in the window); the
# window must be covered by valid states throughout, otherwise the decision is skipped.
IMB_WINDOW_S = 10.0
IMB_THRESHOLD = 0.3                     # trade sign(signal) when |signal| > 0.3; otherwise no trade
# ---- decisions: fixed grid, one position per cell at a time ------------------------------------------------------
GRID_S = 10.0                           # decision times are the multiples of 10 s of UTC epoch time
# A cell (instrument, horizon) is flat or in one position.  At each grid time at which the cell is flat, the signal is evaluated; a trade is opened if |signal| > threshold.
# The next decision is the first grid time at or after the trade's exit.  Quote staleness: a decision, the entry state and the exit state must each have been
# updated no more than MAX_BOOK_AGE_S seconds before they are used, otherwise the decision is skipped (this removes the daily maintenance halt and dead periods).
MAX_BOOK_AGE_S = 60.0
# ---- execution realism (fixed) -----------------------------------------------------------------------------------
DELAY_MS = 500                          # Malaysia-to-market latency: the order acts at decision time + 500 ms
HORIZONS_S = (10, 60, 300)              # three pre-set horizons, all reported, all counted as gates
# Entry: LONG buys at the ASK, SHORT sells at the BID, of the state in force at (t + delay).  Exit at (t + delay + H) in the same way (long sells at the bid, short buys at the ask) of
# the state then in force.  One contract per trade.
# Gross edge per trade (USD) = direction * (mid_exit - mid_entry) * contract_value, mids of the entry and exit states.
# Spread cost per trade (USD) = (half-spread at entry + half-spread at exit) * contract_value, i.e. what crossing the spread at both ends costs.
# Commission per trade (USD) = 2 sides * the per-side commission above (6E 2.50, M6E 1.50).  ASSUMED retail futures commission, not measured.
# Net per trade (USD) = gross - spread cost - commission  (identical to trading at the ask / bid, less commission).
# No slippage beyond the book state, no queue position, no partial fills, no market impact: one contract is assumed fillable at the best level shown.
CONTRACT_SIDES = 2
# ---- sharpe ------------------------------------------------------------------------------------------------------
# Daily net PnL series over every CME trading day in the sample (the sum of the net USD of trades EXITED that day, 0 on days without trades); trading day = the
# UTC calendar day shifted by +6 hours (Globex sessions open 17:00 CT).  Sharpe = mean / std * sqrt(ANN_DAYS); needs >= 20 days.
ANN_DAYS = 252
MIN_TRADES_PER_CELL = 100               # a cell with fewer trades is NOT EVALUABLE: all four gates FAIL

# ---- GATES, per (instrument, horizon) cell -----------------------------------------------------------------------------
GATE_O1 = "mean gross edge per trade (USD) > mean total cost per trade (USD) = spread cost + commission"
GATE_O2_NET_SHARPE = 0.5                # net Sharpe (daily series) > 0.5
GATE_O3_PERCENTILE = 95                 # the cell's net Sharpe must exceed this percentile of the random-entry null
NULL_DRAWS = 1000
NULL_SEED = 26
# O3 null: the SAME trades (same decision times, same entry and exit states, same holds, hence the same spread cost and commission), with the direction drawn
# i.i.d. uniform +-1 per trade; net Sharpe of each of the NULL_DRAWS draws on the same daily series definition.
GATE_O4_N_BLOCKS = 4                    # the sample's CME trading days are cut into 4 consecutive blocks of (as near as possible) equal length; the cell's total net USD must be > 0 in EACH block
GATES = ("O1", "O2", "O3", "O4")
GATES_COUNTED_IN_TALLY = len(GATES) * len(SYMBOLS) * len(HORIZONS_S)    # 24
# ---- CLOSING RULE -----------------------------------------------------------------------------------------------
# KILLED unless at least one of the 6 cells passes BOTH O1 and O3.
GATES_THAT_KILL = ("O1", "O3")
NEAR_MISS_FRAC = 0.10

# ---- REPORT-ONLY (never gates, not counted) ---------------------------------------------------------------------------
# * the same tests with DELAY_MS = 0 (act at decision time), to show how much edge the 500 ms delay removes;
# * the TRADE-SIGN imbalance as an alternative signal: over the same trailing 10 s window, (volume of buyer-initiated trades - volume of seller-initiated trades) /
#   (total traded volume), buyer-initiated = the aggressor hit the ask (mbp-1 side 'A'), seller-initiated = the aggressor hit the bid (side 'B'); the same 0.3 threshold,
#   grid, delay, horizons, costs; skipped when there were no trades in the window;
# * per cell: number of trades, share long, hit rate, mean gross / spread / commission / net per trade, mean spread in ticks, skipped decisions by reason.
ALT_SIGNAL = "trade_sign"
REPORT_DELAY_MS = (0,)

OUT_DIR = "results/study26"

# =============================================================================================

# IMPLEMENTATION (added after the constants were committed in 8942069; the constants block above is frozen)
import json  # noqa: E402

AMENDMENTS: list = [       # dated, post-constants decisions ONLY (outside the frozen block)
    ("2026-12-17", "Correction made before any data was seen (not a rule change): the frozen text above maps the mbp-1 `side` of a trade to 'buyer-initiated = side A'. Databento's "
                   "documentation defines side as the side of the AGGRESSOR ('B' = buy aggressor, 'A' = sell aggressor), so the report-only trade-sign signal will treat side 'B' as "
                   "buyer-initiated and 'A' as seller-initiated, and will check the mapping against the data (buy-aggressor trades should print at or above the prevailing ask) before "
                   "using it. The report-only signal is not a gate."),
    ("2026-12-17", "STUDY CLOSED AS NOT RUN (owner decision).  The licensed CME data (Databento GLBX.MDP3) was not purchased; no cost estimate was requested and nothing was downloaded.  "
                   "The original Dukascopy route is closed: Dukascopy's Terms of Use bar scraper / robot / bot access without prior express written consent, so automated bulk "
                   "tick download is not permitted; a permission request may be sent later.  The 24 gates were never evaluated and are N/A in results/gate_registry.csv (not "
                   "counted).  The code and tests are kept; the analysis engine was never written.  If the study is reopened, the constants block is still the pre-registration."),
]


class SpendRefused(RuntimeError):
    pass


def _client():
    """Databento client from the environment.  The key is never printed, logged, stored or returned."""
    key = os.environ.get(API_KEY_ENV)
    if not key:
        raise SpendRefused(f"{API_KEY_ENV} is not set in the environment")
    import databento as db
    return db.Historical(key)


def scrub(text: str) -> str:
    """Remove the key from any message before it can be shown."""
    key = os.environ.get(API_KEY_ENV, "")
    return text.replace(key, "***") if key else text


def budget_cap(free_credits: float | None = None) -> float:
    """min(MAX_SPEND_USD, the owner's remaining free credits).  The credits come from FREE_CREDITS_ENV; if it is missing the cap is unknown -> refuse."""
    if free_credits is None:
        raw = os.environ.get(FREE_CREDITS_ENV)
        if raw is None or raw.strip() == "":
            raise SpendRefused(f"{FREE_CREDITS_ENV} is not set: the remaining free credits cannot be read through the API, so the spending cap is unknown")
        try:
            free_credits = float(raw)
        except ValueError:
            raise SpendRefused(f"{FREE_CREDITS_ENV} is not a number")
    if free_credits < 0:
        raise SpendRefused("remaining free credits are negative")
    return min(MAX_SPEND_USD, float(free_credits))


def check_budget(total_usd: float, free_credits: float | None = None) -> float:
    """Raises SpendRefused when the estimate exceeds the cap; returns the cap otherwise."""
    cap = budget_cap(free_credits)
    if total_usd is None or total_usd != total_usd:
        raise SpendRefused("the cost estimate is not a number")
    if total_usd > cap:
        raise SpendRefused(f"estimated cost USD {total_usd:.2f} exceeds the cap USD {cap:.2f} = min(USD {MAX_SPEND_USD:g}, remaining free credits)")
    return cap


def request_args(symbol_continuous: str) -> dict:
    return {"dataset": DATASET, "symbols": [symbol_continuous], "schema": SCHEMA, "stype_in": STYPE_IN, "start": DATA_START, "end": DATA_END_EXCLUSIVE}


def estimate(client) -> dict:
    """metadata.get_cost for exactly the requests that would be downloaded (one per symbol).  Downloads nothing."""
    out = {"requests": {}, "total_usd": 0.0}
    for label, sym, _, _ in SYMBOLS:
        a = request_args(sym)
        cost = float(client.metadata.get_cost(**a))
        rec = size = None
        try:
            rec = int(client.metadata.get_record_count(**a))
            size = int(client.metadata.get_billable_size(**a))
        except Exception:                                                     # extra detail only; the cost is what matters
            pass
        out["requests"][label] = {"symbol": sym, "usd": cost, "records": rec, "billable_bytes": size}
        out["total_usd"] += cost
    return out


def download(client, free_credits: float | None = None, approved: bool = False) -> list:
    """Estimate -> guard -> download.  Refuses without the owner's explicit approval, and refuses when the estimate exceeds the cap."""
    est = estimate(client)
    cap = check_budget(est["total_usd"], free_credits)
    if not approved:
        raise SpendRefused(f"estimate USD {est['total_usd']:.2f} (cap USD {cap:.2f}) has to be reported to the owner first; run again with --approved after the owner agrees")
    os.makedirs(os.path.join(REPO, CACHE_DIR), exist_ok=True)
    paths = []
    for label, sym, _, _ in SYMBOLS:
        p = os.path.join(REPO, CACHE_DIR, f"{label}_{SCHEMA}_{DATA_START}_{DATA_END_EXCLUSIVE}.dbn.zst")
        if not os.path.exists(p):
            client.timeseries.get_range(path=p, **request_args(sym))
        paths.append(p)
    return paths


def readme_status(repo: str) -> str:
    return ("Study 26 (top-of-book imbalance screen on CME 6E / M6E futures, `results/study26/NOTE.md`): NOT RUN -- licensed CME data not purchased and Dukascopy's terms "
            "do not permit automated bulk download (permission request may be sent later); 24 gates registered as N/A, never evaluated")


def main() -> None:
    stage = sys.argv[1] if len(sys.argv) > 1 else "estimate"
    os.makedirs(os.path.join(REPO, OUT_DIR), exist_ok=True)
    try:
        client = _client()
        if stage == "estimate":
            est = estimate(client)
            json.dump(est, open(os.path.join(REPO, OUT_DIR, "cost_estimate.json"), "w", encoding="utf-8"), indent=1)
            print(json.dumps(est, indent=1))
            try:
                print(f"cap = USD {budget_cap():.2f}; total USD {est['total_usd']:.2f}; {'WITHIN' if est['total_usd'] <= budget_cap() else 'OVER'} the cap")
            except SpendRefused as e:
                print(f"cap unknown: {e}")
        elif stage == "download":
            print(download(client, approved="--approved" in sys.argv))
        else:
            print("stages: estimate | download [--approved]")
    except SpendRefused as e:
        print(f"REFUSED: {scrub(str(e))}")
        raise SystemExit(2)
    except Exception as e:                                                     # never let a client error echo the key
        print(f"ERROR: {scrub(type(e).__name__ + ': ' + str(e))}")
        raise SystemExit(1)


if __name__ == "__main__":
    main()

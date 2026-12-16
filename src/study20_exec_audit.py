#!/usr/bin/env python3
"""
study20_exec_audit.py -- Study 20: execution audit on a DEMO account (measurement only; one registered gate, G1).

Question: our backtests assume a market order filled at the H1 bar open, charged the Study 13a median
round-trip cost.  What does trading at that moment actually cost?  Random-direction minimum-lot market orders are
opened at H1 bar opens (random subset of bars, fixed probability) and closed by a market order after 4 H1 bars.
The direction is random, so P&L is irrelevant; only costs are measured.  Not a profit test.

MUST RUN ON THE ORIGINAL COMPUTER, logged into the Study 13a broker's DEMO account (not MetaQuotes-Demo, not the
FundingPips account).  The guard aborts unless trade_mode == DEMO, the server equals EXPECTED_SERVER and the account is a
hedging account.  There is no flag, argument or environment variable that bypasses it.

Usage (run it yourself on the original computer; tests never touch a broker):
  python src/study20_exec_audit.py --check_only     # connect, guards, symbol info; no orders
  python src/study20_exec_audit.py                  # the study (append-only CSVs, resumable after a restart)
  python src/study20_exec_audit.py --report         # regenerate results/study20/FINDINGS.md from the CSVs (any computer)
"""
# ======================================================================================================
# PRE-COMMITTED CONSTANTS AND GATES
# Written 2026-12-16 before any data existed.  Never adjusted afterwards.  The ONLY line that may change after the
# gates commit is EXPECTED_SERVER, filled in on the original computer in its own commit before any data is collected
# (the freeze test ignores that one value; a separate test fails while it is still the placeholder).
# ======================================================================================================

STUDY_ID = "Study 20"
INSTRUMENTS = ("EURUSD", "USDJPY", "GBPUSD", "AUDUSD")
N_INSTRUMENTS = 4

# ---- guard ---------------------------------------------------------------------------------------------
# The Study 13a broker's demo server, exactly as account_info().server reports it.  Compared for EQUALITY.  While it is
# the placeholder the guard refuses to run.  The account login is deliberately NOT pinned or logged (public repo).
SERVER_PLACEHOLDER = "SET-ME-ON-ORIGINAL-COMPUTER"
EXPECTED_SERVER = "SET-ME-ON-ORIGINAL-COMPUTER"
REQUIRE_HEDGING_ACCOUNT = True      # a netting account would merge our overlapping random positions
MAGIC = 20261216                    # identifies this study's orders and positions

# ---- order schedule ------------------------------------------------------------------------------------
# At each H1 bar open, for each instrument, an order is sent with probability ORDER_PROB; the direction is a fair coin.
# Both draws come from random.Random(f"{RNG_SEED}|{symbol}|{bar_open_utc_iso}"), so a restart never re-draws or
# duplicates a decision.  The instruments' send order within one bar is a seeded shuffle (no instrument is
# systematically last).  Rationale for 0.5: about 22 eligible bars per day => 300 round trips per instrument in
# roughly six weeks, with at most ~2 positions open per instrument on average.
ORDER_PROB = 0.5
RNG_SEED = 20
HOLD_BARS = 4                       # exit = market order at the open of the bar 4 H1 bars after the entry bar
BAR_SECONDS = 3600
VOLUME_RULE = "symbol_info.volume_min"   # minimum lot only
MAX_OPEN_PER_INSTRUMENT = 4
# Sessions are the Study 13a server-time buckets (broker_cost_audit.SESSIONS / _assign_session): Rollover 23:30-00:29,
# Asian 00:30-07:59, London 08:00-12:59, Overlap 13:00-16:59, NY 17:00-19:59, Thin 20:00-23:29.  Our backtests trade
# every H1 bar; the Study 13a costs they use exclude the rollover.  Entries are therefore allowed in every session except
# Rollover (the bar opening at 00:00 server time is a Rollover bar).  Exits are always sent at the due bar open, even in
# Rollover (the backtests would exit there too); the report states the number of round trips whose exit fell in Rollover.
ENTRY_SESSIONS = ("Asian", "London", "Overlap", "NY", "Thin")
# No entry on a Friday bar opening at or after this server hour: its exit bar would fall after the weekend close.
NO_ENTRY_FRIDAY_FROM_SERVER_HOUR = 20

# ---- execution parameters -------------------------------------------------------------------------------
BAR_OPEN_WAIT_S = 3.0               # max wait for the new H1 bar to exist in MT5 after its open time
MAX_ENTRY_DELAY_S = 5.0             # an entry later than this after the bar open is NOT sent (logged as 'late')
MAX_EXIT_DELAY_S = 10.0             # a round trip whose exit is sent later than this after its due time is not valid_for_gate
MAX_TICK_AGE_S = 5.0                # stale tick at send => no order (logged)
MIN_DEVIATION_POINTS = 10
DEVIATION_SPREAD_MULT = 3           # deviation = max(MIN, mult * spread in points): wide on purpose, we MEASURE slippage
EXIT_RETRY_S = 5.0                  # a failed exit is retried at this interval until it fills (unbounded exposure otherwise)

# ---- sample size -----------------------------------------------------------------------------------------
# Stop at 300 valid round trips per instrument.  New entries for an instrument stop when (valid completed + open) >= 300;
# an instrument whose valid count is still below 300 after its open positions close resumes entering.  No verdict of any
# kind (pass or fail) for an instrument below this many valid round trips: the report prints INSUFFICIENT SAMPLE.
MIN_ROUND_TRIPS = 300

# ---- the measured cost (definition) ----------------------------------------------------------------------
# bar_open = Open of the H1 bar being entered or exited, read from MT5 (copy_rates_from_pos, forming bar; MT5 bars are
# Bid-based), i.e. the price our backtests assume.  For a buy side=+1, for a sell side=-1.
#   slip_vs_bar_open_pips = side * (fill_price - bar_open) / pip_size   (positive = worse for us)
#   slip_vs_quote_pips    = side * (fill_price - quoted price at send) / pip_size, quoted price = ask for a buy, bid for a sell
#   commission_pips       = commission summed over EVERY deal of the position_id (Bug #23), account currency -> pips with the
#                           symbol tick_value / tick_size at the entry fill
#   all_in_cost_pips (per round trip) = entry slip_vs_bar_open + exit slip_vs_bar_open + commission_pips
# Swap is logged per round trip and REPORTED SEPARATELY (the Study 13a figures exclude financing, which the backtests model
# separately); all_in_plus_swap is shown for information only.  A pip is PIP_POINTS broker points (1 pip = 10 points).
PIP_POINTS = 10
# The Study 13a median round-trip costs used in every backtest, in broker points (results/broker_costs/FINDINGS.md; the same
# values as study17_candlestick.RT_COST_POINTS, asserted in tests).
ASSUMED_RT_POINTS = {"EURUSD": 6.00, "USDJPY": 9.29, "GBPUSD": 6.87, "AUDUSD": 6.72}
REPORT_PERCENTILE = 90

# ---- G1 (the one registered gate) -----------------------------------------------------------------------------
# For each instrument: realized = median of all_in_cost_pips over its valid round trips; assumed = ASSUMED_RT_POINTS / PIP_POINTS.
# The instrument passes iff |realized / assumed - 1| <= GATE_G1_REL_TOL (inclusive; two-sided: cheaper than assumed by more than
# 20% fails the "within 20%" statement as well).  G1 passes iff ALL FOUR instruments pass.  If any instrument has fewer than
# MIN_ROUND_TRIPS valid round trips: INSUFFICIENT SAMPLE (no verdict).  p90, the by-session split and the components are
# descriptive only.  There is no closing rule: this is an audit, not a screen.
GATE_G1_REL_TOL = 0.20
GATES = ("G1",)
GATES_COUNTED_IN_TALLY = len(GATES)
INSUFFICIENT_SAMPLE = "INSUFFICIENT SAMPLE"

# ---- what the report must say -----------------------------------------------------------------------------------
DEMO_LOWER_BOUND_STATEMENT = ("Demo fills are a LOWER BOUND on live trading costs: a demo account is filled by the broker's own "
                              "simulation (no real market impact, no rejections or requotes under load, typically no last-look "
                              "or news-time liquidity withdrawal), so live slippage, spreads in stress and partial fills can only "
                              "be equal or worse.")
# Published verdicts that rest on the Study 13a costs (sources: README, results/*/FINDINGS.md).  If the realized median cost
# of an instrument EXCEEDS the assumed one, these verdicts are STRENGTHENED (their cost was understated); if it is lower they
# are weakened but not overturned by this audit.  Listed per instrument in the auto-generated FINDINGS.
VERDICT_DEPENDENCIES = {
    "H1 directional path (Study 2 / Exp 2b / Study 13b): CLOSED; break-even below the measured cost": ("EURUSD", "USDJPY"),
    "Study 17 candlestick patterns: KILLED (S1, S2, S3, S4 fail)": ("EURUSD", "USDJPY", "GBPUSD", "AUDUSD"),
    "Study 18 raw-price 1D CNN: KILLED (S1, S2, S3, S4 fail)": ("EURUSD", "USDJPY", "GBPUSD", "AUDUSD"),
}
OUT_DIR = "results/study20"
# ======================================================================================================

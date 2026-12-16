import os as _os
import sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
import live_guard  # noqa: E402
live_guard.require_flag(__file__)   # refuses to run without --i-understand-this-trades (before the trading stack is imported or MT5 is touched)
import MetaTrader5 as mt5
import pandas as pd
import numpy as np
import math
import pywt
from tsfracdiff import FractionalDifferentiator
import ta
from sb3_contrib import RecurrentPPO
import time
import sys
from datetime import datetime

# --- CONFIGURATION ---
TICKERS = ['EURUSD', 'GBPUSD', 'XAUUSD', 'USDCAD', 'USDJPY', 'AUDUSD', 'NZDUSD']
VERSION = "20260308_2132"
BROKER_SUFFIX = ""
MAGIC_NUMBER = 999000

# Replaced LOT_SIZE with RISK_PERCENT (0.01 = 1% risk per trade)
RISK_PERCENT = 0.01
WINDOW_SIZE = 72

OBSERVATION_FEATURES = [
    'FracDiff_Z', 'H1_Norm_Ret_1', 'H1_Norm_Ret_4', 'H1_Norm_Ret_12',
    'Vol_Regime', 'H1_Autocorr', 'H1_ZScore_50',
    'Hour_Sin', 'Hour_Cos', 'Day_Sin', 'Day_Cos',
    'RSI_Velocity', 'ATR_Relative'
]

print(f"--- 🚀 AI Fleet Paper Trader (v{VERSION}) ---")

# 1. Initialize MT5
if not mt5.initialize():
    print("MT5 initialize() failed. Error code =", mt5.last_error())
    sys.exit()
live_guard.startup_guard(mt5, __file__)   # prints account type + server; a non-demo account needs the stacking audit (these older traders fail it)
print(f"Connected to Account: {mt5.account_info().login}")

# 2. Load RL Models
print("Loading RecurrentPPO Models...")
models = {}
for ticker in TICKERS:
    try:
        models[ticker] = RecurrentPPO.load(f"models/pro_lstm_{ticker}_{VERSION}_final.zip")
        print(f"  Loaded {ticker}")
    except Exception as e:
        print(f"  [ERROR] Could not load {ticker}: {e}")


# --- DATA PREPROCESSING PIPELINE ---
def wavelet_denoise(data, wavelet='db4', level=1):
    coeffs = pywt.wavedec(data, wavelet, mode="per")
    sigma = (1 / 0.6745) * np.median(np.abs(coeffs[-1] - np.median(coeffs[-1])))
    uthresh = sigma * np.sqrt(2 * np.log(len(data)))
    coeffs[1:] = [pywt.threshold(c, value=uthresh, mode='soft') for c in coeffs[1:]]
    return pywt.waverec(coeffs, wavelet, mode="per")[:len(data)]


def fast_frac_diff(series, d=0.4, window=100):
    """Fixed-weight Fractional Differencing to mimic training data shape exactly."""
    weights = [1.]
    for k in range(1, window):
        weights.append(-weights[-1] / k * (d - k + 1))
    weights = np.array(weights[::-1])

    # Apply convolution over the rolling window
    return series.rolling(window).apply(lambda x: np.dot(x, weights), raw=True)


def get_live_observation(ticker):
    """Fetches MT5 data, cleans it, and builds the 72-hour matrix for the LSTM"""
    symbol = f"{ticker}{BROKER_SUFFIX}"
    # INCREASED to 300 bars for safe rolling window buffers
    rates = mt5.copy_rates_from_pos(symbol, mt5.TIMEFRAME_H1, 0, 300)
    if rates is None or len(rates) < 300: return None, None, None

    df = pd.DataFrame(rates)
    df['time'] = pd.to_datetime(df['time'], unit='s')

    # 1. Clean the Alpha
    df['Close_Clean'] = wavelet_denoise(df['close'].values)

    # REPLACED tsfracdiff with our fixed math function
    df['FracDiff_Close'] = fast_frac_diff(df['Close_Clean'], d=0.4, window=100)

    df['FracDiff_Z'] = (df['FracDiff_Close'] - df['FracDiff_Close'].rolling(100).mean()) / (
                df['FracDiff_Close'].rolling(100).std() + 1e-8)

    # 2. Build Momentum & Volatility Features
    df['H1_ATR'] = ta.volatility.average_true_range(df['high'], df['low'], df['close'], window=14)
    df['H1_Norm_Ret_1'] = df['close'].diff(1) / df['H1_ATR']
    df['H1_Norm_Ret_4'] = df['close'].diff(4) / df['H1_ATR']
    df['H1_Norm_Ret_12'] = df['close'].diff(12) / df['H1_ATR']
    df['H1_Autocorr'] = df['close'].pct_change().rolling(10).apply(lambda x: x.autocorr(), raw=False)
    df['H1_ZScore_50'] = (df['close'] - df['close'].rolling(50).mean()) / df['close'].rolling(50).std()

    df['Vol_Regime'] = df['H1_ATR'] / df['H1_ATR'].rolling(50).mean()
    df['RSI'] = ta.momentum.rsi(df['close'], window=14)
    df['RSI_Velocity'] = df['RSI'].diff(3)
    df['ATR_Relative'] = df['H1_ATR'] / df['close']

    # Time features based on MT5 server time
    df['Hour_Sin'] = np.sin(2 * np.pi * df['time'].dt.hour / 24)
    df['Hour_Cos'] = np.cos(2 * np.pi * df['time'].dt.hour / 24)
    df['Day_Sin'] = np.sin(2 * np.pi * df['time'].dt.dayofweek / 7)
    df['Day_Cos'] = np.cos(2 * np.pi * df['time'].dt.dayofweek / 7)

    df.bfill(inplace=True)

    # 3. Get Current Position & PnL
    positions = mt5.positions_get(symbol=symbol)
    current_position = 0
    unrealized_pnl = 0.0

    if positions:
        pos = positions[0]
        current_position = 1 if pos.type == mt5.ORDER_TYPE_BUY else -1
        # Calculate PnL percentage exactly like the training env
        unrealized_pnl = ((df['close'].iloc[-1] - pos.price_open) / pos.price_open) * current_position * 100.0

    # 4. Construct the 72-Hour Matrix
    obs_df = df[OBSERVATION_FEATURES].iloc[-WINDOW_SIZE:].values
    agent_state = np.array([[current_position, unrealized_pnl]] * WINDOW_SIZE)
    obs_matrix = np.hstack((obs_df, agent_state))

    # Reshape for SB3: (batch_size=1, window_size=72, features=15)
    obs = np.clip(np.nan_to_num(obs_matrix), -5, 5).astype(np.float32)
    obs = np.expand_dims(obs, axis=0)

    current_atr = df['H1_ATR'].iloc[-1]  # <--- Grab the live ATR

    # Update the return statement to include current_atr
    return obs, current_position, symbol, current_atr


# --- MT5 EXECUTION ---
def close_all_positions(symbol):
    positions = mt5.positions_get(symbol=symbol)
    if not positions: return

    for pos in positions:
        tick = mt5.symbol_info_tick(symbol)
        request = {
            "action": mt5.TRADE_ACTION_DEAL,
            "position": pos.ticket,
            "symbol": symbol,
            "volume": pos.volume,
            "type": mt5.ORDER_TYPE_SELL if pos.type == mt5.ORDER_TYPE_BUY else mt5.ORDER_TYPE_BUY,
            "price": tick.bid if pos.type == mt5.ORDER_TYPE_BUY else tick.ask,
            "deviation": 20,
            "magic": MAGIC_NUMBER,
            "comment": "AI Bot Flip/Close",
            "type_time": mt5.ORDER_TIME_GTC,
            "type_filling": mt5.ORDER_FILLING_FOK,  # <--- CHANGE THIS TO FOK
        }
        mt5.order_send(request)


def calculate_lot_size(symbol, sl_dist_price):
    """Calculates exact lot size using MT5's native server-side profit calculator"""
    account = mt5.account_info()
    symbol_info = mt5.symbol_info(symbol)
    tick = mt5.symbol_info_tick(symbol)

    if account is None or symbol_info is None or tick is None:
        return 0.01

    risk_amount = account.balance * RISK_PERCENT

    # Set up a "Simulated" 1.0 Lot Trade to test the math
    price_open = tick.ask
    price_sl = price_open - sl_dist_price

    # mt5.order_calc_profit returns the EXACT dollar amount 1.0 lot will lose
    loss_per_one_lot = mt5.order_calc_profit(mt5.ORDER_TYPE_BUY, symbol, 1.0, price_open, price_sl)

    # Failsafe if the broker's server fails to respond
    if loss_per_one_lot is None or loss_per_one_lot == 0:
        print(f"  [WARNING] MT5 Profit Calculator failed for {symbol}. Using minimum lots.")
        return symbol_info.volume_min

    # The loss comes back as a negative number, so we convert it to positive
    loss_per_one_lot = abs(loss_per_one_lot)

    # Divide our total allowed risk ($1,000) by the true cost of 1.0 lot hitting the SL
    lots = risk_amount / loss_per_one_lot

    # Round down to the broker's allowed step (e.g., 0.01) to stay safe
    step = symbol_info.volume_step
    lots = math.floor(lots / step) * step

    # Strictly enforce broker limits so orders don't get rejected
    lots = max(lots, symbol_info.volume_min)
    lots = min(lots, symbol_info.volume_max)

    return float(f"{lots:.2f}")


def execute_trade(symbol, action_target, atr):
    target_pos = {0: 0, 1: 1, 2: -1}[action_target]

    close_all_positions(symbol)

    if target_pos != 0:
        symbol_info = mt5.symbol_info(symbol)
        tick = mt5.symbol_info_tick(symbol)

        order_type = mt5.ORDER_TYPE_BUY if target_pos == 1 else mt5.ORDER_TYPE_SELL
        price = tick.ask if target_pos == 1 else tick.bid

        # --- CATASTROPHE SAFETY NET (5x ATR) ---
        # The AI will usually close the trade long before this is hit.
        sl_dist = atr * 5.0
        tp_dist = atr * 10.0

        sl_raw = price - sl_dist if target_pos == 1 else price + sl_dist
        tp_raw = price + tp_dist if target_pos == 1 else price - tp_dist

        sl = float(round(sl_raw, symbol_info.digits))
        tp = float(round(tp_raw, symbol_info.digits))

        volume = calculate_lot_size(symbol, sl_dist)

        request = {
            "action": mt5.TRADE_ACTION_DEAL,
            "symbol": symbol,
            "volume": volume,  # <--- CHANGE THIS FROM LOT_SIZE TO volume
            "type": order_type,
            "price": price,
            "sl": sl,
            "tp": tp,
            "deviation": 20,
            "magic": MAGIC_NUMBER,
            "comment": "AI Bot Entry",
            "type_time": mt5.ORDER_TIME_GTC,
            "type_filling": mt5.ORDER_FILLING_FOK,
        }

        res = mt5.order_send(request)
        if res and res.retcode == mt5.TRADE_RETCODE_DONE:
            print(f"  ✅ Executed: {'LONG' if target_pos == 1 else 'SHORT'} on {symbol} (SL: {sl}, TP: {tp})")
        else:
            err = res.comment if res else "No Response"
            print(f"  ❌ Failed: {err}")


# --- MAIN LOOP ---
def run_fleet():
    print(f"\n--- Scanning Market: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} ---")

    for ticker in TICKERS:
        if ticker not in models: continue

        obs, current_pos, symbol, atr = get_live_observation(ticker)
        if obs is None: continue

        # Get Action from the LSTM Brain
        action, _ = models[ticker].predict(obs, deterministic=True)
        action = action.item()

        target_pos = {0: 0, 1: 1, 2: -1}[action]
        action_name = {0: "FLAT", 1: "LONG", 2: "SHORT"}[action]

        # If the bot wants to change its position, execute!
        if target_pos != current_pos:
            print(f"⚡ {ticker} Action Required: Current=({current_pos}) -> Target=({action_name})")
            # Update this line to pass the ATR to the execution function:
            execute_trade(symbol, action, atr)
        else:
            print(f"  {ticker}: Holding current state ({action_name})")


if __name__ == "__main__":
    # RL was trained on H1 data, so checking every 60 minutes on the hour is optimal
    # For testing, you can run it manually to see if it executes.
    while True:
        run_fleet()
        # Sleep for 1 hour (3600 seconds)
        print("Sleeping until next hourly candle...")
        time.sleep(3600)
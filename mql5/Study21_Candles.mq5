//+------------------------------------------------------------------+
//| Study21_Candles.mq5                                              |
//| Study 21: MQL5 port of Study 17's EXACT rules, for the engine    |
//| cross-check (src/study21_engine_xcheck.py).  No rule is changed. |
//|                                                                  |
//| Rules (see src/study17_candlestick.py, constants block):         |
//|  * H1 patterns on the COMPLETED bar t (shift 1), prev = shift 2, |
//|    mother = shift 3, all bars used must be exactly 3600 s apart: |
//|      bull/bear engulfing, pin bar (wick >= 2/3 of range),        |
//|      inside-bar breakout (close beyond the mother range).        |
//|  * D1 filter: last COMPLETED D1 close vs the SMA of the last 50  |
//|    completed D1 closes (equal -> no trade).                      |
//|  * Entry at the open of the bar after t (market order at the     |
//|    first tick of that bar; the entry bar must be exactly 1 h     |
//|    after bar t).  Exit at the close of the 4th bar held: the EA  |
//|    closes at the first tick at/after the open of bar t+5.        |
//|  * Bars t+1..t+4 must be consecutive, else "no trade": the row   |
//|    is written with void_reason=gap and is excluded by the        |
//|    comparator.  Signals stack (hedging account); no stop/target. |
//+------------------------------------------------------------------+
#property strict
#property version   "1.00"
#include <Trade\Trade.mqh>

input double InpLot         = 0.01;     // fixed lot; P&L in money is irrelevant
input long   InpMagic       = 21001;    // must equal EA_MAGIC in study21_engine_xcheck.py
input int    InpHoldBars    = 4;        // HOLD_BARS (Study 17)
input int    InpSmaPeriod   = 50;       // D1_SMA_PERIOD (Study 17)
input double InpPinWickFrac = 0.6666666666666666; // PIN_WICK_FRAC = 2/3 (Study 17), double of 2.0/3.0
input int    InpPipPoints   = 10;       // PIP_POINTS (Study 17): 1 pip = 10 broker points

#define BAR_SEC 3600

struct Rec
  {
   string   pattern;
   int      dir;
   datetime sig_time;     // bar t
   datetime entry_time;   // bar t+1 (open)
   double   d1_close;
   double   d1_sma;
   int      trend;
   bool     filtered;
   double   entry_bar_open;
   double   entry_fill;
   double   spread_entry_pts;
   ulong    ticket;
   bool     opened;
  };

Rec     g_recs[];
CTrade  g_trade;
int     g_file = INVALID_HANDLE;
datetime g_last_bar = 0;

string Ts(const datetime t) { return TimeToString(t, TIME_DATE | TIME_MINUTES | TIME_SECONDS); }
string Px(const double x)   { return DoubleToString(x, 8); }

bool BarExact(const datetime t) { return iBarShift(_Symbol, PERIOD_H1, t, true) >= 0; }

int OnInit()
  {
   g_trade.SetExpertMagicNumber(InpMagic);
   g_trade.SetDeviationInPoints(1000);   // fills are logged; never reject for price movement
   string fn = "Study21_" + _Symbol + ".csv";
   g_file = FileOpen(fn, FILE_WRITE | FILE_CSV | FILE_ANSI | FILE_COMMON, ',');
   if(g_file == INVALID_HANDLE) { Print("cannot open ", fn); return INIT_FAILED; }
   FileWrite(g_file, "symbol", "pattern", "direction", "signal_time", "d1_close", "d1_sma", "trend", "filtered", "entry_time",
             "entry_bar_open", "entry_fill", "spread_entry_pts", "exit_bar_time", "exit_bar_close", "exit_time", "exit_fill",
             "spread_exit_pts", "void_reason");
   FileFlush(g_file);
   return INIT_SUCCEEDED;
  }

void OnDeinit(const int reason)
  {
   if(g_file != INVALID_HANDLE) { FileFlush(g_file); FileClose(g_file); }
  }

//--- add a signal found at completed bar t (entry bar = shift 0) and open the trade when the D1 filter allows it
void AddSignal(const string pattern, const int dir, const double d1c, const double sma, const int trend)
  {
   Rec r;
   r.pattern = pattern; r.dir = dir; r.sig_time = iTime(_Symbol, PERIOD_H1, 1); r.entry_time = iTime(_Symbol, PERIOD_H1, 0);
   r.d1_close = d1c; r.d1_sma = sma; r.trend = trend; r.filtered = (trend * dir > 0);
   r.entry_bar_open = iOpen(_Symbol, PERIOD_H1, 0); r.entry_fill = 0; r.spread_entry_pts = 0; r.ticket = 0; r.opened = false;
   if(r.filtered)
     {
      double bid = SymbolInfoDouble(_Symbol, SYMBOL_BID), ask = SymbolInfoDouble(_Symbol, SYMBOL_ASK);
      bool ok = (dir > 0) ? g_trade.Buy(InpLot, _Symbol, 0, 0, 0, "S21") : g_trade.Sell(InpLot, _Symbol, 0, 0, 0, "S21");
      if(ok && g_trade.ResultRetcode() == TRADE_RETCODE_DONE)
        {
         ulong deal = g_trade.ResultDeal();
         if(HistoryDealSelect(deal))
           {
            r.ticket = (ulong)HistoryDealGetInteger(deal, DEAL_POSITION_ID);
            r.entry_fill = HistoryDealGetDouble(deal, DEAL_PRICE);
           }
         r.spread_entry_pts = (ask - bid) / _Point;
         r.opened = (r.ticket != 0);
        }
     }
   int n = ArraySize(g_recs);
   ArrayResize(g_recs, n + 1);
   g_recs[n] = r;
  }

//--- detect the three patterns on completed bar t (shift 1) and register each signal
void DetectSignals()
  {
   datetime t0 = iTime(_Symbol, PERIOD_H1, 0), t1 = iTime(_Symbol, PERIOD_H1, 1);
   if(t0 - t1 != BAR_SEC) return;                       // entry bar must be exactly one bar after bar t
   double O = iOpen(_Symbol, PERIOD_H1, 1), H = iHigh(_Symbol, PERIOD_H1, 1), L = iLow(_Symbol, PERIOD_H1, 1), C = iClose(_Symbol, PERIOD_H1, 1);
   double rng = H - L;
   bool good = (rng > 0);
   if(!good) { /* Study 17: bars with range <= 0 never form a pattern */ }
   // D1 trend filter at the entry time (bar 0 open): last COMPLETED D1 bar = the one before the D1 bar containing it
   int d1 = iBarShift(_Symbol, PERIOD_D1, t0, false);
   if(d1 < 0 || Bars(_Symbol, PERIOD_D1) < d1 + 1 + InpSmaPeriod) return;
   double d1c = iClose(_Symbol, PERIOD_D1, d1 + 1), sum = 0;
   for(int k = 1; k <= InpSmaPeriod; k++) sum += iClose(_Symbol, PERIOD_D1, d1 + k);
   double sma = sum / InpSmaPeriod;
   int trend = (d1c > sma) ? 1 : ((d1c < sma) ? -1 : 0);

   double Op = iOpen(_Symbol, PERIOD_H1, 2), Cp = iClose(_Symbol, PERIOD_H1, 2), Hp = iHigh(_Symbol, PERIOD_H1, 2), Lp = iLow(_Symbol, PERIOD_H1, 2);
   datetime t2 = iTime(_Symbol, PERIOD_H1, 2), t3 = iTime(_Symbol, PERIOD_H1, 3);
   bool goodp = ((Hp - Lp) > 0);
   // engulfing (bars t-1, t consecutive, both with a range)
   if(good && goodp && (t1 - t2 == BAR_SEC))
     {
      if(Cp < Op && C > O && O <= Cp && C >= Op) AddSignal("engulfing", +1, d1c, sma, trend);
      if(Cp > Op && C < O && O >= Cp && C <= Op) AddSignal("engulfing", -1, d1c, sma, trend);
     }
   // pin bar
   if(good)
     {
      double lower = MathMin(O, C) - L, upper = H - MathMax(O, C);
      bool bull = (lower >= InpPinWickFrac * rng), bear = (upper >= InpPinWickFrac * rng);
      if(bull && !bear) AddSignal("pin_bar", +1, d1c, sma, trend);
      if(bear && !bull) AddSignal("pin_bar", -1, d1c, sma, trend);
     }
   // inside-bar breakout: bar t-1 strictly inside the mother bar t-2; bar t closes beyond the mother range
   double Hm = iHigh(_Symbol, PERIOD_H1, 3), Lm = iLow(_Symbol, PERIOD_H1, 3);
   bool goodm = ((Hm - Lm) > 0);
   if(good && goodp && goodm && (t1 - t2 == BAR_SEC) && (t2 - t3 == BAR_SEC) && Hp < Hm && Lp > Lm)
     {
      if(C > Hm) AddSignal("inside_bar", +1, d1c, sma, trend);
      if(C < Lm) AddSignal("inside_bar", -1, d1c, sma, trend);
     }
  }

//--- close and log every record whose exit is due: bar 0 is at or after entry_time + HoldBars bars
void ProcessExits()
  {
   datetime now_bar = iTime(_Symbol, PERIOD_H1, 0);
   for(int i = ArraySize(g_recs) - 1; i >= 0; i--)
     {
      Rec r = g_recs[i];
      datetime due = r.entry_time + (datetime)(InpHoldBars * BAR_SEC);
      if(now_bar < due) continue;
      // bars t+1 .. t+HoldBars (entry .. entry+3h) must all exist (consecutive); t itself exists by construction
      bool gap = false;
      for(int k = 0; k < InpHoldBars; k++)
         if(!BarExact(r.entry_time + (datetime)(k * BAR_SEC))) { gap = true; break; }
      double exit_fill = 0, spread_exit = 0, exit_bar_close = 0;
      datetime exit_bar_time = r.entry_time + (datetime)((InpHoldBars - 1) * BAR_SEC);
      if(!gap)
        {
         int sh = iBarShift(_Symbol, PERIOD_H1, exit_bar_time, true);
         exit_bar_close = iClose(_Symbol, PERIOD_H1, sh);
        }
      datetime exit_time = TimeCurrent();
      if(r.opened)
        {
         double bid = SymbolInfoDouble(_Symbol, SYMBOL_BID), ask = SymbolInfoDouble(_Symbol, SYMBOL_ASK);
         if(g_trade.PositionClose(r.ticket) && g_trade.ResultRetcode() == TRADE_RETCODE_DONE)
           {
            ulong deal = g_trade.ResultDeal();
            if(HistoryDealSelect(deal)) { exit_fill = HistoryDealGetDouble(deal, DEAL_PRICE); exit_time = (datetime)HistoryDealGetInteger(deal, DEAL_TIME); }
            spread_exit = (ask - bid) / _Point;
           }
        }
      string reason = gap ? "gap" : ((r.filtered && !r.opened) ? "not_opened" : ((r.filtered && exit_fill == 0) ? "not_closed" : ""));
      FileWrite(g_file, _Symbol, r.pattern, r.dir, Ts(r.sig_time), Px(r.d1_close), Px(r.d1_sma), r.trend, (int)r.filtered, Ts(r.entry_time),
                Px(r.entry_bar_open), Px(r.entry_fill), DoubleToString(r.spread_entry_pts, 1), Ts(exit_bar_time), Px(exit_bar_close),
                Ts(exit_time), Px(exit_fill), DoubleToString(spread_exit, 1), reason);
      FileFlush(g_file);
      // remove record i
      int n = ArraySize(g_recs);
      for(int j = i; j < n - 1; j++) g_recs[j] = g_recs[j + 1];
      ArrayResize(g_recs, n - 1);
     }
  }

void OnTick()
  {
   datetime t0 = iTime(_Symbol, PERIOD_H1, 0);
   if(t0 == g_last_bar) return;             // act once, at the first tick of each new H1 bar
   g_last_bar = t0;
   ProcessExits();                          // exits first (a bar that is an exit for old trades is also an entry bar for new signals)
   DetectSignals();
  }
//+------------------------------------------------------------------+

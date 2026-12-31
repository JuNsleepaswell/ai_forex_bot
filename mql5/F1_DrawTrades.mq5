//+------------------------------------------------------------------+
//| F1_DrawTrades.mq5                                                |
//| READ-ONLY chart helper for the forward-test F1 strategies.       |
//| Reads a trades CSV (written by src/trade_inspection.py f1-*) and |
//| draws, on the chart it is run on, the trades of THAT chart's     |
//| symbol: entry arrow (up = long, down = short), exit marker, a    |
//| line entry -> exit, and dashed SL (red) / TP (green) lines where |
//| the strategy has them (S1).  Winning trades are green, losing    |
//| trades red (net result after cost).                              |
//|                                                                  |
//| It places NO orders, reads no account data and changes nothing   |
//| but chart objects whose names start with "F1T_".  Run it again   |
//| to redraw; run it with InpDeleteOnly = true to remove the       |
//| drawings.                                                        |
//|                                                                  |
//| CSV (comma separated, first row = header; extra columns allowed):|
//|   time,symbol,direction,entry,sl,tp,exit,exit_time,strategy,id,  |
//|   net_pips,reason                                                |
//|  * time / exit_time: BROKER SERVER time, "YYYY.MM.DD HH:MM"      |
//|  * direction: long | short   (buy / sell / 1 / -1 also accepted) |
//|  * sl / tp: price, 0 = none (S2 and S3 have no stop or target)   |
//|  * net_pips: net result after cost, > 0 = win                    |
//|                                                                  |
//| INSTALL: copy this file to <terminal data folder>\MQL5\Scripts\  |
//| (MT5: File > Open Data Folder), press F7 in MetaEditor to        |
//| compile.  Copy the CSV (results/inspection/f1_all_mt5.csv, or    |
//| f1_s1_mt5.csv / f1_s2_mt5.csv / f1_s3_mt5.csv) to the COMMON     |
//| folder: %APPDATA%\MetaQuotes\Terminal\Common\Files\             |
//| RUN: open a chart of the symbol (D1 for S1 and S3, H1 for S2),   |
//| drag the script from Navigator > Scripts onto it, set the file   |
//| name in the Inputs tab, OK.                                      |
//+------------------------------------------------------------------+
#property strict
#property version   "1.00"
#property script_show_inputs

input string InpFile       = "F1_trades_all.csv"; // CSV file in the terminal's COMMON\Files folder
input string InpStrategy   = "";                  // "" = all strategies, or S1 / S2 / S3 (matches the strategy column)
input bool   InpDrawLines  = true;                // draw the SL / TP lines
input bool   InpDeleteOnly = false;               // only delete the drawings made by this script
input long   InpGoToId     = 0;                   // trade id (id column) to scroll the chart to; 0 = do not scroll
input color  InpWinColor   = clrSeaGreen;         // winning trades
input color  InpLossColor  = clrCrimson;          // losing trades
input color  InpSLColor    = clrRed;              // stop-loss line
input color  InpTPColor    = clrGreen;            // take-profit line

#define PREFIX "F1T_"

//+------------------------------------------------------------------+
int ColumnIndex(const string &names[], const string want)
  {
   for(int i = 0; i < ArraySize(names); i++)
      if(names[i] == want)
         return i;
   return -1;
  }

//+------------------------------------------------------------------+
string Field(const string &row[], const int idx)
  {
   if(idx < 0 || idx >= ArraySize(row))
      return "";
   return row[idx];
  }

//+------------------------------------------------------------------+
bool IsLong(string d)
  {
   StringToLower(d);
   return (d == "long" || d == "buy" || d == "1" || d == "+1");
  }

//+------------------------------------------------------------------+
void PlaceObject(const string name, const ENUM_OBJECT type, const datetime t, const double price, const color c, const string tip)
  {
   if(ObjectCreate(0, name, type, 0, t, price))
     {
      ObjectSetInteger(0, name, OBJPROP_COLOR, c);
      ObjectSetInteger(0, name, OBJPROP_SELECTABLE, false);
      ObjectSetInteger(0, name, OBJPROP_HIDDEN, true);
      ObjectSetString(0, name, OBJPROP_TOOLTIP, tip);
     }
  }

//+------------------------------------------------------------------+
void Segment(const string name, const datetime t1, const double p1, const datetime t2, const double p2, const color c, const ENUM_LINE_STYLE style, const string tip)
  {
   if(ObjectCreate(0, name, OBJ_TREND, 0, t1, p1, t2, p2))
     {
      ObjectSetInteger(0, name, OBJPROP_COLOR, c);
      ObjectSetInteger(0, name, OBJPROP_STYLE, style);
      ObjectSetInteger(0, name, OBJPROP_WIDTH, 1);
      ObjectSetInteger(0, name, OBJPROP_RAY_RIGHT, false);
      ObjectSetInteger(0, name, OBJPROP_RAY_LEFT, false);
      ObjectSetInteger(0, name, OBJPROP_SELECTABLE, false);
      ObjectSetInteger(0, name, OBJPROP_HIDDEN, true);
      ObjectSetString(0, name, OBJPROP_TOOLTIP, tip);
     }
  }

//+------------------------------------------------------------------+
void OnStart()
  {
   ObjectsDeleteAll(0, PREFIX);                       // always start from a clean chart
   if(InpDeleteOnly)
     {
      ChartRedraw();
      Print("F1_DrawTrades: drawings removed.");
      return;
     }

   int h = FileOpen(InpFile, FILE_READ | FILE_CSV | FILE_ANSI | FILE_COMMON, ',');
   if(h == INVALID_HANDLE)
     {
      PrintFormat("F1_DrawTrades: cannot open '%s' (error %d). Put the CSV in %s\\Files (the COMMON folder, File > Open Data Folder > up one level > Common > Files).",
                  InpFile, GetLastError(), TerminalInfoString(TERMINAL_COMMONDATA_PATH));
      return;
     }

   // ---- header: read fields up to the end of the first line ----
   string names[];
   ArrayResize(names, 0);
   while(!FileIsEnding(h))
     {
      string f = FileReadString(h);
      StringTrimLeft(f);
      StringTrimRight(f);
      int n = ArraySize(names);
      ArrayResize(names, n + 1);
      names[n] = f;
      if(FileIsLineEnding(h))
         break;
     }
   int ncol = ArraySize(names);
   int cTime = ColumnIndex(names, "time"), cSym = ColumnIndex(names, "symbol"), cDir = ColumnIndex(names, "direction"), cEntry = ColumnIndex(names, "entry"),
       cSL = ColumnIndex(names, "sl"), cTP = ColumnIndex(names, "tp"), cExit = ColumnIndex(names, "exit"), cExitT = ColumnIndex(names, "exit_time"),
       cStrat = ColumnIndex(names, "strategy"), cId = ColumnIndex(names, "id"), cNet = ColumnIndex(names, "net_pips"), cWhy = ColumnIndex(names, "reason");
   if(cTime < 0 || cSym < 0 || cDir < 0 || cEntry < 0 || cExit < 0 || cExitT < 0)
     {
      Print("F1_DrawTrades: the header must contain time,symbol,direction,entry,exit,exit_time (found ", ncol, " columns).");
      FileClose(h);
      return;
     }

   int rows = 0, drawn = 0, wins = 0;
   datetime goTo = 0;
   string row[];
   ArrayResize(row, ncol);
   while(!FileIsEnding(h))
     {
      for(int c = 0; c < ncol; c++)
         row[c] = "";
      for(int c = 0; c < ncol; c++)                   // one CSV record = ncol fields
        {
         row[c] = FileReadString(h);
         if(c < ncol - 1 && FileIsLineEnding(h))
            break;
        }
      if(Field(row, cSym) == "")
         continue;                                    // blank / trailing line
      rows++;
      if(Field(row, cSym) != _Symbol)
         continue;                                    // only the symbol of this chart
      string strat = Field(row, cStrat);
      if(InpStrategy != "" && strat != InpStrategy)
         continue;

      datetime t0 = StringToTime(Field(row, cTime)), t1 = StringToTime(Field(row, cExitT));
      double entry = StringToDouble(Field(row, cEntry)), px = StringToDouble(Field(row, cExit));
      double sl = StringToDouble(Field(row, cSL)), tp = StringToDouble(Field(row, cTP));
      double net = StringToDouble(Field(row, cNet));
      long id = StringToInteger(Field(row, cId));
      bool isLong = IsLong(Field(row, cDir));
      bool win = (net > 0.0);
      color col = win ? InpWinColor : InpLossColor;
      if(win)
         wins++;
      if(t0 == 0 || t1 == 0 || entry <= 0.0)
         continue;

      string tag = StringFormat("%s#%I64d %s %s net %.1f pips %s", strat, id, isLong ? "long" : "short", win ? "WIN" : "LOSS", net, Field(row, cWhy));
      string key = PREFIX + strat + "_" + (string)id;
      PlaceObject(key + "_in", isLong ? OBJ_ARROW_BUY : OBJ_ARROW_SELL, t0, entry, col, tag + " | entry");
      PlaceObject(key + "_out", OBJ_ARROW_CHECK, t1, px, col, tag + " | exit");
      Segment(key + "_run", t0, entry, t1, px, col, STYLE_DOT, tag);
      if(InpDrawLines && sl > 0.0)
         Segment(key + "_sl", t0, sl, t1, sl, InpSLColor, STYLE_DASH, tag + " | stop-loss " + DoubleToString(sl, _Digits));
      if(InpDrawLines && tp > 0.0)
         Segment(key + "_tp", t0, tp, t1, tp, InpTPColor, STYLE_DASH, tag + " | take-profit " + DoubleToString(tp, _Digits));
      drawn++;
      if(InpGoToId != 0 && id == InpGoToId && (InpStrategy == "" || strat == InpStrategy))
         goTo = t0;
     }
   FileClose(h);

   if(drawn == 0)
      PrintFormat("F1_DrawTrades: no trades for %s in %s (%d rows in the file; the file must contain this chart's symbol exactly as the broker names it).", _Symbol, InpFile, rows);
   else
      PrintFormat("F1_DrawTrades: drew %d trades on %s (%d wins, %d losses) from %s. Scroll the chart; hover an arrow for the trade.", drawn, _Symbol, wins, drawn - wins, InpFile);

   if(goTo != 0)
     {
      int bar = iBarShift(_Symbol, PERIOD_CURRENT, goTo, false);
      int visible = (int)ChartGetInteger(0, CHART_VISIBLE_BARS);
      ChartSetInteger(0, CHART_AUTOSCROLL, false);
      ChartNavigate(0, CHART_END, -MathMax(0, bar - visible / 2));
     }
   ChartRedraw();
  }
//+------------------------------------------------------------------+

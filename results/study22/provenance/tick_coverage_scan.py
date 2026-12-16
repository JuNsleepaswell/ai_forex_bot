import MetaTrader5 as mt5, pandas as pd, datetime as dt, sys
mt5.initialize(timeout=60000)
rows=[]
for s in ("US500","USTEC","US30"):
    mt5.symbol_select(s,True)
    d=dt.datetime(2012,8,6)
    while d<=dt.datetime(2026,12,15):
        if d.weekday()<5:
            # MT5 python returns times as server-epoch-as-UTC; query a generous 14:00-24:00 window of the server day
            t=mt5.copy_ticks_range(s,(d+dt.timedelta(hours=21)).replace(tzinfo=dt.timezone.utc),(d+dt.timedelta(hours=23,minutes=59)).replace(tzinfo=dt.timezone.utc),mt5.COPY_TICKS_ALL)
            rows.append((s,d.date().isoformat(),0 if t is None else len(t)))
        d+=dt.timedelta(days=1)
    print(s,"done",flush=True)
pd.DataFrame(rows,columns=["sym","date","n"]).to_csv("C:/Users/siasu/AppData/Local/Temp/claude/s22_tickscan2.csv",index=False)
mt5.shutdown()

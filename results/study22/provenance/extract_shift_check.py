import MetaTrader5 as mt5, pandas as pd, numpy as np, datetime as dt, sys
from zoneinfo import ZoneInfo
NY=ZoneInfo("America/New_York"); UTC=dt.timezone.utc; SWITCH=dt.date(2022,6,30)
def eu_dst(d):
    def ls(m):
        x=dt.date(d.year,m,31); return x-dt.timedelta(days=(x.weekday()+1)%7)
    return ls(3)<=d<ls(10)
def off_h(d):
    if d<=SWITCH: return 3 if dt.datetime(d.year,d.month,d.day,12,tzinfo=NY).dst()!=dt.timedelta(0) else 2
    return 3 if eu_dst(d) else 2
def srv(d,h,m,s=0):
    u=dt.datetime(d.year,d.month,d.day,h,m,s,tzinfo=NY).astimezone(UTC)
    return (u+dt.timedelta(hours=off_h(u.date()))).replace(tzinfo=UTC)

g=pd.read_csv("C:/Users/siasu/AppData/Local/Temp/claude/s22_gspc.csv",parse_dates=["Date"]).dropna(subset=["Close"])
days=[x.date() for x in g.Date]
mt5.initialize(timeout=60000); S="US500"; mt5.symbol_select(S,True)
have=set(pd.read_csv("C:/Users/siasu/AppData/Local/Temp/claude/s22_daily.csv").query("sym=='US500'").date)
out=[]
for d in days:
    if d.isoformat() not in have: continue
    rec={"date":d.isoformat()}
    for sh in (-1,0,1):
        for tag,(h,m) in (("o",(9,30)),("c",(16,0))):
            tt=srv(d,h,m)+dt.timedelta(hours=sh); tms=int(tt.timestamp()*1000)
            t=mt5.copy_ticks_range(S,tt-dt.timedelta(seconds=60),tt,mt5.COPY_TICKS_ALL)
            rec[f"{tag}{sh}"]=float(t["bid"][-1]) if t is not None and len(t) else np.nan
    out.append(rec)
mt5.shutdown(); pd.DataFrame(out).to_csv("C:/Users/siasu/AppData/Local/Temp/claude/s22_shift.csv",index=False); print("ok")

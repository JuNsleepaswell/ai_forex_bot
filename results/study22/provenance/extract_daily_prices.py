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
mt5.initialize(timeout=60000)
MINS=[(9,30+i) if 30+i<60 else (10,30+i-60) for i in range(31)]
out=[]
for S in ("US500","US30","USTEC"):
    mt5.symbol_select(S,True)
    scan=pd.read_csv("C:/Users/siasu/AppData/Local/Temp/claude/s22_tickscan2.csv"); have=set(scan[(scan.sym==S)&(scan.n>200)].date)
    for d in days:
        if d.isoformat() not in have: continue
        rec={"sym":S,"date":d.isoformat()}
        for tag,(h0,m0),(h1,m1),pts in (("am",(9,29),(10,0),[(h,m) for h,m in MINS]),("pm",(15,29),(16,0),[(15,30),(16,0)])):
            a,b=srv(d,h0,m0),srv(d,h1,m1)
            t=mt5.copy_ticks_range(S,a,b,mt5.COPY_TICKS_ALL)
            if t is None or len(t)==0:
                continue
            df=pd.DataFrame(t); ms=df.time_msc.values
            for (h,m) in pts:
                tt=srv(d,h,m); tms=int(tt.timestamp()*1000)
                i=np.searchsorted(ms,tms,side="right")-1
                k=f"{h:02d}{m:02d}"
                if i>=0 and (tms-ms[i])<=60000:
                    rec[f"bid_{k}"]=float(df.bid.iloc[i]); rec[f"ask_{k}"]=float(df.ask.iloc[i]); rec[f"age_{k}"]=(tms-ms[i])/1000.0
            rec[f"n_{tag}"]=len(df)
        out.append(rec)
    print(S,"done",len(out),flush=True)
mt5.shutdown()
pd.DataFrame(out).to_csv("C:/Users/siasu/AppData/Local/Temp/claude/s22_daily.csv",index=False); print("ALLDONE")

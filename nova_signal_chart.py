"""Exact signal-day price chart, no future bars, no current-price requests."""
from datetime import date,datetime
import re
from nova_chart_archive import FIRST,LAST,LOCK,DateUnavailable,ArchiveBusy,read_window,collect
from research_krx_archive import tx,load
from forward_shadow.daily_archive import verify
from forward_shadow.collector import SERVICES
from nova_signal_search import calendar
from research_energy_pro.cloud_runner import KST

SPAN=30

def args(symbol,day):
    if not isinstance(symbol,str) or not re.fullmatch(r"[0-9A-Z]{6}\.K[SQ]",symbol):raise ValueError("symbol")
    d=date.fromisoformat(day)
    if d.isoformat()!=day or d.strftime("%Y%m%d")<FIRST:raise ValueError("date")
    return d.strftime("%Y%m%d")

def daily_bar(p,day,symbol):
    market="KOSPI" if symbol.endswith(".KS") else "KOSDAQ"
    service=next(s for s,(kind,m) in SERVICES.items() if kind=="sto" and m==market)
    rows=p[service]["OutBlock_1"]
    if any(r.get("BAS_DD")!=day or r.get("MKT_NM")!=market for r in rows):raise ValueError("daily identity")
    matched=[r for r in rows if r.get("ISU_CD")==symbol[:6]]
    if len(matched)>1:raise ValueError("duplicate stock")
    if not matched:return None
    try:o,h,l,c,v=[int(str(matched[0][k]).replace(",","")) for k in ("TDD_OPNPRC","TDD_HGPRC","TDD_LWPRC","TDD_CLSPRC","ACC_TRDVOL")]
    except (KeyError,ValueError,TypeError):return None
    if not 0<l<=min(o,c)<=max(o,c)<=h or v<0:return None
    return o,h,l,c,v

def result_from_bars(symbol,day,window,bars):
    key=args(symbol,day)
    if not window or window!=sorted(set(window)) or window[-1]!=key or len(window)>SPAN+1:raise ValueError("window")
    ds=[d for d in window if d in bars]
    if key not in ds or len(ds)<2:raise DateUnavailable("exact signal candle unavailable")
    chart={"dates":[date.fromisoformat(d).isoformat() for d in ds],"partial":[False]*len(ds)}
    for i,k in enumerate(("open","high","low","close","volume")):chart[k]=[bars[d][i] for d in ds]
    return dict(status="READY",symbol=symbol,requested_day=day,selected_day=day,source="KRX_ARCHIVE",chart_timeframe="1d",chart=chart,asof=True,research_only=True,calendar_verified=False,adjusted_prices_verified=False,orders_enabled=False,archive_cutoff=day,missing_stock_sessions=len(window)-len(ds),before=len(ds)-1,after=0)

def read_signal_window(dsn,symbol,day):
    key=args(symbol,day)
    if key<=LAST:
        r=read_window(dsn,symbol,day,SPAN,True)
        if r["selected_day"]!=day:raise DateUnavailable("exact signal date required")
        return r
    if not LOCK.acquire(blocking=False):raise ArchiveBusy("one historical query at a time")
    try:
        with tx(dsn) as cur:
            days=calendar(cur,datetime.now(KST))
            if key not in days:raise DateUnavailable("unpublished or unconfigured day")
            window=days[max(0,days.index(key)-SPAN):days.index(key)+1]
            bars={}
            if any(d<=LAST for d in window):
                try:
                    m,_=load(cur)
                    r=collect(cur,m,symbol,date.fromisoformat(LAST).isoformat(),SPAN,True)
                    x=r["chart"]
                    for i,d in enumerate(x["dates"]):
                        k=d.replace("-","")
                        if k in window:bars[k]=tuple(x[field][i] for field in ("open","high","low","close","volume"))
                except DateUnavailable:
                    pass # A new listing may have no older candle. Exact requested day is still mandatory.
            for d in (d for d in window if d>LAST):
                cur.execute("SELECT body,digest FROM nova_krx_daily_v1.daily WHERE day=%s AND octet_length(body)<=2000000",(d,))
                row=cur.fetchone()
                if row:
                    bar=daily_bar(verify(bytes(row[0]),row[1],d),d,symbol)
                    if bar is not None:bars[d]=bar
            return result_from_bars(symbol,day,window,bars)
    finally:LOCK.release()

def self_test():
    d="20261203";s="089860.KS";b=(100,110,90,105,123)
    p={"stk_bydd_trd":{"OutBlock_1":[dict(BAS_DD=d,MKT_NM="KOSPI",ISU_CD="089860",TDD_OPNPRC="100",TDD_HGPRC="110",TDD_LWPRC="90",TDD_CLSPRC="105",ACC_TRDVOL="123")]}}
    assert daily_bar(p,d,s)==b
    assert daily_bar(p,d,"000001.KS") is None
    r=result_from_bars(s,"2026-12-03",["20261202",d],{"20261202":b,d:b,"20261204":b})
    assert r["chart"]["dates"]==["2026-12-02","2026-12-03"] and r["after"]==0 and r["asof"] is True
    try:result_from_bars(s,"2026-12-03",["20261201","20261202",d],{"20261201":b,"20261202":b})
    except DateUnavailable:pass
    else:raise AssertionError("substituted prior candle")
    print("SIGNAL_DATE_EXACT_ASOF_OK")

if __name__=="__main__":self_test()

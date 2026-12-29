"""Bounded read-only signal lookup. No broker requests, orders or strategy changes."""
import csv,io,re,json,hashlib
from datetime import date,datetime
from nova_chart_replay import INDEX_SHA,ATR_SHA
from nova_energy_research import report_in_transaction,CUTOFF
from research_energy_pro.cloud_runner import KST,analysis_publication,live_sessions
from research_krx_archive import tx

LEGACY_LANES=("atr","energy","pro","ai")
PPS_LANES={"pps_atr":"atr","pps_energy":"energy","pps_pro":"pro","pps_core":"core_eligible_scope"}
LANES=LEGACY_LANES+tuple(PPS_LANES)
START="20240701"
AI_START="20250331"
AI_END="20261120"
TABLE="nova_ai_pro_v3.signal_search_v1"
VERSION="NOVA-SIGNAL-SEARCH-V1"

def arguments(signals,mode,market,day,lookback):
    keys=signals.split(",")
    if not keys or len(keys)!=len(set(keys)) or not set(keys)<=set(LANES) or mode not in ("any","all") or market not in ("all","kospi","kosdaq") or lookback not in (1,3,5,10,20,30):raise ValueError("arguments")
    if day:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}",day):raise ValueError("date")
        day=date.fromisoformat(day).strftime("%Y%m%d")
    return tuple(k for k in LANES if k in keys),mode,market,day,lookback

def calendar(cur,now):
    cur.execute("SELECT body FROM public.nova_chart_index_seed_20261125 WHERE id='index_20261125'")
    row=cur.fetchone()
    if not row:raise ValueError("calendar seed")
    raw=bytes(row[0])
    if hashlib.sha256(raw).hexdigest()!=INDEX_SHA:raise ValueError("calendar hash")
    r=list(csv.DictReader(io.StringIO(raw.decode("ascii"))))
    days=sorted({x["day"] for x in r})
    if len(days)!=729 or len(r)!=1458 or {(x["day"],x["market"]) for x in r}!={(d,m) for d in days for m in ("KOSPI","KOSDAQ")}:raise ValueError("calendar coverage")
    eligible,_=analysis_publication(now,live_sessions(now))
    return [d for d in days+["20261126","20261127"]+eligible if d>=START]

def checked_projection(body,h,day):
    if not isinstance(body,str) or len(body.encode())>32768 or hashlib.sha256(body.encode()).hexdigest()!=h:raise ValueError("projection hash")
    p=json.loads(body)
    if set(p)!={"version","day","source_sha256","eligible_count","scope_count","rows","research_only","inventory_verified","orders_enabled"} or p["version"]!=VERSION or p["day"]!=day or p["research_only"] is not True or p["inventory_verified"] is not False or p["orders_enabled"] is not False or not re.fullmatch("[0-9a-f]{64}",p["source_sha256"]):raise ValueError("projection identity")
    if type(p["eligible_count"]) is not int or type(p["scope_count"]) is not int or p["eligible_count"]<0 or p["scope_count"]!=min(300,p["eligible_count"]):raise ValueError("projection scope")
    rows=p["rows"]
    if not isinstance(rows,list) or len(rows)>2 or len(rows)>p["scope_count"]:raise ValueError("projection rows")
    seen=set()
    for r in rows:
        if set(r)!={"symbol","signals"} or not re.fullmatch(r"[0-9A-Z]{6}\.K[SQ]",r["symbol"]) or r["symbol"] in seen or r["signals"] not in (["atr"],["atr","energy"],["atr","energy","pro"]):raise ValueError("projection row")
        seen.add(r["symbol"])
    return p

def historical(cur):
    r=report_in_transaction(cur,cur.connection)
    cur.execute('SELECT day,symbol FROM public.nova_atr_chart_dates_20261127 ORDER BY day COLLATE "C",symbol COLLATE "C" LIMIT 494')
    atr=cur.fetchall()
    if len(atr)!=493 or len(set(atr))!=493 or hashlib.sha256("\n".join(d+","+s for d,s in atr).encode("ascii")).hexdigest()!=ATR_SHA:raise ValueError("ATR hash")
    lanes={"atr":set(atr),"energy":{(x["day"],x["symbol"]) for x in r["rows"]}}
    if not lanes["energy"]<=lanes["atr"]:raise ValueError("energy subset")
    if r["pro_status"]=="READY":lanes["pro"]={(x["day"],x["symbol"]) for x in r["pro_rows"]}
    if r["ai_v3_status"]=="READY":lanes["ai"]={(x["day"],x["symbol"]) for x in r["ai_v3_rows"]}
    return lanes

def combine(days,keys,mode,market,coverage,events):
    missing=[{"day":d,"signal":k} for d in days for k in keys if (d,k) not in coverage]
    # OR: a verified positive is sufficient, even when another lane is unknown.
    # AND: require all selected lanes to be verified and positive on the same day.
    complete=[d for d in days if all((d,k) in coverage for k in keys)]
    usable=[d for d in days if any((d,k) in coverage for k in keys)] if mode=="any" else complete
    if not usable:return {"status":"INCOMPLETE","rows":[],"missing":missing,"verified_days":[],"usable_days":[]}
    rows=[]
    for (d,s),v in sorted(events.items(),key=lambda x:(x[0][0],x[0][1]),reverse=True):
        if d not in usable or (market=="kospi" and not s.endswith(".KS")) or (market=="kosdaq" and not s.endswith(".KQ")):continue
        hit=[k for k in keys if k in v and (d,k) in coverage]
        if hit and (mode=="any" or len(hit)==len(keys)):rows.append({"day":d,"symbol":s,"signals":hit})
    return {"status":"PARTIAL" if missing else "READY","rows":rows,"missing":missing,"verified_days":complete,"usable_days":usable}

def name_map(payloads,day,wanted):
    """Current saved KRX name only; never infer from a bare code."""
    from forward_shadow.collector import SERVICES
    names={};seen=set()
    for service,(kind,market) in SERVICES.items():
        if kind!="sto":continue
        for r in payloads[service]["OutBlock_1"]:
            code=r.get("ISU_CD");name=r.get("ISU_NM")
            if not isinstance(code,str) or not re.fullmatch(r"[0-9A-Z]{6}",code) or r.get("BAS_DD")!=day or r.get("MKT_NM")!=market:raise ValueError("name identity")
            symbol=code+(".KS" if market=="KOSPI" else ".KQ")
            if symbol in seen:raise ValueError("name duplicate")
            seen.add(symbol)
            if symbol in wanted and isinstance(name,str) and 0<len(name.strip())<=70 and name.strip()!=code and not any(ord(ch)<32 for ch in name):
                names[symbol]=name.strip()
    return names

def attach_names(cur,result,cutoff):
    if not result["rows"]:return result
    wanted={r["symbol"] for r in result["rows"]}
    try:
        from forward_shadow.daily_archive import verify
        with cur.connection.transaction():
            cur.execute("SELECT day,body,digest FROM nova_krx_daily_v1.daily WHERE day<=%s AND octet_length(body)<=2000000 ORDER BY day DESC LIMIT 1",(cutoff,))
            row=cur.fetchone()
            if row:
                day,packed,h=row
                names=name_map(verify(bytes(packed),h,day),day,wanted)
                for r in result["rows"]:
                    if r["symbol"] in names:r.update(name=names[r["symbol"]],name_asof=day)
    except Exception:
        # Optional display metadata must not hide a valid signal.
        pass
    return result

def lookup_window(published,completed,day,lookback):
    """Allow the latest completed day to be requested, not to be certified."""
    days=list(published)
    if completed and completed>days[-1]:
        days.append(completed)
    end=day or days[-1]
    if end not in days or days.index(end)+1<lookback:return end,[]
    return end,days[days.index(end)+1-lookback:days.index(end)+1]

def search(dsn,keys,mode,market,day,lookback):
    with tx(dsn) as cur:
        cur.execute("SET LOCAL statement_timeout='5s'")
        now=datetime.now(KST)
        days=calendar(cur,now)
        if not days:raise ValueError("calendar")
        # Keep exchange completion, publication eligibility and stored projection separate.
        from recommendation_freshness import targets
        dates=dict(latest_completed=targets(now)['completed'],latest_projection_day=None)
        try:
            with cur.connection.transaction():
                cur.execute(f"SELECT max(day) FROM {TABLE} WHERE day<=%s",(date.fromisoformat(days[-1]),))
                saved=cur.fetchone()[0]
                if saved:dates["latest_projection_day"]=saved.strftime("%Y%m%d")
        except Exception:
            pass
        end,window=lookup_window(days,dates['latest_completed'],day,lookback)
        if not window:
            return dict(version=VERSION,status="DATE_UNAVAILABLE",day=end,latest_published=days[-1],days=[],rows=[],missing=[],verified_days=[],signals=list(keys),mode=mode,market=market,research_only=True,orders_enabled=False,inventory_verified=False,**dates)
        # Never read a projection for a date whose publication gate has not opened.
        eligible_window=[d for d in window if d in days]
        covered=set();events={}
        old=[d for d in eligible_window if d<=CUTOFF]
        if old and any(k in LEGACY_LANES for k in keys):
            lanes=historical(cur)
            for k in keys:
                if k not in lanes:continue
                for d in old:
                    if k!="ai" or AI_START<=d<=AI_END:covered.add((d,k))
                for d,s in lanes[k]:
                    if d in old:events.setdefault((d,s),set()).add(k)
        projection_scope=[]
        fresh=[d for d in eligible_window if d>CUTOFF]
        if fresh and any(k in LEGACY_LANES for k in keys):
            try:
                with cur.connection.transaction():
                    cur.execute(f"SELECT day,body,sha256 FROM {TABLE} WHERE day=ANY(%s::date[])",([date.fromisoformat(d) for d in fresh],))
                    projections=[checked_projection(b,h,d.strftime("%Y%m%d")) for d,b,h in cur.fetchall()]
                for p in projections:
                    d=p["day"]
                    projection_scope.append(dict(day=d,eligible=p['eligible_count'],scope=p['scope_count'],
                                                 stored_candidates=len(p['rows'])))
                    covered.update((d,k) for k in ("atr","energy","pro"))
                    for r in p["rows"]:events.setdefault((d,r["symbol"]),set()).update(r["signals"])
            except Exception:
                pass
        from nova_pps_display import load_days, search_events
        from nova_pps_grade import annotate
        pp=load_days(cur,eligible_window)
        if any(k in PPS_LANES for k in keys):
            pc,pe=search_events(pp,PPS_LANES)
            covered.update(pc)
            for key,hits in pe.items():events.setdefault(key,set()).update(hits)
        result=dict(version=VERSION,day=end,latest_published=days[-1],days=window,signals=list(keys),mode=mode,market=market,
            research_only=True,orders_enabled=False,inventory_verified=False,**dates,**combine(window,keys,mode,market,covered,events))
        result['publication_pending_days']=[d for d in window if d not in days]
        result['latest_price_preview_available_to_request']=bool(end==dates['latest_completed'] and any(x['day']==end for x in result['missing']))
        result['projection_scope']=projection_scope
        result['market_gate_diagnostic']={'state':'UNAVAILABLE','days':[]}
        if projection_scope:
            try:
                from nova_signal_gate_diagnostics import read
                with cur.connection.transaction():
                    result['market_gate_diagnostic']=read(cur,days,[p['day'] for p in projection_scope])
            except Exception:pass
        annotate(result['rows'],pp)
        from nova_pps_return_order import order_rows
        result['return_order']=order_rows(result['rows'],pp)
        return attach_names(cur,result,days[-1])

def self_test():
    ds=["20261202","20261203"];ks=("atr","pro")
    cv={(d,k) for d in ds for k in ks}
    ev={(ds[0],"000001.KS"):{"atr"},(ds[1],"000001.KS"):{"atr","pro"},(ds[1],"000002.KQ"):{"atr"}}
    assert len(combine(ds,ks,"any","all",cv,ev)["rows"])==3
    assert len(combine(ds,ks,"all","all",cv,ev)["rows"])==1
    assert len(combine(ds,ks,"any","kosdaq",cv,ev)["rows"])==1
    partial=combine(ds,ks,"any","all",cv-{(ds[0],"pro")},ev)
    assert partial["status"]=="PARTIAL" and partial["verified_days"]==[ds[1]] and partial["usable_days"]==ds and len(partial["rows"])==3
    assert combine(ds,ks,"any","all",set(),ev)["status"]=="INCOMPLETE"
    p=combine(ds,ks,"any","all",{(ds[1],"atr")},ev)
    assert p["status"]=="PARTIAL" and p["verified_days"]==[] and p["usable_days"]==[ds[1]] and len(p["rows"])==2 and all(r["signals"]==["atr"] for r in p["rows"])
    assert combine(ds,ks,"all","all",{(ds[1],"atr")},ev)["status"]=="INCOMPLETE"
    assert len(combine(ds,ks,"all","all",cv-{(ds[0],"pro")},ev)["rows"])==1
    assert combine(ds,ks,"any","all",cv,{})["status"]=="READY"
    assert arguments("pro,atr","all","all","2026-12-03",3)[0]==ks
    assert arguments("pro","any","all","2026-12-03",30)[-1]==30
    try:arguments("pro","any","all","",31)
    except ValueError:pass
    else:raise AssertionError("unbounded lookback")
    for s in ("","atr,atr","fake"):
        try:arguments(s,"any","all","",1)
        except ValueError:pass
        else:raise AssertionError("bad selection")
    from forward_shadow.collector import SERVICES
    bundle={s:{"OutBlock_1":[dict(BAS_DD=ds[1],MKT_NM=m,ISU_CD="000001",ISU_NM="테스트 코스피" if m=="KOSPI" else "테스트 코스닥")]} for s,(kind,m) in SERVICES.items() if kind=="sto"}
    assert name_map(bundle,ds[1],{"000001.KQ"})=={"000001.KQ":"테스트 코스닥"}
    assert not name_map(bundle,ds[1],{"000002.KS"})
    print("SIGNAL_SEARCH_SYNTHETIC_OK")
if __name__=="__main__":self_test()

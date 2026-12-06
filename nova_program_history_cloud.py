"""Explicit research-only cloud batch. No server startup hook, scheduler or orders.

Run only from an authorized egress IP, with provider permission for private
derived-summary storage. Existing database receipts are coverage evidence,
not proof of raw data availability or point-in-time history.
"""
import os, re, time, hashlib
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
from nova_kiwoom_program_pilot import post, issue_token, PROGRAM_PATH, API_ID
KST=ZoneInfo("Asia/Seoul")
SYMBOLS=("000660.KS","005930.KS","373220.KS","005380.KS","011200.KS","086520.KQ","247540.KQ","196170.KQ","028300.KQ","058470.KQ")
BOUNDS=(("20261106","20261203"),("20261008","20261105"),("20260907","20261007"),("20260807","20260904"),("20260709","20260806"),("20260611","20260708"),("20260512","20260610"),("20260410","20260511"),("20260313","20260409"),("20260209","20260312"),("20260112","20260206"),("20251210","20260109"))
CLOSED={"20260603","20260717"}
TABLE="nova_program_research_v1.history_window_evidence"
LOCK=746020241
def windows():
    import exchange_calendars as xc
    cal=xc.get_calendar("XKRX")
    result=[]
    for a,b in BOUNDS:
        days=tuple(d.strftime("%Y%m%d") for d in cal.sessions_in_range(date.fromisoformat(a).isoformat(),date.fromisoformat(b).isoformat()) if d.strftime("%Y%m%d") not in CLOSED)
        if len(days)!=20 or days[0]!=a or days[-1]!=b:
            raise ValueError("CALENDAR_CHANGED")
        result.append(days)
    if len({d for w in result for d in w})!=240:raise ValueError("CALENDAR_OVERLAP")
    return result
def plan(existing,days,limit):
    if type(limit) is not int or not 1<=limit<=33:raise ValueError("CALL_CAP")
    return [(s,w) for s in SYMBOLS for w in days if (s,date.fromisoformat(w[-1])) not in existing][:limit]
def integer(value,net=False):
    if type(value) not in (int,str):raise ValueError("NUMBER")
    s=str(value).strip()
    if net and re.fullmatch(r"--[0-9]{1,20}",s):s=s[1:]
    if not re.fullmatch(r"[+-]?[0-9]{1,20}",s):raise ValueError("NUMBER")
    n=int(s)
    if n<0 and not net:raise ValueError("NEGATIVE_GROSS")
    return n
def summarize(obj,days):
    rows=obj.get("stk_daly_prm_trde_trnsn")
    if not isinstance(rows,list) or len(rows)!=20:raise ValueError("ROW_COUNT")
    seen={}
    for r in rows:
        if not isinstance(r,dict):raise ValueError("ROW")
        d=r.get("dt")
        if d not in days or d in seen or r.get("stex_tp")!="KRX":raise ValueError("SESSION_OR_SCOPE")
        nets=[]
        for unit in ("qty","amt"):
            b,s,n=(integer(r.get("prm_"+k+"_"+unit),k=="netprps") for k in ("buy","sell","netprps"))
            if b-s!=n:raise ValueError("ACCOUNTING")
            nets.append(n)
        seen[d]=nets
    if set(seen)!=set(days):raise ValueError("MISSING_SESSION")
    return (sum(q>0 for q,a in seen.values()),sum(a>0 for q,a in seen.values()),sum(q*a<0 for q,a in seen.values()))
def guard(env):
    for k in ("NOVA_PROGRAM_CLOUD_ENABLED","NOVA_PROGRAM_PRIVATE_SUMMARY_GRANT","NOVA_PROGRAM_EGRESS_AUTHORIZED"):
        if env.get(k)!="1":raise ValueError("DISABLED")
    if not all(env.get(k) for k in ("KIWOOM_APP_KEY","KIWOOM_APP_SECRET","DATABASE_URL")):raise ValueError("CONFIG_MISSING")
def batch(conn,session,env,*,limit=1,sleep=time.sleep,clock=lambda:datetime.now(KST)):
    guard(env)
    w=windows()
    if type(limit) is not int or not 1<=limit<=33:raise ValueError("CALL_CAP")
    if not conn.execute("SELECT pg_try_advisory_lock(%s)",(LOCK,)).fetchone()[0]:raise ValueError("BUSY")
    try:
        rows=conn.execute("SELECT symbol,asof,earliest_date,count(*) FROM "+TABLE+" GROUP BY symbol,asof,earliest_date").fetchall()
        valid={date.fromisoformat(x[-1]):date.fromisoformat(x[0]) for x in w}
        existing=set()
        for s,end,start,n in rows:
            if s not in SYMBOLS or end not in valid:continue
            if n!=1 or start!=valid[end] or (s,end) in existing:raise ValueError("RECEIPT_CONFLICT")
            existing.add((s,end))
        todo=plan(existing,w,limit)
        if not todo:return {"new_windows":0,"coverage_windows":len(existing),"research_only":True}
        token=issue_token(session,env["KIWOOM_APP_KEY"],env["KIWOOM_APP_SECRET"])
        saved=0
        for i,(symbol,days) in enumerate(todo):
            if i:sleep(3)
            start=clock()
            if start.utcoffset() is None or start.astimezone(KST).date()<=date.fromisoformat(days[-1]):raise ValueError("CLOCK")
            raw,obj=post(session,PROGRAM_PATH,{"stk_cd":symbol[:6],"amt_qty_tp":"2","date":days[-1]},{"authorization":"Bearer "+token,"api-id":API_ID,"cont-yn":"N","next-key":""})
            if any(v.encode() in raw for v in (token,env["KIWOOM_APP_KEY"],env["KIWOOM_APP_SECRET"])):raise ValueError("UNEXPECTED_CREDENTIAL")
            q,a,o=summarize(obj,days)
            finish=clock()
            if finish<start:raise ValueError("CLOCK")
            with conn.transaction():
                conn.execute("INSERT INTO "+TABLE+" (symbol,asof,earliest_date,observed_at,source_sha256,positive_qty_days,positive_amt_days,opposite_days) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",(symbol,date.fromisoformat(days[-1]),date.fromisoformat(days[0]),finish,hashlib.sha256(raw).hexdigest(),q,a,o))
            saved+=1
        return {"new_windows":saved,"coverage_windows":len(existing)+saved,"research_only":True}
    finally:
        conn.execute("SELECT pg_advisory_unlock(%s)",(LOCK,))
def main():
    import argparse,json,requests,psycopg
    p=argparse.ArgumentParser()
    p.add_argument("--execute",action="store_true")
    p.add_argument("--limit",type=int,default=1)
    a=p.parse_args()
    if not a.execute:p.error("explicit --execute required")
    try:
        guard(os.environ)
        with psycopg.connect(os.environ["DATABASE_URL"],autocommit=True,connect_timeout=8) as conn, requests.Session() as sess:
            sess.trust_env=False
            result=batch(conn,sess,os.environ,limit=a.limit)
            print(json.dumps(result))
    except Exception as e:
        # Never log provider bodies, connection strings, headers or credentials.
        reason=str(e)
        print("STOPPED:",reason if type(e) is ValueError and re.fullmatch("[A-Z_]{1,64}",reason) else type(e).__name__)
        raise SystemExit(2) from None
if __name__=="__main__":main()

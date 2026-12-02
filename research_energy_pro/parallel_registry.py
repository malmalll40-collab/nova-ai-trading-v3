"""Private append-only research registry; never an order or prospective receipt."""
import hashlib,json,math,re
from research_energy_pro.cloud_runner import conn,identity

HISTORY_ID="V3-20261202"
EXPECTED={"mature":48,"clean":28,"adverse_conservative":7,"known":48}
def canonical(body):
    return json.dumps(body,sort_keys=True,separators=(",",":"),allow_nan=False)
def digest(body):
    return hashlib.sha256(body.encode()).hexdigest()

def history_payload(report,trace):
    r=report["nested_v3"]
    s=r["strategies"]["pro_first_up_nested"]
    if report["parity"]["raw_rows"]!=2001160 or r["evaluated_sessions"]!=402 or any(s[k]!=v for k,v in EXPECTED.items()):
        raise ValueError("history parity")
    if r["strategy_adoption"]!="HOLD" or r["independent_holdout"] is not False or r["orders_enabled"] is not False:
        raise ValueError("research identity")
    rows=sorted(trace,key=lambda x:(x["day"],x["symbol"]))
    if len(rows)!=48 or len({x["day"] for x in rows})!=48 or any(
        set(x)!={"day","symbol","mode"} or not re.fullmatch(r"[0-9]{8}",x["day"])
        or not "20250331"<=x["day"]<="20261120" or not re.fullmatch(r"[0-9]{6}\.K[SQ]",x["symbol"])
        or x["mode"] not in ("BASELINE_FALLBACK","LEARNED_FILTER") for x in rows):
        raise ValueError("trace parity")
    return dict(kind="HISTORICAL_RECONSTRUCTION",version=HISTORY_ID,cutoff="20261127",evaluated_sessions=402,
        rows=rows,metrics={k:r["strategies"][k] for k in ("pro_first_up","pro_first_up_nested")},
        comparison=r["comparisons"]["pro_first_up"],independent_holdout=False,orders_enabled=False,strategy_adoption="HOLD")

def append(dsn,table,key,payload):
    if table not in ("history","shadow"):raise ValueError("table")
    body=canonical(payload);h=digest(body)
    if len(body.encode())>65536:raise ValueError("size")
    with conn(dsn,"neondb") as c:
        identity(c,"neondb",False)
        access=c.execute("SELECT has_table_privilege(current_user,%s,'UPDATE'),has_table_privilege(current_user,%s,'DELETE'),has_column_privilege(current_user,%s,'created_at','INSERT')",tuple(["nova_ai_pro_v3."+table]*3)).fetchone()
        if access!=(False,False,False):raise ValueError("append-only permissions")
        c.execute("INSERT INTO nova_ai_pro_v3."+table+"(id,body,sha256) VALUES(%s,%s,%s) ON CONFLICT DO NOTHING",(key,body,h))
        if c.execute("SELECT body,sha256 FROM nova_ai_pro_v3."+table+" WHERE id=%s",(key,)).fetchone()!=(body,h):
            raise ValueError("immutable conflict")
    with conn(dsn,"neondb") as c:
        identity(c,"neondb")
        if c.execute("SELECT body,sha256 FROM nova_ai_pro_v3."+table+" WHERE id=%s",(key,)).fetchone()!=(body,h):
            raise ValueError("readback")
    return h

def publish_history(dsn,report,trace):
    payload=history_payload(report,trace)
    h=append(dsn,"history",HISTORY_ID,payload)
    print("PRIVATE_V3_HISTORY_READBACK_OK count=48 sha256="+h)

def self_test():
    s=dict(EXPECTED)
    r={"parity":{"raw_rows":2001160},"nested_v3":{"evaluated_sessions":402,"strategies":{"pro_first_up":s,"pro_first_up_nested":s},"comparisons":{"pro_first_up":{}},"strategy_adoption":"HOLD","independent_holdout":False,"orders_enabled":False}}
    from datetime import date,timedelta
    rows=[dict(day=(date(2025,4,1)+timedelta(days=i)).strftime("%Y%m%d"),symbol="000001.KS",mode="BASELINE_FALLBACK") for i in range(48)]
    assert len(history_payload(r,rows)["rows"])==48
    try:history_payload(r,rows[:-1])
    except ValueError:pass
    else:raise AssertionError("missing row accepted")
    print("PARALLEL_REGISTRY_SYNTHETIC_OK")
if __name__=="__main__":self_test()

"""AAE dashboard, bounded private read-only snapshot; never launches work."""
import json,hashlib,math
from nova_aae_common_watermark import assess
from nova_aae_review_ledger import load
from nova_aae_forward_monitor import checked_reference
from nova_aae_champion_review import verify_chain
VERSION='NOVA-AAE-DASHBOARD-V1'
LANES=('atr','energy','pro','atr_pps','energy_pps','pro_pps','adaptive')
def require(ok,why):
    if not ok:raise ValueError(why)
def number(x):
    require(type(x) in (int,float) and math.isfinite(x),'metric')
    return x
def projection(w,chain,refrow,planrow,receipt_count,db_bytes,now):
    head=verify_chain(chain)
    require(type(receipt_count) is int and 0<=receipt_count<=40 and type(db_bytes) is int and db_bytes>=0,'count')
    strategies=[];scope=None;reference=checked_reference(refrow,chain)
    if chain:
        p=chain[-1]['payload'];scope=p['scope']
        require(p['version']=='NOVA-AAE-CHAMPION-REVIEW-V1' and set(p['results'])==set(LANES)-{'atr'},'review')
        for k in LANES:
            x=reference if k=='atr' else p['results'][k]
            if x is None:continue
            require(type(x['known']) is int and x['known']>=0,'known')
            status='REFERENCE' if k=='atr' else x['status']
            require(status in ('REFERENCE','HOLD','RESEARCH_REVIEW_ONLY'),'state')
            strategies.append(dict(lane=k,status=status,known=x['known'],mean_net_pct=number(x['mean_net_pct']) if x['mean_net_pct'] is not None else None,win_pct=number(x['win_pct']) if x['win_pct'] is not None else None,conservative_bad_pct=number(x['conservative_bad_pct']) if x['conservative_bad_pct'] is not None else None))
    plan=None
    if planrow is not None:
        h,review_hash,eval_hash,body,stamp=planrow
        require(isinstance(body,str) and 0<len(body.encode())<=32768 and hashlib.sha256(body.encode()).hexdigest()==h,'plan hash')
        x=json.loads(body)
        require(x['version']=='NOVA-AAE-RELEARN-PLAN-V1' and x['reference_head_sha256']==review_hash and x['evaluation_sha256']==eval_hash and all(x[k] is False for k in ('training_started','live_promotion_authorized','live_rollback_authorized','orders_enabled')),'plan')
        require(review_hash in {e['sha256'] for e in chain},'plan reference')
        states={k:v['state'] for k,v in x['candidates'].items()}
        require(set(states)==set(LANES)-{'adaptive'} and all(s in ('REVIEW_REQUIRED','WAIT_FOR_EVIDENCE','OFFLINE_REVIEW_CANDIDATE','BASELINE_MONITOR') for s in states.values()),'plan states')
        plan=dict(sha256=h,created_at=stamp.isoformat(),matches_current_review=review_hash==head,mature_days=x['mature_days'],states=states)
    return dict(version=VERSION,queried_at=now.isoformat(),collection=w,review_count=len(chain),review_head_sha256=head,reference_scope=scope,strategies=strategies,atr_reference_available=reference is not None,prospective_receipt_days=receipt_count,prospective_receipts_reverified=False,relearn_plan=plan,database_bytes=db_bytes,full_restore_verified=False,training_started=False,live_promotion_authorized=False,live_rollback_authorized=False,orders_enabled=False)
def read_dashboard(dsn,now):
    import psycopg
    from forward_shadow import daily_archive
    _,eligible,deferred=daily_archive.publication_scope(now)
    with psycopg.connect(dsn,connect_timeout=8) as db:
        db.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        db.execute("SET LOCAL statement_timeout='8s'")
        etf=db.execute("SELECT to_regclass('nova_aae_etf_daily_v1.daily')").fetchone()[0] is not None
        stocks=db.execute('SELECT day,stock_rows,digest,summary FROM nova_krx_daily_v1.daily ORDER BY day').fetchall()
        etfs=db.execute('SELECT day,rows,digest,summary FROM nova_aae_etf_daily_v1.daily ORDER BY day').fetchall() if etf else []
        w=assess(eligible,deferred,stocks,etfs,etf_table_present=etf)
        chain=load(db);head=verify_chain(chain)
        ref=db.execute('SELECT review_sha256,body,sha256 FROM nova_ai_pro_v3.aae_atr_reference_v1 WHERE review_sha256=%s',(head,)).fetchone() if head else None
        plan=db.execute('SELECT sha256,review_sha256,evaluation_sha256,body,created_at FROM nova_ai_pro_v3.aae_relearn_plan_v1 ORDER BY created_at DESC,sha256 DESC LIMIT 1').fetchone()
        count=db.execute('SELECT count(*) FROM nova_ai_pro_v3.pps_forward_display_v1').fetchone()[0]
        size=db.execute('SELECT pg_database_size(current_database())').fetchone()[0]
        return projection(w,chain,ref,plan,count,size,now)
def self_test():
    from datetime import datetime,timezone
    from nova_aae_champion_review import append_review,digest
    now=datetime(2026,12,5,tzinfo=timezone.utc)
    w=assess(['20261126'],[],[],[],etf_table_present=False)
    o=projection(w,[],None,None,0,100,now)
    assert o['review_count']==0 and o['relearn_plan'] is None and not o['training_started']
    a=dict(status='HOLD',known=1,mean_net_pct=1.,win_pct=50.,conservative_bad_pct=30.)
    p=dict(version='NOVA-AAE-CHAMPION-REVIEW-V1',scope={'last_day':'20261118'},results={k:a for k in LANES if k!='atr'},live_promotion_authorized=False,orders_enabled=False)
    c=append_review([],p);head=c[-1]['sha256']
    x=dict(version='NOVA-AAE-RELEARN-PLAN-V1',reference_head_sha256=head,evaluation_sha256='a'*64,candidates={k:{'state':'WAIT_FOR_EVIDENCE'} for k in LANES if k!='adaptive'},mature_days=0,training_started=False,live_promotion_authorized=False,live_rollback_authorized=False,orders_enabled=False)
    row=(digest(x),head,'a'*64,json.dumps(x,sort_keys=True,separators=(',',':')),now)
    o=projection(w,c,None,row,0,100,now)
    assert o['review_count']==1 and len(o['strategies'])==6 and o['relearn_plan']['matches_current_review']
    try:projection(w,c,None,(row[0],row[1],row[2],row[3]+' ',now),0,100,now)
    except ValueError:pass
    else:raise AssertionError('invalid plan accepted')
    print('AAE_DASHBOARD_OK')
if __name__=='__main__':self_test()

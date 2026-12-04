"""Publish independently timestamped pre-open PPS receipts only, append-only research."""
import json,os,re
from datetime import date,datetime
from research_energy_pro.cloud_runner import KST,EXPECTED,analysis_publication,conn,identity
from research_energy_pro.pps import PROTOCOL,PARAMS,FIRST_DECISION,LAST_DECISION,flags,digest
from research_energy_pro.pps_publish import LANES,sha
from research_energy_pro.selector import canonical
from research_energy_pro.pps_evaluate import collect

TABLE='nova_ai_pro_v3.pps_forward_display_v1'
VERSION='NOVA-PPS-FORWARD-DISPLAY-V1'
def projection(receipt,stamp):
    p=receipt['payload'];day=p['decision_day'];entry=p['entry_day']
    if digest(p)!=receipt['sha256'] or p['protocol']!=PROTOCOL or p['parameters']!=PARAMS or p['kind']!='PREOPEN_RESEARCH_DRAFT' or p['research_only'] is not True or p['orders_enabled'] is not False or p['external_timestamp_verified'] is not False or p['prospective_receipt'] is not False or p['ai_lane_status']!='NOT_AVAILABLE' or not re.fullmatch('[0-9a-f]{64}',p['source_sha256']):raise ValueError('receipt identity')
    if not FIRST_DECISION<=day<=LAST_DECISION or entry not in EXPECTED or EXPECTED.index(entry)==0 or EXPECTED[EXPECTED.index(entry)-1]!=day or stamp.tzinfo is None or stamp.astimezone(KST).strftime('%Y%m%d')!=entry or stamp.astimezone(KST).hour!=8:raise ValueError('timestamp')
    s=p['selection'];eligible=s['eligible_count']
    if s['day']!=day or s['activation_authorized'] is not False or s['orders_enabled'] is not False or type(eligible) is not int or not 0<=len(p['records'])<=eligible<=5000 or s['scope_count']!=min(300,eligible):raise ValueError('scope')
    for k in LANES[:3]:
        if not isinstance(s[k],list) or len(s[k])>2 or len(set(s[k]))!=len(s[k]) or any(not re.fullmatch('[0-9A-Z]{6}',c) for c in s[k]):raise ValueError('selected')
    if not set(s['pro'])<=set(s['energy'])<=set(s['atr']):raise ValueError('subset')
    counts={k:dict(base=0,ready=0,qualified=0,unknown=0) for k in LANES};rows=[];seen=set()
    for r in p['records']:
        c=r['code'];ls=r['lanes'];m=r['market'];f=r['features']
        if not re.fullmatch('[0-9A-Z]{6}',c) or c in seen or not ls or len(set(ls))!=len(ls) or not set(ls)<=set(LANES) or any((k in ls)!=(c in s[k]) for k in LANES[:3]):raise ValueError('row')
        seen.add(c)
        if m not in ('KOSPI','KOSDAQ',None):raise ValueError('market')
        q=flags(f)
        if any(r[k]!=q[k] for k in q) or (q['status']=='READY' and m is None) or (q['status']=='UNAVAILABLE' and f is not None):raise ValueError('flags')
        passed=[]
        for k in ls:
            a=counts[k];a['base']+=1
            if q['status']=='UNAVAILABLE':a['unknown']+=1
            else:
                a['ready']+=1
                if q['core_pps' if k=='core_eligible_scope' else 'selected_pps']:a['qualified']+=1;passed.append(k)
        if not passed and not any(k in ls for k in LANES[:3]) and q['status']=='READY':continue
        rows.append(dict(code=c,symbol=None if m is None else c+('.KS' if m=='KOSPI' else '.KQ'),lanes=ls,pps_lanes=passed,status=q['status'],features=f,score=q['score']))
    if any(not set(s[k])<=seen for k in LANES[:3]):raise ValueError('coverage')
    return dict(version=VERSION,day=day,entry_day=entry,eligible_count=eligible,scope_count=s['scope_count'],counts=counts,rows=rows,receipt_sha256=receipt['sha256'],artifact_created_at=stamp.isoformat(),research_only=True,orders_enabled=False,price_verified=False,calendar_verified=False,external_timestamp_verified=True,independent_outcome_verified=False)

def checked_record(day,body,h,receipt_sha,stamp):
    if not isinstance(body,str) or len(body.encode())>524288 or sha(body)!=h:raise ValueError('hash')
    d=json.loads(body)
    if d['version']!=VERSION or d['day']!=day or d['receipt_sha256']!=receipt_sha or datetime.fromisoformat(d['artifact_created_at'])!=stamp or d['research_only'] is not True or d['orders_enabled'] is not False or d['price_verified'] is not False or d['calendar_verified'] is not False or d['external_timestamp_verified'] is not True or d['independent_outcome_verified'] is not False:raise ValueError('identity')
    if not FIRST_DECISION<=day<=LAST_DECISION or d['entry_day'] not in EXPECTED or EXPECTED.index(d['entry_day'])==0 or EXPECTED[EXPECTED.index(d['entry_day'])-1]!=day or stamp.astimezone(KST).strftime('%Y%m%d')!=d['entry_day'] or stamp.astimezone(KST).hour!=8:raise ValueError('time')
    if set(d['counts'])!=set(LANES):raise ValueError('counts')
    hits={k:0 for k in LANES};unknown={k:0 for k in LANES};base={k:0 for k in LANES};seen=set()
    for r in d['rows']:
        c=r['code'];ls=r['lanes'];p=r['pps_lanes'];q=flags(r['features'])
        if not re.fullmatch('[0-9A-Z]{6}',c) or c in seen or not ls or len(set(ls))!=len(ls) or not set(ls)<=set(LANES) or r['symbol'] not in (None,c+'.KS',c+'.KQ') or (q['status']=='READY' and r['symbol'] is None) or ('pro' in ls and 'energy' not in ls) or ('energy' in ls and 'atr' not in ls) or r['status']!=q['status'] or r['score']!=q['score'] or p!=[k for k in ls if q['core_pps' if k=='core_eligible_scope' else 'selected_pps'] is True]:raise ValueError('row')
        seen.add(c)
        for k in ls:
            base[k]+=1
            if q['status']=='UNAVAILABLE':unknown[k]+=1
        for k in p:hits[k]+=1
    for k in LANES:
        m=d['counts'][k]
        if set(m)!={'base','ready','unknown','qualified'} or any(type(v) is not int or v<0 for v in m.values()) or m['base']>d['eligible_count'] or m['ready']+m['unknown']!=m['base'] or m['qualified']>m['ready'] or hits[k]!=m['qualified'] or unknown[k]!=m['unknown'] or base[k]>m['base'] or (k!='core_eligible_scope' and base[k]!=m['base']):raise ValueError('coverage')
    return d

def publish(dsn,receipts):
    records=[]
    for day,(receipt,stamp) in sorted(receipts.items()):
        d=projection(receipt,stamp)
        if d['day']!=day:raise ValueError('day')
        b=canonical(d);h=sha(b);r=d['receipt_sha256']
        checked_record(day,b,h,r,stamp)
        records.append((date.fromisoformat(day),b,h,r,stamp))
    if not records:return dict(status='NO_VERIFIED_PREOPEN_RECEIPTS',days=0,orders_enabled=False)
    with conn(dsn,'neondb') as c:
        identity(c,'neondb',False)
        c.execute("SELECT pg_advisory_xact_lock(hashtext(%s))",(VERSION,))
        if c.execute("SELECT pg_database_size(current_database())").fetchone()[0]+16*1024*1024>256*1024*1024:raise ValueError('storage guard')
        with c.cursor() as cur:cur.executemany(f'INSERT INTO {TABLE}(day,body,sha256,receipt_sha256,artifact_created_at) VALUES(%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING',records)
        for r in records:
            if c.execute(f'SELECT day,body,sha256,receipt_sha256,artifact_created_at FROM {TABLE} WHERE day=%s',(r[0],)).fetchone()!=r:raise ValueError('immutable mismatch')
    with conn(dsn,'neondb') as c:
        identity(c,'neondb')
        for r in records:
            if c.execute(f'SELECT day,body,sha256,receipt_sha256,artifact_created_at FROM {TABLE} WHERE day=%s',(r[0],)).fetchone()!=r:raise ValueError('readback')
    return dict(status='PPS_FORWARD_DISPLAY_READY',days=len(records),orders_enabled=False)

def self_test():
    from research_energy_pro.pps import digest
    f=dict(p20=.8,p120=.55,atr_pct=.03,vr=1.2,dist_atr=.5,peer_rs=.8)
    day='20261207';entry='20261208';stamp=datetime(2026,12,8,8,30,tzinfo=KST)
    s=dict(day=day,eligible_count=2,scope_count=2,atr=['000001'],energy=[],pro=[],activation_authorized=False,orders_enabled=False)
    p=dict(protocol=PROTOCOL,parameters=PARAMS,decision_day=day,entry_day=entry,kind='PREOPEN_RESEARCH_DRAFT',research_only=True,orders_enabled=False,external_timestamp_verified=False,prospective_receipt=False,ai_lane_status='NOT_AVAILABLE',source_sha256='a'*64,selection=s,records=[dict(code='000001',market='KOSPI',lanes=['atr'],features=f,**flags(f)),dict(code='000002',market=None,lanes=['core_eligible_scope'],features=None,**flags(None))])
    receipt=dict(payload=p,sha256=digest(p));d=projection(receipt,stamp);b=canonical(d)
    assert checked_record(day,b,sha(b),receipt['sha256'],stamp)==d
    assert d['counts']['atr']['qualified']==1 and d['counts']['core_eligible_scope']['unknown']==1
    assert d['independent_outcome_verified'] is False
    try:projection(receipt,stamp.replace(hour=9))
    except ValueError:pass
    else:raise AssertionError('late')
    assert publish('',{})['days']==0
    print('PPS_FORWARD_PUBLICATION_SYNTHETIC_OK')

if __name__=='__main__':
    import sys
    if sys.argv[1:]==['--test']:self_test()
    else:
        try:
            eligible,_=analysis_publication(datetime.now(KST))
            receipts=collect(os.environ['GITHUB_REPOSITORY'],eligible)
            print(json.dumps(publish(os.environ['NOVA_VOLUME_RESEARCH_DSN'],receipts)),flush=True)
        except Exception as e:print('PPS_FORWARD_PUBLICATION_BLOCKED',type(e).__name__,flush=True);raise SystemExit(1) from None

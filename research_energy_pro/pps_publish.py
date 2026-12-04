"""Publish only the reviewed immutable PPS display artifact, never outcomes or orders."""
import hashlib,json,os
from datetime import date
from pathlib import Path
from research_energy_pro.selector import canonical
from research_energy_pro.pps import PROTOCOL,PARAMS,flags
from research_energy_pro.cloud_runner import conn,identity

TABLE='nova_ai_pro_v3.pps_display_v1'
PIN='28ee99285c470114610cb40f569215c708e6972fea0cc385886a69c56012c281'
SOURCE='1b65f98253875094200982fd2e8eb18531710b739c6b33b9fa9f12cd277aea18'
LANES=('atr','energy','pro','core_eligible_scope')
TOTALS={'atr':(493,52),'energy':(178,25),'pro':(90,15),'core_eligible_scope':(66619,3300)}
VERSION='NOVA-PPS-DISPLAY-V1'
def sha(s):return hashlib.sha256(s.encode()).hexdigest()
def checked_day(d):
    import re
    day=d['day']
    if not re.fullmatch(r'\d{8}',day) or date.fromisoformat(day).strftime('%Y%m%d')!=day or not '20240701'<=day<='20261203' or day=='20261130':raise ValueError('day')
    if type(d['eligible_count']) is not int or d['eligible_count']<0 or d['scope_count']!=min(300,d['eligible_count']):raise ValueError('scope')
    if set(d['counts'])!=set(LANES):raise ValueError('lanes')
    seen=set();hit={k:0 for k in LANES};base={k:0 for k in LANES}
    for k in LANES:
        m=d['counts'][k]
        if set(m)!={'base','ready','qualified','unknown'} or any(type(v) is not int or v<0 for v in m.values()) or m['ready']+m['unknown']!=m['base'] or m['qualified']>m['ready'] or m['base']>d['eligible_count'] or m['unknown']!=0:raise ValueError('coverage')
    for r in d['rows']:
        c=r['code'];ls=r['lanes'];p=r['pps_lanes']
        if not re.fullmatch(r'[0-9A-Z]{6}',c) or c in seen or r['symbol'] not in (c+'.KS',c+'.KQ') or not ls or len(set(ls))!=len(ls) or not set(ls)<=set(LANES) or len(set(p))!=len(p) or not set(p)<=set(ls):raise ValueError('row')
        if ('pro' in ls and 'energy' not in ls) or ('energy' in ls and 'atr' not in ls):raise ValueError('subset')
        seen.add(c);q=flags(r['features'])
        if q['status']!='READY' or r['status']!='READY' or q['score']!=r['score'] or p!=[k for k in ls if q['core_pps' if k=='core_eligible_scope' else 'selected_pps']]:raise ValueError('flags')
        for k in ls:base[k]+=1
        for k in p:hit[k]+=1
    for k in LANES:
        if hit[k]!=d['counts'][k]['qualified'] or (k!='core_eligible_scope' and base[k]!=d['counts'][k]['base']) or base[k]>d['counts'][k]['base']:raise ValueError('count')
    return d
def checked_artifact(path):
    raw=Path(path).read_bytes()
    if len(raw)>2000000:raise ValueError('size')
    envelope=json.loads(raw);p=envelope['payload']
    if envelope['sha256']!=PIN or sha(canonical(p))!=PIN:raise ValueError('pinned hash')
    if p['version']!=VERSION or p['protocol']!=PROTOCOL or p['parameters']!=PARAMS or p['source_sha256']!=SOURCE or p['source_cutoff']!='20261203' or p['first_day']!='20240701' or p['feature_only_days']!=['20261130'] or p['ai_lane_status']!='NOT_AVAILABLE' or p['research_only'] is not True or p['historical_only'] is not True or any(p[k] is not False for k in ('price_verified','calendar_verified','inventory_verified','prospective_receipt','orders_enabled','decision_changed')):raise ValueError('identity')
    days=[checked_day(d) for d in p['days']]
    ids=[d['day'] for d in days]
    if len(ids)!=590 or ids!=sorted(set(ids)) or ids[0]!='20240701' or ids[-1]!='20261203' or sum(len(d['rows']) for d in days)!=3700:raise ValueError('coverage')
    if {k:(sum(d['counts'][k]['base'] for d in days),sum(d['counts'][k]['qualified'] for d in days)) for k in LANES}!=TOTALS:raise ValueError('totals')
    return days
def day_record(d):
    body=canonical(d)
    if len(body.encode())>262144:raise ValueError('day size')
    return (date.fromisoformat(d['day']),body,sha(body),PIN)
def publish(dsn,path):
    records=[day_record(d) for d in checked_artifact(path)]
    with conn(dsn,'neondb') as c:
        identity(c,'neondb',False)
        c.execute("SELECT pg_advisory_xact_lock(hashtext(%s))",(VERSION,))
        if c.execute("SELECT pg_database_size(current_database())").fetchone()[0]+16*1024*1024>256*1024*1024:raise ValueError('storage guard')
        with c.cursor() as cur:
            cur.executemany(f'INSERT INTO {TABLE}(day,body,sha256,source_sha256) VALUES(%s,%s,%s,%s) ON CONFLICT DO NOTHING',records)
        if c.execute(f'SELECT day,body,sha256,source_sha256 FROM {TABLE} ORDER BY day').fetchall()!=records:raise ValueError('immutable mismatch')
    with conn(dsn,'neondb') as c:
        identity(c,'neondb')
        if c.execute(f'SELECT day,body,sha256,source_sha256 FROM {TABLE} ORDER BY day').fetchall()!=records:raise ValueError('readback')
    return dict(status='PPS_PRIVATE_DISPLAY_READY',days=len(records),rows=3700,sha256=PIN,orders_enabled=False)
if __name__=='__main__':
    import argparse
    ap=argparse.ArgumentParser();ap.add_argument('path');ap.add_argument('--publish',action='store_true');a=ap.parse_args()
    try:
        if a.publish:result=publish(os.environ['NOVA_VOLUME_RESEARCH_DSN'],a.path)
        else:result=dict(status='PPS_DISPLAY_ARTIFACT_VALID',days=len(checked_artifact(a.path)),sha256=PIN,orders_enabled=False)
        print(json.dumps(result),flush=True)
    except Exception as e:
        print('PPS_PRIVATE_DISPLAY_BLOCKED',type(e).__name__,flush=True);raise SystemExit(1) from None

"""Cloud draft runner. Never a prospective receipt, never orders."""
import argparse, hashlib, io, json, os, re
from datetime import datetime, date, timedelta, timezone
from pathlib import Path
import pandas as pd
from research_krx_archive import manifest, chunk, MANIFEST_SHA, SOURCE, TOTAL
from research_energy_pro.feature_bridge import FIELDS, build
from research_energy_pro.selector import select, draft_receipt, canonical
from krx_publication import split_sessions, local
KST=timezone(timedelta(hours=9))
SEED='65f04eed245d764cde4cbf8ac42e1a6b775ee6895dffdc80f873b459f0b1af81'
CAL='e30ea541f099591aefa24f9116af2a2e58fb92aa4753498a10b05abf60250056'
HASHES={'selector.py':'7e141dbb2bf877006a9d4235a02c47bb06b66f3238badf1152e11a370fb760c3','feature_bridge.py':'10ae2d3812af9e8a4943feee967ebd8dac362aebad42b876d9a91e0fdd40a8a3'}
EXPECTED='20261130 20261201 20261202 20261203 20261204 20261207 20261208 20261209 20261210 20261211 20261214 20261215 20261216 20261217 20261218 20261221 20261222 20261223 20261224 20261228 20261229 20261230'.split()
HIST={'20261126':'a9bc03290152e0ccacccfc4f4d4295ed75a603973aa1002650b41d202a9410c5','20261127':'4548833014b730c2ef584395232ed051ee881163f3d1c4697cab465b11ecb860'}
def sha(b):return hashlib.sha256(b).hexdigest()
def target(now):
    if now.tzinfo is None:raise ValueError('timezone')
    now=now.astimezone(KST)
    d=(now.date()-timedelta(days=1)).strftime('%Y%m%d')
    return d if 6<=now.hour<8 and d in EXPECTED and d>'20261130' else None
def live_sessions(now):
    """Sessions for operational signal search only.

    Frozen research keeps EXPECTED. This appends reviewed exchange sessions from
    2027 up to today, so earlier prefixes and their source hashes do not change.
    """
    today=now.astimezone(KST).date()
    if today<date(2027,1,1):return list(EXPECTED)
    from nova_atr_reviewed_calendar import reviewed_sessions
    return EXPECTED+[d.strftime('%Y%m%d') for d in reviewed_sessions(date(2026,12,28),today) if d.year>=2027]
def checked_calendar(seed,day,sessions=None):
    sessions=EXPECTED if sessions is None else sessions
    if sha(seed)!=SEED:raise ValueError('seed hash')
    ix=pd.read_csv(io.BytesIO(seed),dtype={'day':str})
    if set(ix.columns)!={'day','market','close'} or len(ix)!=1458 or ix.duplicated(['day','market']).any() or not ix.groupby('day').market.nunique().eq(2).all():raise ValueError('seed schema')
    days=sorted(ix.day.unique())+list(HIST)
    if sha(json.dumps(days,indent=2).encode())!=CAL:raise ValueError('observed calendar hash')
    if day=='20261127':return ix,days
    if day not in sessions or day<='20261130':raise ValueError('excluded day')
    return ix,days+sessions[:sessions.index(day)+1]
def conn(dsn,db):
    import psycopg
    from psycopg.conninfo import conninfo_to_dict
    p=conninfo_to_dict(dsn)
    if p.get('dbname')!='nova_research' or p.get('user')!='nova_volume_collector' or not p.get('host','').endswith('.neon.tech') or ',' in p.get('host','') or p.get('hostaddr') or p.get('sslmode') not in ('require','verify-ca','verify-full'):raise ValueError('dedicated TLS DSN')
    return psycopg.connect(dsn,dbname=db,connect_timeout=10)
def identity(c,db,readonly=True):
    if readonly:c.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
    c.execute("SET LOCAL statement_timeout='60s'")
    if c.execute('SELECT current_database(),current_user').fetchone()!=(db,'nova_volume_collector'):raise ValueError('identity')
def archive(dsn):
    with conn(dsn,'neondb') as c:
        identity(c,'neondb')
        if c.execute("SELECT has_schema_privilege(current_user,'nova_krx_archive_v1','USAGE'),has_table_privilege(current_user,'nova_energy_pro_archive_read.chunk','UPDATE')").fetchone()!=(False,False):raise ValueError('archive permissions')
        b,cov=c.execute('SELECT body,coverage FROM nova_energy_pro_archive_read.manifest').fetchone()
        m=manifest(bytes(b))
        if sha(bytes(cov))!=m['coverage_sha256']:raise ValueError('coverage')
        proof=dict((n,(r,h)) for n,r,h in c.execute('SELECT name,rows,sha FROM nova_energy_pro_archive_read.verified_member').fetchall())
        if proof!={n:(v['rows'],v['sha256']) for n,v in m['members'].items()}:raise ValueError('member proof')
        frames=[]
        for x in m['chunks']:
            row=c.execute('SELECT body,rows,raw_sha FROM nova_energy_pro_archive_read.chunk WHERE name=%s',(x['file'],)).fetchone()
            if row is None or row[1:]!=(x['rows'],x['raw_sha256']):raise ValueError('chunk metadata')
            body=chunk(bytes(row[0]),x)
            frames.append(pd.read_csv(io.BytesIO(body),usecols=FIELDS,dtype={'BAS_DD':str,'ISU_CD':str}))
    raw=pd.concat(frames,ignore_index=True)
    if len(raw)!=TOTAL:raise ValueError('archive count')
    return raw
def verify_snapshot(day,h,s,i):
    from decimal import Decimal
    seen=set();stocks=[];indices=[]
    for code,market,r in s:
        if set(r)!=set(FIELDS) or r['ISU_CD']!=code or r['market']!=market or r['BAS_DD']!=day or market not in ('KOSPI','KOSDAQ') or not re.fullmatch(r'[0-9A-Z]{6}',code) or code in seen:raise ValueError('stock identity')
        if any(type(r[k]) is not int or (r[k]<0 and k!='CMPPREVDD_PRC') for k in FIELDS[3:]):raise ValueError('numeric')
        seen.add(code);stocks.append(r)
    for market,r in i:
        if set(r)!={'day','market','close'} or r['day']!=day or r['market']!=market or not isinstance(r['close'],str):raise ValueError('index identity')
        v=Decimal(r['close'])
        if not v.is_finite() or v<=0:raise ValueError('index close')
        indices.append(r)
    stocks.sort(key=lambda r:(r['market'],r['ISU_CD']));indices.sort(key=lambda r:r['market'])
    if {r['market'] for r in stocks}!={'KOSPI','KOSDAQ'} or len(indices)!=2 or {r['market'] for r in indices}!={'KOSPI','KOSDAQ'}:raise ValueError('market completeness')
    if sha(canonical({'stocks':stocks,'indices':indices}).encode())!=h or day in HIST and HIST[day]!=h:raise ValueError('snapshot hash')
    return stocks,indices
class StageCoverageError(ValueError):
    def __init__(self, report):
        super().__init__('missing stage coverage')
        self.report=report

def coverage(days, observed):
    required=[d for d in days if d>'20261125']
    if required!=sorted(set(required)) or len(observed)!=len(set(observed)) or not set(observed)<=set(required):
        raise ValueError('coverage identity')
    missing=[d for d in required if d not in observed]
    return dict(status='BLOCKED_MISSING_STAGE' if missing else 'STAGE_METADATA_PRESENT',
                required_sessions=len(required),present_sessions=len(observed),
                missing_stage_sessions=missing,metadata_only=True,
                inventory_verified=False,prospective_receipt=False,orders_enabled=False)

def coverage_in_transaction(c,days):
    required=[date.fromisoformat(d) for d in days if d>'20261125']
    found=c.execute('SELECT day FROM nova_volume_stage.snapshot WHERE day=ANY(%s::date[]) ORDER BY day',(required,)).fetchall()
    return coverage(days,[r[0].strftime('%Y%m%d') for r in found])

def analysis_publication(now,sessions=None):
    eligible,deferred=split_sessions(now,[date.fromisoformat(d) for d in (EXPECTED if sessions is None else sessions)])
    return [d.strftime('%Y%m%d') for d in eligible],[d.strftime('%Y%m%d') for d in deferred]

def publication_guard(day,now,sessions=None):
    if day=='20261127':return
    eligible,deferred=analysis_publication(now,sessions)
    if day not in eligible:
        raise StageCoverageError(dict(status='NOT_YET_PUBLISHED' if day in deferred else 'NOT_PUBLICATION_ELIGIBLE',
            day=day, latest_published_day=eligible[-1] if eligible else '20261127',
            not_yet_published_days=deferred, missing_stage_sessions=[],metadata_only=True,
            prospective_receipt=False,orders_enabled=False))

def coverage_report(dsn,day):
    if day!='20261127' and (day not in EXPECTED or day<='20261130' or date.fromisoformat(day)>=datetime.now(KST).date()):
        raise ValueError('completed configured session required')
    check_files()
    publication_guard(day,datetime.now(KST))
    with conn(dsn,'nova_research') as c:
        identity(c,'nova_research')
        seed=bytes(c.execute("SELECT body FROM nova_energy_pro_draft.private_seed WHERE id='index_20261125'").fetchone()[0])
        _,days=checked_calendar(seed,day)
        return dict(day=day,**coverage_in_transaction(c,days))

def source(dsn,day,sessions=None):
    publication_guard(day,datetime.now(KST),sessions)
    with conn(dsn,'nova_research') as c:
        identity(c,'nova_research')
        seed=bytes(c.execute("SELECT body FROM nova_energy_pro_draft.private_seed WHERE id='index_20261125'").fetchone()[0])
        idx,days=checked_calendar(seed,day,sessions)
        preflight=coverage_in_transaction(c,days)
        if preflight['missing_stage_sessions']:raise StageCoverageError(dict(day=day,**preflight))
        stocks=[];indices=[];proof=[]
        for d in days:
            if d<='20261125':continue
            iso=date.fromisoformat(d).isoformat()
            m=c.execute('SELECT digest,received_at,inventory_verified FROM nova_volume_stage.snapshot WHERE day=%s',(iso,)).fetchone()
            if not m:raise ValueError('missing stage')
            s=c.execute('SELECT code,market,payload FROM nova_volume_stage.stock WHERE day=%s ORDER BY market,code',(iso,)).fetchall()
            i=c.execute('SELECT market,payload FROM nova_volume_stage.market_index WHERE day=%s ORDER BY market',(iso,)).fetchall()
            a,b=verify_snapshot(d,m[0],s,i);stocks.extend(a);indices.extend(b)
            proof.append({'day':d,'digest':m[0],'received_at':m[1].isoformat(),'inventory_verified':m[2] is True})
    raw=archive(dsn)
    if sorted(raw.BAS_DD.unique())!=[d for d in days if d<='20261125']:raise ValueError('archive days')
    raw=pd.concat([raw,pd.DataFrame(stocks)],ignore_index=True)
    idx=pd.concat([idx,pd.DataFrame(indices).assign(close=lambda x:x.close.astype(float))],ignore_index=True)
    features=build(raw,idx,days,day)
    rows=features.to_dict('records')
    import math
    for r in rows:
        if not math.isfinite(r['range_ratio']):r['range_ratio']=None
    h=sha(canonical({'archive':SOURCE,'manifest':MANIFEST_SHA,'seed':SEED,'code':HASHES,'days':days,'stage':proof,'calendar_verified':False,'nov30_feature_only':True}).encode())
    return rows,h
def append(dsn,day,d):
    body=canonical(d['payload']);h=sha(body.encode())
    if d['sha256']!=h or d['prospective_receipt'] is not False or d['external_timestamp_verified'] is not False or d['payload']['selection']['day']!=day:raise ValueError('draft')
    iso=date.fromisoformat(day).isoformat()
    with conn(dsn,'nova_research') as c:
        identity(c,'nova_research',False)
        if target(c.execute('SELECT clock_timestamp()').fetchone()[0])!=day:raise ValueError('late')
        old=c.execute('SELECT sha256 FROM nova_energy_pro_draft.daily_draft WHERE day=%s',(iso,)).fetchone()
        if old:
            if old!=(h,):raise ValueError('conflict')
        else:
            got=c.execute('INSERT INTO nova_energy_pro_draft.daily_draft(day,payload,sha256) VALUES(%s,%s,%s) ON CONFLICT DO NOTHING RETURNING sha256',(iso,body,h)).fetchone()
            if got!=(h,):raise ValueError('insert')
    with conn(dsn,'nova_research') as c:
        identity(c,'nova_research')
        if c.execute('SELECT sha256 FROM nova_energy_pro_draft.daily_draft WHERE day=%s',(iso,)).fetchone()!=(h,):raise ValueError('readback')
def check_files():
    for p,h in HASHES.items():
        if sha(Path(__file__).with_name(p).read_bytes())!=h:raise ValueError('frozen source hash')
def test():
    check_files()
    def at(d,h=6):return datetime(2026,12,d,h,tzinfo=KST)
    assert target(at(1)) is None and target(at(2))=='20261201' and target(at(5))=='20261204'
    assert target(at(2,8)) is None and target(at(7)) is None
    assert target(at(26)) is None
    try:checked_calendar(b'invalid','20261201')
    except ValueError:pass
    else:raise AssertionError('invalid seed accepted')
    d=draft_receipt('20261201',[],'a'*64)
    assert d['prospective_receipt'] is False and d['external_timestamp_verified'] is False
    r=coverage(['20261125','20261126','20261127','20261130','20261201','20261202','20261203','20261204'],['20261126','20261127','20261130','20261201','20261202','20261204'])
    assert r['missing_stage_sessions']==['20261203'] and r['status']=='BLOCKED_MISSING_STAGE'
    assert coverage(['20261126'],['20261126'])['status']=='STAGE_METADATA_PRESENT'
    assert not r['prospective_receipt'] and not r['inventory_verified']
    try:coverage(['20261126'],['20261127'])
    except ValueError:pass
    else:raise AssertionError('unexpected metadata accepted')
    eligible,deferred=analysis_publication(datetime(2026,12,4,7,59,tzinfo=KST))
    assert eligible[-1]=='20261202' and deferred==['20261203']
    try:publication_guard('20261203',datetime(2026,12,4,7,59,tzinfo=KST))
    except StageCoverageError as e:assert e.report['status']=='NOT_YET_PUBLISHED' and not e.report['missing_stage_sessions']
    else:raise AssertionError('unreleased analysis allowed')
    publication_guard('20261203',datetime(2026,12,4,8,0,tzinfo=KST))
    print('SYNTHETIC_GUARDS_OK')
def main():
    p=argparse.ArgumentParser();p.add_argument('--test',action='store_true');p.add_argument('--verify',action='store_true');a=p.parse_args()
    if a.test:test();return
    day='20261127' if a.verify else target(datetime.now(KST))
    if not day:print('NO_DRAFT_WINDOW');return
    try:
        check_files();dsn=os.environ['NOVA_VOLUME_RESEARCH_DSN'];rows,h=source(dsn,day)
        if a.verify:
            r=select(day,rows)
            assert not r['atr'] and not r['energy'] and not r['pro']
            print('HISTORICAL_CLOUD_READBACK_OK; no writes')
        else:
            d=draft_receipt(day,rows,h)
            append(dsn,day,d)
            print('UNANCHORED_DRAFT_READBACK_OK; day='+day)
    except StageCoverageError as e:print(json.dumps(e.report));raise SystemExit(1) from None
    except Exception as e:print('BLOCKED:',type(e).__name__);raise SystemExit(1) from None
if __name__=='__main__':main()

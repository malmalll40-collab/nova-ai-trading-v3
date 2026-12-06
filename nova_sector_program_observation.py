"""Local, append-only evidence envelope for a manually authorized pilot.
Hash verifies integrity, not provider authenticity or historic availability.
No database, network, scheduler or live decision integration in this module.
"""
from datetime import date,datetime
import hashlib
import json
import os
from pathlib import Path
import re
import math
import nova_sector_program_pilot as pilot
from krx_publication import local

VERSION='NOVA-SECTOR-PROGRAM-OBSERVATION-V1'
MAX_BYTES=65536


def canonical(obj):
    return json.dumps(obj,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode('utf-8')


def wrap(body):
    return {'body':body,'sha256':hashlib.sha256(canonical(body)).hexdigest()}


def capture(api,*,symbol,market,sector_code,asof,clock):
    start=local(clock())
    result=pilot.collect(api,symbol=symbol,market=market,sector_code=sector_code,asof=asof,now=start,include_series=True)
    finish=local(clock())
    if finish<start:raise ValueError('CLOCK_ORDER')
    result['observed_at']=finish.isoformat()
    envelope=wrap({'version':VERSION,'started_at':start.isoformat(),'result':result})
    validate(envelope)
    return envelope


def validate(envelope):
    if not isinstance(envelope,dict) or set(envelope)!= {'body','sha256'}:raise ValueError('ENVELOPE')
    raw=canonical(envelope['body'])
    if not 0<len(raw)<=MAX_BYTES or hashlib.sha256(raw).hexdigest()!=envelope['sha256']:raise ValueError('HASH')
    body=envelope['body']
    if not isinstance(body,dict) or set(body)!= {'version','started_at','result'} or body['version']!=VERSION:raise ValueError('VERSION')
    r=body['result']
    required={'version','symbol','market','sector_code','sector_name','market_index_name','asof','observed_at','sector','program','provider','membership_verified','historical_availability_verified','research_only','live_promotion_authorized','orders_enabled','provider_get_calls','storage_written','series'}
    if not isinstance(r,dict) or set(r)!=required or r['version']!=pilot.VERSION or r['provider']!='KIS':raise ValueError('RESULT')
    if any(r[k] is not False for k in ('membership_verified','historical_availability_verified','live_promotion_authorized','orders_enabled','storage_written')) or r['research_only'] is not True or r['provider_get_calls']!=3:raise ValueError('POLICY')
    if r['market'] not in pilot.MARKETS or not re.fullmatch(r'\d{6}\.(KS|KQ)',r['symbol']) or not r['symbol'].endswith('.KS' if r['market']=='KOSPI' else '.KQ') or not re.fullmatch(r'\d{4}',r['sector_code']) or r['sector_code'] in pilot.MARKETS.values():raise ValueError('IDENTITY')
    for k in ('sector_name','market_index_name'):
        if not isinstance(r[k],str) or not 0<len(r[k].strip())<=80:raise ValueError('NAME')
    a=date.fromisoformat(r['asof']);start=local(datetime.fromisoformat(body['started_at']));end=local(datetime.fromisoformat(r['observed_at']))
    if not a<start.date() or end<start:raise ValueError('CLOCK_ORDER')
    s=r['series']
    keys={'index_days','sector_close','market_close','program_days','buy_shares','sell_shares','net_shares'}
    if not isinstance(s,dict) or set(s)!=keys or any(not isinstance(s[k],list) for k in keys):raise ValueError('SERIES')
    days=[date.fromisoformat(d) for d in s['index_days']]
    if len(days)!=21 or days!=sorted(set(days)) or days[-1]!=a or s['program_days']!=s['index_days'][-5:]:raise ValueError('DATES')
    # Revalidate the same exchange-session and publication policy offline.
    from datetime import timedelta
    cal=pilot.get_krx_session_dates(a-timedelta(days=100),start.date())
    eligible=pilot.latest_published(start,cal)
    if eligible is None or a>eligible or days!=[d for d in cal if d<=a][-21:]:raise ValueError('CALENDAR')
    closes=[]
    for k in ('sector_close','market_close'):
        vals=[pilot.number(x) for x in s[k]]
        if len(vals)!=21 or any(x<=0 for x in vals):raise ValueError('CLOSE')
        closes.append(vals)
    if any(len(s[k])!=5 for k in ('buy_shares','sell_shares','net_shares')):raise ValueError('PROGRAM_LENGTH')
    payload={'output':[{'stck_bsop_date':d.strftime('%Y%m%d'),'whol_smtn_shnu_vol':b,'whol_smtn_seln_vol':v,'whol_smtn_ntby_qty':n} for d,b,v,n in zip(days[-5:],s['buy_shares'],s['sell_shares'],s['net_shares'])]}
    if canonical(r['sector'])!=canonical(pilot.relative_strength(*closes)) or canonical(r['program'])!=canonical(pilot.program_features(payload,days[-5:])):raise ValueError('FEATURE_MISMATCH')
    return r


def save_new(path,envelope):
    validate(envelope)
    data=canonical(envelope)+b'\n'
    if len(data)>MAX_BYTES:raise ValueError('SIZE')
    # Exclusive creation prevents silently replacing a prior receipt.
    fd=os.open(Path(path),os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    try:
        with os.fdopen(fd,'wb') as f:
            f.write(data);f.flush();os.fsync(f.fileno())
    except Exception:
        Path(path).unlink(missing_ok=True)
        raise


def read(path):
    with open(path,'rb') as f:raw=f.read(MAX_BYTES+1)
    if len(raw)>MAX_BYTES:raise ValueError('SIZE')
    def unique(pairs):
        out={}
        for k,v in pairs:
            if k in out:raise ValueError('DUPLICATE_KEY')
            out[k]=v
        return out
    env=json.loads(raw,object_pairs_hook=unique)
    validate(env)
    return env


def comparison_flags(envelope,*,symbol,asof,decision_at):
    """Frozen exploratory filters; no trade authorization, score or historical backfill."""
    r=validate(envelope)
    decision=local(decision_at)
    if r['symbol']!=symbol or r['asof']!=asof.isoformat() or local(datetime.fromisoformat(r['observed_at']))>decision:
        raise ValueError('NOT_AVAILABLE_AT_DECISION')
    sector=r['sector']['excess_return_5d_pp']>0 and r['sector']['excess_return_20d_pp']>0
    f=r['program']
    program=f['latest_net_shares']>0 and f['net_shares_5d']>0 and f['positive_days_5d']>=3
    return {'baseline':True,'sector_only':sector,'program_only':program,'combined':sector and program,
            'research_only':True,'membership_verified':False,'promotion_authorized':False,'orders_enabled':False}

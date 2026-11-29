"""Frozen proposed research rule, not activated. No I/O or outcome labels."""
import math,re,hashlib,json
from datetime import date
PROTOCOL='NOVA-ENERGY-PRO-FORWARD-20261129-01'
THRESHOLDS=(0.7026071597998871,0.08340597874508615,0.10102734457672269)
FIELDS={'day','code','core','turnover_log','atr_pct','compression','ret5','range_ratio','cmf_value','ret20'}
def select(day,rows):
    if not isinstance(day,str) or not re.fullmatch(r'\d{8}',day) or date.fromisoformat(day).strftime('%Y%m%d')!=day:raise ValueError('invalid day')
    rows=list(rows);seen=set()
    for r in rows:
        if set(r)!=FIELDS or r['day']!=day:raise ValueError('schema/day')
        c=r['code']
        if not isinstance(c,str) or not re.fullmatch(r'[0-9A-Z]{6}',c) or c in seen:raise ValueError('code/duplicate')
        seen.add(c)
        if type(r['core']) is not bool:raise ValueError('core')
        for k in FIELDS-{'day','code','core'}:
            x=r[k]
            if x is None and k=='range_ratio':continue # zero prior price range: cannot qualify compression condition
            if type(x) not in (int,float) or not math.isfinite(x):raise ValueError('feature')
        if not 0<r['atr_pct']<=.1 or r['turnover_log']<0 or r['compression']<0 or abs(r['cmf_value'])>1.000000000001 or (r['range_ratio'] is not None and r['range_ratio']<0):raise ValueError('feature bounds')
    pool=sorted(rows,key=lambda r:(-r['turnover_log'],r['code']))[:300]
    atr=[r for r in pool if r['core'] and r['atr_pct']<=.04][:2]
    energy=[r for r in atr if r['compression']<1 and r['ret5']>0]
    pro=[];pair=[];missing=[]
    for r in energy:
        if r['range_ratio'] is None:
            missing.append(r['code']);continue # fail closed; no replacement
        a=r['range_ratio']<THRESHOLDS[0];b=r['cmf_value']>THRESHOLDS[1];c=r['ret20']>THRESHOLDS[2]
        if sum((a,b,c))>=2:pro.append(r['code'])
        if a and b:pair.append(r['code'])
    return dict(protocol=PROTOCOL,day=day,eligible_count=len(rows),scope_count=len(pool),atr=[r['code'] for r in atr],energy=[r['code'] for r in energy],pro=pro,exploratory_pair=pair,missing_pro_features=missing,activation_authorized=False,orders_enabled=False)
def canonical(obj):return json.dumps(obj,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False)
def draft_receipt(day,rows,source_sha256,previous_sha256=None):
    if day<='20261127':raise ValueError('historical cutoff')
    for x in [source_sha256]+([] if previous_sha256 is None else [previous_sha256]):
        if not isinstance(x,str) or not re.fullmatch('[0-9a-f]{64}',x):raise ValueError('hash')
    rows=list(rows);out=select(day,rows)
    payload=dict(selection=out,source_sha256=source_sha256,previous_sha256=previous_sha256,feature_rows=sorted(rows,key=lambda r:r['code']),kind='UNANCHORED_DRAFT_ONLY')
    return dict(payload=payload,sha256=hashlib.sha256(canonical(payload).encode()).hexdigest(),external_timestamp_verified=False,prospective_receipt=False)

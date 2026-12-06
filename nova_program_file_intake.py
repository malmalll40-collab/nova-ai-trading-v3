"""Offline review of a normalized, owner-authorized program-trading export.
Not a native KRX/Kiwoom parser. No provider requests, storage, or trading.
A file hash attests to bytes, not independent source authenticity or availability.
"""
from datetime import date,datetime,timedelta
import csv
import hashlib
import io
import re
import json
from krx_calendar_verified import get_krx_session_dates
from krx_publication import local, latest_published, KST
from nova_sector_program_pilot import program_features
from pathlib import Path

VERSION='NOVA-PROGRAM-FILE-REVIEW-V1'
COLUMNS=['day','symbol','market','exchange','unit','buy_shares','sell_shares','net_shares']
MAX_BYTES=1024*1024
SOURCES={'KRX','KIWOOM','KIS'}

def review(raw,*,source,source_sha256,now):
    """Exactly one symbol, one exchange (KRX), share units, five completed sessions.
    Source hash is the caller's original-export digest; normalized file hash is
    separate. Caller must retain original and independently review the mapping.
    """
    now=local(now)
    if source not in SOURCES or not isinstance(source_sha256,str) or not re.fullmatch(r'[0-9a-f]{64}',source_sha256):
        raise ValueError('SOURCE')
    if not isinstance(raw,bytes) or not 0<len(raw)<=MAX_BYTES:raise ValueError('SIZE')
    reader=csv.DictReader(io.StringIO(raw.decode('utf-8-sig'),newline=''),strict=True)
    if reader.fieldnames!=COLUMNS:raise ValueError('HEADER')
    records=[]
    for row in reader:
        if len(records)>=5 or set(row)!=set(COLUMNS) or any(v is None for v in row.values()):
            raise ValueError('ROW_SCOPE')
        if row['market'] not in ('KOSPI','KOSDAQ') or not re.fullmatch(r'\d{6}\.(KS|KQ)',row['symbol']) or not row['symbol'].endswith('.KS' if row['market']=='KOSPI' else '.KQ'):
            raise ValueError('IDENTITY')
        if row['exchange']!='KRX' or row['unit']!='SHARES':raise ValueError('SCOPE_OR_UNIT')
        if not re.fullmatch(r'\d{8}',row['day']):raise ValueError('DATE')
        day=date.fromisoformat(row['day'])
        for k in ('buy_shares','sell_shares','net_shares'):
            if not re.fullmatch(r'[+-]?\d{1,16}',row[k]):raise ValueError('QUANTITY')
        b,s,n=(int(row[k]) for k in ('buy_shares','sell_shares','net_shares'))
        if b<0 or s<0 or b-s!=n:raise ValueError('ACCOUNTING')
        records.append((day,row['symbol'],row['market'],b,s,n))
    if len(records)!=5 or len({(x[1],x[2]) for x in records})!=1:raise ValueError('PANEL')
    records.sort()
    days=[r[0] for r in records];asof=days[-1]
    if not now.date()-timedelta(days=30)<=asof<now.date():raise ValueError('ASOF')
    calendar=get_krx_session_dates(asof-timedelta(days=40),now.date())
    eligible=latest_published(now,calendar)
    if eligible is None or asof>eligible or days!=[d for d in calendar if d<=asof][-5:]:raise ValueError('CALENDAR_OR_PUBLICATION')
    payload={'output':[dict(stck_bsop_date=d.strftime('%Y%m%d'),whol_smtn_shnu_vol=b,whol_smtn_seln_vol=s,whol_smtn_ntby_qty=n) for d,_,_,b,s,n in records]}
    return {'version':VERSION,'source_declared':source,'source_sha256_declared':source_sha256,
            'normalized_sha256':hashlib.sha256(raw).hexdigest(),
            'observed_at':now.isoformat(),'asof':asof.isoformat(),'symbol':records[0][1],'market':records[0][2],
            'exchange_declared':'KRX','unit_declared':'SHARES','sessions':5,
            'program':program_features(payload,days),
            'normalized_rows_validated':True,'source_authenticity_verified':False,
            'unit_scope_independently_verified':False,'historical_availability_verified':False,
            'program_data_verified':False,'research_only':True,'live_promotion_authorized':False,
            'provider_calls':0,'storage_written':False,'orders_enabled':False}

def main():
    import argparse
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--file',required=True)
    p.add_argument('--source',required=True,choices=sorted(SOURCES))
    p.add_argument('--original-sha256',required=True)
    p.add_argument('--authorized-private-export',action='store_true')
    a=p.parse_args()
    if not a.authorized_private_export:p.error('Explicit authorized private export required')
    try:
        with Path(a.file).open('rb') as f:raw=f.read(MAX_BYTES+1)
        result=review(raw,source=a.source,source_sha256=a.original_sha256,now=datetime.now(KST))
    except Exception:
        p.exit(2,'Program export validation failed; no data accepted or written.\n')
    print(json.dumps(result,ensure_ascii=False,allow_nan=False))

if __name__=='__main__':main()

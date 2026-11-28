"""Research-only KRX daily staging. Never writes a signal or sends orders."""
import argparse, csv, hashlib, json, os, re, tempfile
from datetime import datetime, date, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode

BASE='https://data-dbg.krx.co.kr/svc/apis/'
MARKETS={'KOSPI':('sto/stk_bydd_trd','idx/kospi_dd_trd','코스피'), 'KOSDAQ':('sto/ksq_bydd_trd','idx/kosdaq_dd_trd','코스닥')}
NUM=('TDD_CLSPRC','CMPPREVDD_PRC','TDD_OPNPRC','TDD_HGPRC','TDD_LWPRC','ACC_TRDVOL','ACC_TRDVAL','MKTCAP','LIST_SHRS')
FIELDS=('market','BAS_DD','ISU_CD',*NUM)
KST=timezone(timedelta(hours=9))
class PublicationPending(ValueError):
    """Only an actual successful JSON response with an empty row list."""

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*a,**kw): return None

def fetch(endpoint,day,key):
    req=Request(BASE+endpoint+'?'+urlencode({'basDd':day}),headers={'AUTH_KEY':key,'Accept':'application/json'})
    try:
        with build_opener(NoRedirect()).open(req,timeout=30) as res:
            b=res.read(20_000_001)
    except HTTPError as e: raise RuntimeError(f'{endpoint}: HTTP {e.code}') from None
    except (URLError,TimeoutError): raise RuntimeError(f'{endpoint}: network failure') from None
    if len(b)>20_000_000: raise ValueError('response too large')
    obj=json.loads(b); rows=obj.get('OutBlock_1') if isinstance(obj,dict) else None
    if not isinstance(rows,list) or not all(isinstance(x,dict) for x in rows): raise ValueError(endpoint+': invalid response')
    if not rows: raise PublicationPending(endpoint+': empty OutBlock_1')
    return rows

def integer(v):
    s=str(v).replace(',','').strip()
    if not re.fullmatch(r'[+-]?\d+',s): raise ValueError('invalid integer field')
    return int(s)

def normalize(rows,market,day):
    out=[]; seen=set()
    for r in rows:
        code=str(r['ISU_CD'])
        if r['BAS_DD']!=day or r['MKT_NM']!=market or not re.fullmatch(r'[0-9A-Z]{6}',code) or code in seen: raise ValueError('date/market/code mismatch or duplicate')
        seen.add(code); n={k:integer(r[k]) for k in NUM}
        if any(v<0 for k,v in n.items() if k!='CMPPREVDD_PRC'): raise ValueError('negative unsigned field')
        out.append(dict(market=market,BAS_DD=day,ISU_CD=code,**n))
    if not out: raise ValueError('empty market')
    return out

def index_row(rows,market,day):
    name=MARKETS[market][2]; hits=[r for r in rows if r.get('IDX_NM')==name]
    if len(hits)!=1 or hits[0].get('BAS_DD')!=day: raise ValueError('index date/name mismatch')
    v=Decimal(str(hits[0]['CLSPRC_IDX']).replace(',',''))
    if not v.is_finite() or v<=0: raise ValueError('invalid index close')
    return dict(day=day,market=market,close=str(v))

def collect(day,key,inventory,request=fetch):
    expected=set()
    for r in inventory:
        k=(r['BAS_DD'],r['market'],r['ISU_CD'])
        if k[0]!=day or k[1] not in MARKETS or not re.fullmatch(r'[0-9A-Z]{6}',k[2]) or k in expected: raise ValueError('invalid independent inventory')
        expected.add(k)
    if {x[1] for x in expected}!=set(MARKETS) or len({x[2] for x in expected})!=len(expected): raise ValueError('incomplete or duplicate inventory')
    stocks=[]; indices=[]
    for market,(stock,index,_) in MARKETS.items():
        stocks.extend(normalize(request(stock,day,key),market,day)); indices.append(index_row(request(index,day,key),market,day))
    got={(r['BAS_DD'],r['market'],r['ISU_CD']) for r in stocks}
    if len(got)!=len(stocks) or got!=expected: raise ValueError('stock universe differs from independent inventory')
    return sorted(stocks,key=lambda r:(r['market'],r['ISU_CD'])),indices

def stage_daily(day,inventory_path,output,key):
    d=datetime.strptime(day,'%Y%m%d').date()
    if d<=date(2026,11,25) or d>=datetime.now(KST).date(): raise ValueError('only completed prior dates')
    if not key: raise ValueError('NOVA_KRX_AUTH_KEY missing; no requests made')
    out=Path(output)
    if out.exists(): raise ValueError('output already exists')
    raw=Path(inventory_path).read_bytes(); inventory=list(csv.DictReader(raw.decode('utf-8-sig').splitlines()))
    stocks,indices=collect(day,key,inventory)
    out.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        stage=Path(tmp)/'staged';stage.mkdir()
        for name,fields,rows in [('daily.csv',FIELDS,stocks),('indices.csv',('day','market','close'),indices)]:
            with (stage/name).open('w',newline='',encoding='utf-8') as f:
                w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(rows)
        (stage/'inventory.csv').write_bytes(raw)
        manifest={'day':day,'rows':len(stocks),'source':'KRX OPEN API; external inventory supplied, not independently authenticated','orders_enabled':False,'signal_recorded':False}
        for name in ('daily','indices','inventory'):manifest[name+'_sha256']=hashlib.sha256((stage/(name+'.csv')).read_bytes()).hexdigest()
        (stage/'source_manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        if out.exists(): raise SystemExit('output already exists')
        stage.rename(out)
    return manifest

def main():
    p=argparse.ArgumentParser();p.add_argument('day');p.add_argument('inventory');p.add_argument('output');a=p.parse_args()
    try: result=stage_daily(a.day,a.inventory,a.output,os.getenv('NOVA_KRX_AUTH_KEY'))
    except PublicationPending: raise SystemExit('PUBLICATION_PENDING: no data staged') from None
    print(json.dumps(result,ensure_ascii=False))
if __name__=='__main__':main()

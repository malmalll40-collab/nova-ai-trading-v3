"""Local manifest audit. Hash, row count, member identity, no training-ready claim."""
import argparse,gzip,hashlib,json,re,zipfile
from pathlib import Path
from collections import Counter,defaultdict

SERVICES={'ETF','KOSPI','KOSDAQ','KOSPI_INDEX','KOSDAQ_INDEX'}
def require(ok,code):
    if not ok:raise ValueError(code)

def verify(path):
    path=Path(path)
    with path.open('rb') as f:zip_digest=hashlib.file_digest(f,'sha256').hexdigest()
    totals=defaultdict(Counter)
    with zipfile.ZipFile(path) as z:
        names=z.namelist();require(len(names)==len(set(names)),'DUPLICATE_MEMBER')
        require('manifest.json' in names and z.getinfo('manifest.json').file_size<=8000000,'MANIFEST')
        m=json.loads(z.read('manifest.json'));items=m.get('items')
        require(m.get('format')=='nova-krx-daily-json-gzip-v1' and isinstance(items,list) and len(items)<=2000 and len(items)==m.get('expected_requests') and m.get('missing_requests')==[],'MANIFEST_SCOPE')
        seen=set();expected={'manifest.json'}
        for item in items:
            service=item['service'];d=item['day'];name=item['file'];state=item['state']
            require(service in SERVICES and isinstance(d,str) and re.fullmatch(r'[0-9]{8}',d) and name==service+'/'+d+'.json.gz' and name not in expected,'IDENTITY')
            from datetime import date
            date.fromisoformat(d)
            expected.add(name)
            require(state in ('ok','empty_unverified') and type(item['rows']) is int and 0<=item['rows']<=10000 and z.getinfo(name).file_size<=4000000,'MEMBER_SCOPE')
            raw=z.read(name);require(hashlib.sha256(raw).hexdigest()==item['sha256'],'DIGEST')
            import io
            with gzip.GzipFile(fileobj=io.BytesIO(raw)) as f:body=f.read(16000001)
            require(len(body)<=16000000,'UNPACK_LIMIT')
            obj=json.loads(body);rows=obj.get('OutBlock_1')
            require(obj.get('service')==service and obj.get('day')==d and isinstance(rows,list) and len(rows)==item['rows'] and all(isinstance(r,dict) and r.get('BAS_DD')==d for r in rows),'ROW_IDENTITY')
            require((state=='empty_unverified')==(len(rows)==0),'EMPTY_STATE')
            q=totals[service];q['verified_members']+=1;q['rows']+=len(rows);q['empty_unverified']+=int(state=='empty_unverified')
            if service=='ETF':
                n=sum(bool(str(r.get('TDD_CLSPRC','')).strip()) and str(r.get('TDD_CLSPRC','')).strip() not in ('0','-') for r in rows)
                q['nonempty_price_rows']+=n;q['missing_price_rows']+=len(rows)-n;q['days_with_nonempty_price']+=int(n>0)
        require(expected==set(names),'MEMBER_INVENTORY')
    return dict(state='ARCHIVE_MEMBER_INTEGRITY_OK',zip_sha256=zip_digest,services={k:dict(v) for k,v in totals.items()},
        independent_calendar_verified=False,adjusted_prices_verified=False,training_ready=False,orders_enabled=False,provider_calls=0)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('zip',nargs='+');a=p.parse_args()
    print(json.dumps([verify(path) for path in a.zip],allow_nan=False))

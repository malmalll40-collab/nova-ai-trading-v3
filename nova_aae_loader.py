"""AAE local immutable archive reader. No SQL writes or remote transfers."""
import argparse,csv,gzip,hashlib,io,json,re,zipfile
from collections import Counter,defaultdict
from pathlib import Path
from datetime import date
CATALOG_SHA='8f0bf0f5ce316c678d5d0a9f35d423f256d883bb8e46adf509d20fd0d2d0dbed'
MANIFEST_SHA='14319ba99836953d119091a1b62cf3bca56489cc750fcd30b049c3437238795b'
SOURCE_SHA='b3b081c4a934535fa76eef96f88d1960122d74227af01d4e90bdc19835910753'
SERVICES=('KOSPI','KOSDAQ','ETF','KOSPI_INDEX','KOSDAQ_INDEX')
HEADER='market,BAS_DD,ISU_CD,ISU_NM,MKT_NM,SECT_TP_NM,TDD_CLSPRC,CMPPREVDD_PRC,FLUC_RT,TDD_OPNPRC,TDD_HGPRC,TDD_LWPRC,ACC_TRDVOL,ACC_TRDVAL,MKTCAP,LIST_SHRS'.split(',')
def require(ok,reason):
    if not ok:raise ValueError(reason)
def sha(b):return hashlib.sha256(b).hexdigest()
def canonical(x):return json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':'))
def file_sha(path):
    with Path(path).open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def day(d):
    require(isinstance(d,str) and re.fullmatch(r'\d{8}',d),'day format');date.fromisoformat(d);return d
def decode_gzip(b,limit):
    with gzip.GzipFile(fileobj=io.BytesIO(b)) as f:raw=f.read(limit+1)
    require(len(raw)<=limit,'decompressed member too large');return raw
def verify_rows(service,d,rows):
    seen=set();key='ISU_CD' if not service.endswith('_INDEX') else 'IDX_NM'
    for r in rows:
        ident=r[key]
        require(r['BAS_DD']==d and isinstance(ident,str) and ident and ident not in seen,'row identity/duplicate')
        if service in ('KOSPI','KOSDAQ'):require(r['MKT_NM']==service,'market mismatch')
        if key=='ISU_CD':require(re.fullmatch(r'[0-9A-Z]{6}',ident),'security code')
        seen.add(ident)
    return rows
def unpack_daily(z,x):
    b=z.read(x['member']);require(len(b)==x['compressed_bytes'] and sha(b)==x['sha256'],'daily member hash')
    p=json.loads(decode_gzip(b,12*1024*1024));s,d=x['service'],x['day'];rows=p['OutBlock_1']
    require(p['service']==s and p['day']==d and isinstance(rows,list) and len(rows)==x['rows'],'daily identity/count')
    return verify_rows(s,d,rows)
def old_groups(z,x):
    b=z.read(x['file']);require(len(b)==x['compressed_bytes'] and sha(b)==x['compressed_sha256'],'old compressed hash')
    raw=decode_gzip(b,x['raw_bytes']);require(len(raw)==x['raw_bytes'] and sha(raw)==x['raw_sha256'],'old raw hash')
    reader=csv.DictReader(io.StringIO(raw.decode('utf-8-sig'),newline=''));require(reader.fieldnames==HEADER,'old CSV schema')
    groups=defaultdict(list)
    for r in reader:
        d=r['BAS_DD'];require(r['market']==x['market'] and d.startswith(x['month']) and '20231127'<=d<='20261125','old day/market')
        groups[d].append(r)
    require(len(groups)==x['sessions'] and sum(map(len,groups.values()))==x['rows'] and min(groups)==x['first_day'] and max(groups)==x['last_day'],'old coverage')
    for d,rows in sorted(groups.items()):yield day(d),verify_rows(x['market'],d,rows)
class Archive:
    def __init__(self,root,catalog,old_zip):
        self.root=Path(root);self.old_zip=Path(old_zip)
        p=json.loads(Path(catalog).read_text(encoding='utf-8'));c=p['catalog']
        require(p['catalog_sha256']==CATALOG_SHA and sha(canonical(c).encode())==CATALOG_SHA,'catalog hash')
        require(c['version']=='NOVA-AAE-CATALOG-V1' and c['training_ready'] is False and c['orders_enabled'] is False,'catalog identity')
        require(len(c['entries'])==9908 and sum(x['rows'] for x in c['entries'])==5813533,'catalog counts')
        require(len({(x['service'],x['day']) for x in c['entries']})==9908,'catalog duplicates')
        self.catalog=c
    def batches(self,services=SERVICES,start='20161128',end='20261125'):
        day(start);day(end);require(start<=end<='20261125' and set(services)<=set(SERVICES),'requested scope')
        selected=set(services)
        for a in self.catalog['archives']:
            path=self.root/a['name'];require(path.stat().st_size==a['bytes'] and file_sha(path)==a['sha256'],'archive hash')
            es=[x for x in self.catalog['entries'] if x['archive']==a['name'] and x['service'] in selected and start<=x['day']<=end]
            if not es:continue
            with zipfile.ZipFile(path) as z:
                for x in es:yield x['service'],x['day'],unpack_daily(z,x),'annual'
        with zipfile.ZipFile(self.old_zip) as z:
            raw=z.read('manifest.json');require(sha(raw)==MANIFEST_SHA,'old manifest hash');m=json.loads(raw)
            require(m['source_sha256']==SOURCE_SHA and m['format']=='exact-csv-month-gzip-v1' and len(m['chunks'])==74 and sum(x['rows'] for x in m['chunks'])==1995617,'old manifest identity')
            for x in m['chunks']:
                if x['market'] not in selected or x['last_day']<start or x['first_day']>end:continue
                for d,rows in old_groups(z,x):
                    if start<=d<=end:yield x['market'],d,rows,'existing'
def audit(archive,start,end):
    counts=Counter();sources=Counter();keys=set();first={};last={};priced=defaultdict(set)
    for s,d,rows,source in archive.batches(start=start,end=end):
        require((s,d) not in keys,'cross-source overlap');keys.add((s,d));counts[s]+=len(rows);sources[source]+=len(rows)
        if rows:first[s]=min(first.get(s,d),d);last[s]=max(last.get(s,d),d)
        k='CLSPRC_IDX' if s.endswith('_INDEX') else 'TDD_CLSPRC'
        def positive(r):
            try:return float(r[k])>0
            except (ValueError,TypeError):return False
        if any(positive(r) for r in rows):priced[s].add(d)
    require(priced['KOSPI']==priced['KOSDAQ']==priced['ETF'],'stock/ETF session mismatch')
    return dict(start=start,end=end,source_counts=dict(sources),rows_by_service=dict(counts),request_batches=len(keys),priced_sessions={s:len(ds) for s,ds in priced.items()},first_nonempty=first,last_nonempty=last,training_ready=False,adjusted_prices_verified=False,inventory_verified=False,physical_delete_enabled=False,orders_enabled=False)
def self_test():
    r={'BAS_DD':'20231124','ISU_CD':'000001','MKT_NM':'KOSPI'}
    assert verify_rows('KOSPI','20231124',[r])==[r]
    for bad in ([r,r],[dict(r,MKT_NM='KOSDAQ')],[dict(r,BAS_DD='20231127')]):
        try:verify_rows('KOSPI','20231124',bad)
        except ValueError:pass
        else:raise AssertionError('unsafe row accepted')
    try:decode_gzip(gzip.compress(b'12345'),4)
    except ValueError:pass
    else:raise AssertionError('limit')
    print('AAE_LOADER_SYNTHETIC_OK')
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--test',action='store_true');p.add_argument('--root');p.add_argument('--catalog');p.add_argument('--old-zip');p.add_argument('--out');p.add_argument('--start',default='20161128');p.add_argument('--end',default='20261125');a=p.parse_args()
    if a.test:self_test()
    else:
        require(all([a.root,a.catalog,a.old_zip,a.out]),'arguments');report=audit(Archive(a.root,a.catalog,a.old_zip),a.start,a.end)
        with Path(a.out).open('x',encoding='utf-8') as f:json.dump(report,f,ensure_ascii=False,indent=2)
        print(json.dumps(report,ensure_ascii=False))

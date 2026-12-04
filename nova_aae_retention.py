"""AAE research archive: immutable input catalog and read-only rolling scope plan."""
import argparse, calendar, hashlib, json, re, zipfile
from datetime import date
from pathlib import Path
SERVICES={'KOSPI','KOSDAQ','KOSPI_INDEX','KOSDAQ_INDEX','ETF'}
FIRST='20161128'; SPLIT='20231124'; OLD_FIRST='20231127'; LAST='20261125'
BASE={'first_day':OLD_FIRST,'last_day':LAST,'rows':1995617,'chunks':74,'manifest_sha256':'14319ba99836953d119091a1b62cf3bca56489cc750fcd30b049c3437238795b'}
def canonical(x):return json.dumps(x,sort_keys=True,separators=(',',':'),ensure_ascii=False)
def sha(b):return hashlib.sha256(b).hexdigest()
def require(ok,reason):
    if not ok:raise ValueError(reason)
def day(s):
    require(isinstance(s,str) and re.fullmatch(r'\d{8}',s),'date format');return date.fromisoformat(s)
def cutoff(asof,years=10):
    d=day(asof);require(years==10,'fixed horizon');y=d.year-years
    return d.replace(year=y,day=min(d.day,calendar.monthrange(y,d.month)[1])).strftime('%Y%m%d')
def read_catalog(root,audit):
    require(audit['expected_count']==audit['seen_count']==9908 and not audit['issues'] and not audit['missing_requests'] and not audit['unexpected_requests'],'audit incomplete')
    require(set(audit['zip_sha256'])=={str(y) for y in range(2016,2027)},'year coverage')
    entries=[];archives=[];seen=set()
    for year,h in sorted(audit['zip_sha256'].items()):
        p=Path(root)/f'NOVA_KRX_{year}.zip'
        with p.open('rb') as f:require(hashlib.file_digest(f,'sha256').hexdigest()==h,'archive hash')
        archives.append(dict(name=p.name,sha256=h,bytes=p.stat().st_size))
        with zipfile.ZipFile(p) as z:
            m=json.loads(z.read('manifest.json'));names=z.namelist()
            require(m['format']=='nova-krx-daily-json-gzip-v1' and m['year']==year and not m['missing_requests'] and m['expected_requests']==len(m['items']),'manifest')
            require(len(names)==len(set(names)) and set(names)=={'manifest.json'}|{x['file'] for x in m['items']},'member inventory')
            for x in m['items']:
                s,d=x['service'],x['day'];day(d)
                require(s in SERVICES and FIRST<=d<=(LAST if s=='ETF' else SPLIT) and d.startswith(year) and (s,d) not in seen,'member identity')
                require(x['file']==f'{s}/{d}.json.gz' and type(x['rows']) is int and x['rows']>=0 and x['state'] in ('ok','empty_unverified'),'member metadata')
                b=z.read(x['file']);require(sha(b)==x['sha256'],'member hash')
                status=audit['days'][s][d];seen.add((s,d))
                entries.append(dict(service=s,day=d,archive=p.name,member=x['file'],sha256=x['sha256'],rows=x['rows'],compressed_bytes=len(b),source_state=x['state'],price_status=status))
    require(seen=={(s,d) for s,ds in audit['days'].items() for d in ds},'catalog coverage')
    require(len(entries)==9908 and sum(x['rows'] for x in entries)==5813533,'catalog totals')
    return dict(version='NOVA-AAE-CATALOG-V1',archives=archives,entries=sorted(entries,key=lambda x:(x['day'],x['service'])),existing_stock_archive=BASE,raw_records=5813533,training_ready=False,calendar_verified=False,inventory_verified=False,adjusted_prices_verified=False,orders_enabled=False)
def plan(entries,asof,verified_latest,backup_verified=False,restore_verified=False,coverage_verified=False):
    """Only a preview; proof flags never authorize physical deletion."""
    day(asof);day(verified_latest);require(asof==verified_latest,'asof must equal latest verified completed session')
    require(all(type(x) is bool for x in (backup_verified,restore_verified,coverage_verified)),'proof flags')
    lo=cutoff(asof);active=[];older=[];future=[];seen=set()
    for x in entries:
        d,s=x['day'],x['service'];day(d);require(s in SERVICES and (s,d) not in seen,'duplicate/unknown scope');seen.add((s,d))
        k=dict(service=s,day=d,sha256=x['sha256'])
        (older if d<lo else future if d>asof else active).append(k)
    return dict(version='NOVA-AAE-ROLLING-PLAN-V1',asof=asof,cutoff_inclusive=lo,active_count=len(active),older_count=len(older),future_count=len(future),older=older,backup_verified=backup_verified,restore_verified=restore_verified,coverage_verified=coverage_verified,eligible_for_separate_review=bool(older) and not future and backup_verified and restore_verified and coverage_verified,physical_delete_enabled=False,training_ready=False,orders_enabled=False)
def self_test():
    assert cutoff('20280229')=='20180228'
    e=[dict(service='ETF',day=d,sha256='a'*64) for d in ('20161125','20161128','20261128','20261129')]
    p=plan(e,'20261128','20261128');assert (p['active_count'],p['older_count'],p['future_count'])==(2,1,1) and not p['physical_delete_enabled']
    assert not plan(e,'20261128','20261128',True,True,True)['eligible_for_separate_review']
    assert plan(e[:-1],'20261128','20261128',True,True,True)['eligible_for_separate_review']
    assert not plan(e[:-1],'20261128','20261128',True,True,True)['physical_delete_enabled']
    for es,a,b in [(e,'20261128','20261127'),(e+e,'20261128','20261128')]:
        try:plan(es,a,b)
        except ValueError:pass
        else:raise AssertionError('unsafe scope')
    print('AAE_ROLLING_POLICY_OK')
def main():
    p=argparse.ArgumentParser();p.add_argument('--test',action='store_true');p.add_argument('--root');p.add_argument('--audit');p.add_argument('--out');a=p.parse_args()
    if a.test:return self_test()
    require(a.root and a.audit and a.out,'catalog arguments')
    c=read_catalog(a.root,json.loads(Path(a.audit).read_text()));out=Path(a.out);require(not out.exists(),'output already exists')
    v=dict(catalog=c,catalog_sha256=sha(canonical(c).encode()),retention_preview=plan(c['entries'],LAST,LAST))
    with out.open('x',encoding='utf-8') as f:f.write(canonical(v))
    print(json.dumps(dict(status='CATALOG_VERIFIED',entries=len(c['entries']),rows=c['raw_records'],bytes=sum(x['bytes'] for x in c['archives']),catalog_sha256=v['catalog_sha256'],older_count=v['retention_preview']['older_count'],physical_delete_enabled=False)))
if __name__=='__main__':main()

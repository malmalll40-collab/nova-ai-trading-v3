"""Read-only 2016–2023 annual KRX rebound replay; distinct from the recent cohort.
Pins hashes observed during local verification. No raw data committed or transferred.
Market/stock session agreement is not independent exchange calendar verification.
"""
import argparse,gzip,hashlib,json,zipfile,math
from pathlib import Path
from collections import defaultdict
import pandas as pd
from nova_rebound_entry_research import (MARKETS,COLS,NAMES,METHODS,require,file_sha,panel,
                                          market_states,segments,replay_segment,empty,summarize)
from nova_rebound_stability import StabilityAudit

PINS={
'2016':'a3198915e5c66163e47846497e9ad15be9fca2083e8cf67ec64d62365d3d5e41',
'2017':'22794e29f4ad1051f205ff9c4ccf05869187cc8cc9d148a127e924f1801d9f2f',
'2018':'47fc2e57d58180f3e64ed3752d24e26145d0314c75239b318378a680de0c827d',
'2019':'9efbe074a08b8e22bc397d397967452dca7b9aa6db77e92829133138d098112a',
'2020':'d8bb8e8f56047c0c349768eaf1341d0dec55a9d3848096a5d267cc9d52f66c10',
'2021':'f5b73676435581d1ee6499f9e65928e5d2682632a4a0a56459b640f8546a5f94',
'2022':'43b1d0b10f5695b23be653a15c11eca5c26fe86d31ad24d51af34c4809465c1a',
'2023':'367ad0fcb029a6cdfa5f54170d6654971286f9362725a076b5813cb717dad993'}
SERVICES=MARKETS+('KOSPI_INDEX','KOSDAQ_INDEX')

def member(meta,blob,year):
    s,d=meta['service'],meta['day']
    require(s in SERVICES and d.startswith(year) and '20161128'<=d<='20231124'
            and meta['file']==f'{s}/{d}.json.gz','MEMBER_IDENTITY')
    require(hashlib.sha256(blob).hexdigest()==meta['sha256'],'MEMBER_HASH')
    import io
    with gzip.GzipFile(fileobj=io.BytesIO(blob)) as f:raw=f.read(12*1024*1024+1)
    require(len(raw)<=12*1024*1024,'MEMBER_LIMIT')
    p=json.loads(raw);rows=p['OutBlock_1']
    require(p['service']==s and p['day']==d and isinstance(rows,list)
            and len(rows)==meta['rows'] and all(r['BAS_DD']==d for r in rows),'ROW_IDENTITY')
    if s in MARKETS:
        ids=[r['ISU_CD'] for r in rows]
        require(len(ids)==len(set(ids)) and all(r['MKT_NM']==s for r in rows),'STOCK_IDENTITY')
    return rows

def index_close(rows,market):
    target='코스피' if market=='KOSPI' else '코스닥'
    r=[r for r in rows if r['IDX_NM'] in (target,market)]
    require(len(r)==1,'INDEX_IDENTITY')
    v=float(r[0]['CLSPRC_IDX'].replace(',',''))
    require(math.isfinite(v) and v>0,'INDEX_CLOSE')
    return v

def load(root,*,panel_size=100,panel_offset=0):
    rows=defaultdict(list);dates=defaultdict(set);idx=defaultdict(dict);codes={};seen=set();counts=defaultdict(int)
    for year,h in PINS.items():
        p=Path(root)/f'NOVA_KRX_{year}.zip'
        require(file_sha(p)==h,'ARCHIVE_HASH')
        with zipfile.ZipFile(p) as z:
            m=json.loads(z.read('manifest.json'));items=m['items']
            require(m['year']==year and m['format']=='nova-krx-daily-json-gzip-v1'
                    and not m['missing_requests'] and len(items)==m['expected_requests'],'MANIFEST')
            require(len(z.namelist())==len(set(z.namelist())) and set(z.namelist())=={'manifest.json'}|{x['file'] for x in items},'INVENTORY')
            for x in sorted(items,key=lambda x:(x['day'],x['service'])):
                s,d=x['service'],x['day']
                if s=='ETF':continue
                require((s,d) not in seen,'DUPLICATE_MEMBER');seen.add((s,d))
                rr=member(x,z.read(x['file']),year);counts[s]+=len(rr)
                if not rr:continue
                if s in MARKETS:
                    dates[s].add(d)
                    if s not in codes:
                        codes[s]=set(panel([r['ISU_CD'] for r in rr],panel_size,panel_offset))
                        require(d=='20161128' and len(codes[s])==panel_size,'PANEL')
                    rows[s].extend(tuple(r[k] for k in COLS) for r in rr if r['ISU_CD'] in codes[s])
                else:
                    market=s.removesuffix('_INDEX');idx[market][d]=index_close(rr,market)
    days=sorted(dates['KOSPI'])
    require(len(seen)==7300 and counts['KOSPI']==1576507 and counts['KOSDAQ']==2454408
            and counts['KOSPI_INDEX']==85500 and counts['KOSDAQ_INDEX']==63929,'SOURCE_TOTAL')
    require(len(days)==1721 and days[0]=='20161128' and days[-1]=='20231124'
            and dates['KOSPI']==dates['KOSDAQ']==set(idx['KOSPI'])==set(idx['KOSDAQ']),'CALENDAR')
    index=pd.DataFrame([dict(day=d,market=m,close=idx[m][d]) for m in MARKETS for d in days])
    return days,index,{m:pd.DataFrame(rows[m],columns=NAMES) for m in MARKETS},dict(counts)

def audit(root,*,panel_size=100,panel_offset=0):
    days,index,frames,counts=load(root,panel_size=panel_size,panel_offset=panel_offset)
    states=market_states(index,days);reports={};stability=StabilityAudit(days)
    for market in MARKETS:
        f=frames[market];stats=defaultdict(empty);used=set()
        for g in segments(f,days):
            replay_segment(g,states[market],stats,used,observe=stability.observer(market))
        b,r,c=[stats[(k,'all')] for k in METHODS]
        require(b['eligible']==r['eligible']==c['eligible'] and b['signals']+r['signals']==c['signals']
                and b['captured']+r['captured']==c['captured'],'MATCHED_OPPORTUNITIES')
        reports[market]=dict(panel_symbols=panel_size,eligible_symbols=len(used),raw_rows=len(f),
            results={m+'_'+y:summarize(q) for (m,y),q in stats.items()})
    return dict(state='ANNUAL_REBOUND_RESEARCH_ONLY',sessions=len(days),first_day=days[0],last_day=days[-1],
        raw_counts=counts,markets=reports,panel_size_per_market=panel_size,panel_offset=panel_offset,disjoint_from_first_100=panel_offset==100,stability=stability.report(reports),separate_recent_cohort=True,
        calendar_independently_verified=False,independent_holdout=False,signal_authorized=False,
        orders_enabled=False,provider_calls=0,db_write=False)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--root',required=True);p.add_argument('--panel-size',type=int,choices=(30,100),default=100)
    p.add_argument('--panel-offset',type=int,choices=(0,100),default=0)
    a=p.parse_args();print(json.dumps(audit(a.root,panel_size=a.panel_size,panel_offset=a.panel_offset),allow_nan=False))

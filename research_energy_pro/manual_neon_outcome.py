"""Manual read-only Neon outcome adapter. No schedule, writes, API orders or activation."""
import argparse, json, os
from datetime import date, datetime
from research_energy_pro.cloud_runner import conn, identity, verify_snapshot, EXPECTED, KST
from research_energy_pro.manual_outcome import evaluate, verify_draft

def bar_map(stocks, days, codes):
    """Retain only eligible actual KRX bars; invalidate market transition days."""
    out={};last={}
    for day in days:
        for r in stocks[day]:
            code=r['ISU_CD']
            if code not in codes:continue
            old=last.get(code);last[code]=r['market']
            if old is not None and old!=r['market']:continue
            if r['MKTCAP']!=r['TDD_CLSPRC']*r['LIST_SHRS']:continue
            key=(day,code)
            if key in out:raise ValueError('duplicate bar')
            out[key]=dict(open=r['TDD_OPNPRC'],high=r['TDD_HGPRC'],low=r['TDD_LWPRC'],close=r['TDD_CLSPRC'],
                          delta=r['CMPPREVDD_PRC'],shares=r['LIST_SHRS'],volume=r['ACC_TRDVOL'])
    return out

def run(dsn,as_of):
    if as_of not in EXPECTED or as_of>='20261231' or date.fromisoformat(as_of)>=datetime.now(KST).date():
        raise ValueError('explicit completed configured session required')
    with conn(dsn,'nova_research') as c:
        identity(c,'nova_research')
        drafts=c.execute('SELECT day,payload,sha256 FROM nova_energy_pro_draft.daily_draft WHERE day<=%s ORDER BY day',(date.fromisoformat(as_of).isoformat(),)).fetchall()
        if not drafts:return dict(status='NO_DRAFTS',draft_count=0,prospective_receipt=False,orders_enabled=False)
        parsed=[];codes=set()
        for day,body,digest in drafts:
            payload=json.loads(body);s=verify_draft(payload,digest)
            if s['day']!=day.strftime('%Y%m%d') or s['day'] not in EXPECTED or s['day']<='20261130':raise ValueError('draft day')
            codes.update(s['atr']);parsed.append((payload,digest))
        first=parsed[0][0]['selection']['day'];days=EXPECTED[EXPECTED.index(first):EXPECTED.index(as_of)+1]
        stocks={}
        for day in days:
            iso=date.fromisoformat(day).isoformat()
            m=c.execute('SELECT digest FROM nova_volume_stage.snapshot WHERE day=%s',(iso,)).fetchone()
            if not m:raise ValueError('missing expected snapshot')
            s=c.execute('SELECT code,market,payload FROM nova_volume_stage.stock WHERE day=%s ORDER BY market,code',(iso,)).fetchall()
            i=c.execute('SELECT market,payload FROM nova_volume_stage.market_index WHERE day=%s ORDER BY market',(iso,)).fetchall()
            stocks[day],_=verify_snapshot(day,m[0],s,i)
    bars=bar_map(stocks,days,codes)
    results=[evaluate(p,h,days,bars) for p,h in parsed]
    return dict(status='EXPLORATORY_UNANCHORED_ONLY',draft_count=len(parsed),as_of=as_of,calendar_verified=False,inventory_verified=False,
                prospective_receipt=False,orders_enabled=False,results=results)

def summary(report):
    out={k:v for k,v in report.items() if k!='results'}
    if 'results' not in report:return out
    result={}
    for k in ('atr','energy','pro','exploratory_pair'):
        result[k]={}
        for h in (5,10,20):
            for fee in (60,30):
                rows=[x for r in report['results'] for x in r['strategies'][k] if x['horizon']==h and x['fee_bps_per_side']==fee]
                known=[x for x in rows if x['state']=='KNOWN'];pending=sum(x['state']=='PENDING' for x in rows)
                unknown=len(rows)-len(known)-pending;n=len(known)+unknown
                result[k][f'{h}d_{fee}bps']=dict(selected=len(rows),known=len(known),pending=pending,unknown=unknown,
                    clean=sum(x['clean'] for x in known),risk=sum(x['adverse'] for x in known)+unknown,
                    eligible_denominator=n,known_mean_pct=sum(x['net_pct'] for x in known)/len(known) if known else None)
    out['strategies']=result
    return out

def self_test():
    s=dict(ISU_CD='000001',market='KOSPI',MKTCAP=100000,TDD_CLSPRC=100,LIST_SHRS=1000,TDD_OPNPRC=100,TDD_HGPRC=110,TDD_LWPRC=90,CMPPREVDD_PRC=0,ACC_TRDVOL=100)
    d=['20261201','20261202','20261203'];b=bar_map({d[0]:[s],d[1]:[dict(s,market='KOSDAQ')],d[2]:[dict(s,market='KOSDAQ',MKTCAP=1)]},d,{'000001'})
    assert list(b)==[(d[0],'000001')]
    assert summary(dict(status='NO_DRAFTS',draft_count=0))==dict(status='NO_DRAFTS',draft_count=0)
    print('MANUAL_NEON_OUTCOME_SYNTHETIC_OK')

def main():
    p=argparse.ArgumentParser();p.add_argument('--as-of');p.add_argument('--self-test',action='store_true');a=p.parse_args()
    if a.self_test:self_test();return
    if not a.as_of:p.error('explicit --as-of YYYYMMDD required')
    try:
        print(json.dumps(summary(run(os.environ['NOVA_VOLUME_RESEARCH_DSN'],a.as_of)),allow_nan=False))
    except Exception as e:
        print('BLOCKED:',type(e).__name__);raise SystemExit(1) from None
if __name__=='__main__':main()

"""Disposable PostgreSQL integration. No real broker calls."""
from datetime import datetime,timedelta
import psycopg
from unittest.mock import patch
from krx_publication import KST
from nova_kiwoom_sector_risk_research import META
import nova_kiwoom_on_demand as demand
import nova_kiwoom_chart_stream as chart
DB='postgresql://nova_ci:local_ci_only@127.0.0.1:5432/neondb'
S='247540.KQ'
def main():
    today=datetime.now(KST).date();asof=today-timedelta(days=1)
    assert demand.claim(DB,today,S,asof)=='CLAIMED'
    assert demand.claim(DB,today,'000660.KS',asof)=='BUSY'
    reports={k:dict(META,kind=k,symbol=S,state='QUERY_OR_VALIDATION_FAILED',reason='TEST') for k in demand.KINDS}
    digest=demand.store(DB,today,S,asof,reports,('ci-secret-unique',))
    q=demand.read(DB,S,datetime.now(KST))
    assert q['state']=='STORED_RESEARCH_ONLY' and q['reports']==reports and not demand.complete_cache(q,asof)
    with psycopg.connect(DB) as db:
        assert db.execute(f'SELECT digest FROM {demand.TABLE} WHERE day=%s AND symbol=%s',(today,S)).fetchone()==(digest,)
    assert demand.claim(DB,today,S,asof)=='ALREADY_CLAIMED'
    assert demand.claim(DB,today,'000660.KS',asof)=='CLAIMED'
    demand.mark_failed(DB,today,'000660.KS')
    assert demand.claim(DB,today,'000660.KS',asof)=='ALREADY_CLAIMED'
    ticket,state=chart.admit(DB,S,datetime.now(KST))
    assert ticket and state=='CLAIMED'
    assert chart.admit(DB,'000660.KS',datetime.now(KST))==(None,'BUSY')
    chart.release(DB,ticket)
    assert chart.admit(DB,S,datetime.now(KST))==(None,'COOLDOWN')
    with patch.object(chart,'MAX_DAILY_ATTEMPTS',1):
        assert chart.admit(DB,S,datetime.now(KST))==(None,'DAILY_BUDGET')
    print('KIWOOM_ADMISSION_POSTGRES_PASS: commit/readback, durable duplicate and active guards, cross-connection cooldown, daily limit')
if __name__=='__main__':main()

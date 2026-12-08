"""Disposable CI PostgreSQL integration. No real broker or production DB.
Uses the production claim, persist and postcommit verification functions.
"""
from datetime import datetime,timedelta
import hashlib
import json
from unittest.mock import patch
import psycopg
from krx_publication import KST
import nova_kiwoom_auth_probe as probe
import nova_kiwoom_evidence_bundle as evidence
import nova_kiwoom_native_evidence_store as store
import nova_kiwoom_strength_chart as chart
import nova_kiwoom_forward_outcomes as forward
from types import SimpleNamespace

ADMIN='postgresql://nova_ci:local_ci_only@127.0.0.1:5432/nova_ci'
DB='postgresql://nova_ci:local_ci_only@127.0.0.1:5432/neondb'
CREDS=('ci-app-key-unique','ci-secret-key-unique','ci-token-unique')

def rejects(fn,reason):
    try:fn()
    except ValueError as exc:assert str(exc)==reason,(str(exc),reason)
    else:raise AssertionError('Unexpected success: '+reason)

def main():
    with psycopg.connect(ADMIN,autocommit=True) as c:
        if not c.execute("SELECT 1 FROM pg_database WHERE datname='neondb'").fetchone():
            c.execute('CREATE DATABASE neondb')
    today=datetime.now(KST).date()
    days=sorted(d for n in range(1,15) if (d:=today-timedelta(days=n)).weekday()<5)[-5:]
    # Fixture calendar; SQL transactions and clock checks are real.
    original=evidence.ADAPTERS['strength']
    with patch.dict(evidence.ADAPTERS,{'strength':(lambda *a:({'stk_cd':'005930'},days),*original[1:])}):
        def bundle(extra=None):
            finish=datetime.now(KST)
            raw={'return_code':0,'cntr_str_daly':[{'dt':d.strftime('%Y%m%d'),'cntr_str':str(100+i)} for i,d in enumerate(days)]}
            raw.update(extra or {})
            return evidence.normalized('strength','005930.KS',finish,finish,json.dumps(raw).encode())
        def save(b,dsn=DB):
            return store.persist(dsn,b,now=datetime.now(KST),credentials=CREDS)
        assert probe.claim(DB,today-timedelta(days=1))
        rejects(lambda:save(bundle(),ADMIN),'DB_SCOPE')
        rejects(lambda:save(bundle()),'CLAIM_OR_CLOCK')
        with psycopg.connect(DB) as c:
            assert c.execute('SELECT to_regclass(%s)',(store.TABLE,)).fetchone()==(None,)
        assert chart.read(DB,symbol=chart.SYMBOL,now=datetime.now(KST))['state']=='NO_EVIDENCE'
        assert forward.read(DB,datetime.now(KST))['state']=='NO_EVIDENCE'
        assert probe.claim(DB,today)
        assert not probe.claim(DB,today)
        with psycopg.connect(DB) as c:
            original_claim=c.execute('SELECT claimed_at FROM public.nova_kiwoom_auth_probe_v1 WHERE day=%s',(today,)).fetchone()
        assert not probe.claim_strength_extra(DB,today-timedelta(days=1))
        assert probe.claim_strength_extra(DB,today)
        assert not probe.claim_strength_extra(DB,today)
        with psycopg.connect(DB) as c:
            assert c.execute('SELECT claimed_at FROM public.nova_kiwoom_auth_probe_v1 WHERE day=%s',(today,)).fetchone()==original_claim
            assert c.execute(f'SELECT count(*) FROM {probe.EXTRA_TABLE} WHERE day=%s',(today,)).fetchone()==(1,)
        b=bundle()
        with psycopg.connect(DB) as lock:
            lock.execute('SELECT pg_advisory_xact_lock(%s)',(store.LOCK,))
            rejects(lambda:save(b),'STORE_BUSY')
        with patch.object(store,'DB_GUARD',1):
            rejects(lambda:save(b),'STORAGE_GUARD')
        rejects(lambda:save(bundle({'access_token':'unexpected'})),'UNEXPECTED_PRIVATE_FIELD')
        with patch.object(probe,'EXTRA_DATE',today):
            q=store.persist(DB,b,now=datetime.now(KST),credentials=CREDS,supplemental=True)
        assert q['state']=='EVIDENCE_READBACK_OK' and q['evidence_stored'] is True
        assert q['signal_authorized'] is False and q['historical_availability_verified'] is False
        projection=chart.read(DB,symbol=chart.SYMBOL,now=datetime.now(KST))
        assert projection['state']=='STORED_RESEARCH_ONLY' and projection['latest_native_strength']=='104'
        assert projection['provider_calls']==0 and 'response_b64' not in projection
        sessions=sorted(d for n in range(-10,21) if (d:=today+timedelta(days=n)).weekday()<5)
        cal=SimpleNamespace(session_open=lambda s:SimpleNamespace(to_pydatetime=lambda:datetime.fromisoformat(s).replace(hour=9,tzinfo=KST)))
        with patch.object(forward,'get_krx_calendar',return_value=cal),patch.object(forward,'get_krx_session_dates',return_value=sessions),patch.object(forward,'publication_scope',return_value=(sessions,[],[])):
            audit=forward.read(DB,datetime.now(KST))
        assert audit['observations']==1 and audit['matured']==0
        assert audit['comparison']['counts']['OUTCOME_NOT_YET_PUBLISHED']==1
        assert audit['rows'][0]['state']=='OUTCOME_NOT_YET_PUBLISHED'
        assert not audit['performance_established'] and not audit['signal_authorized']
        rejects(lambda:save(b),'IMMUTABLE_DAY_EXISTS')
        with patch.object(store,'MAX_ROWS',1):
            rejects(lambda:save(b),'PILOT_CAP')
        with psycopg.connect(DB) as c:
            rows=c.execute(f'SELECT day,kind,digest,body,stored_at FROM {store.TABLE}').fetchall()
            assert len(rows)==1
            day,kind,digest,body,stored_at=rows[0]
            assert day==today and kind=='strength'
            assert hashlib.sha256(bytes(body)).hexdigest()==digest==q['evidence_sha256']
            assert json.loads(bytes(body))==b
            assert evidence.verify(json.loads(bytes(body)),cutoff=stored_at)['sessions']==5
    print('KIWOOM_NATIVE_EVIDENCE_POSTGRES_PASS: real commit/readback, missing and duplicate claim, lock, DB scope, storage cap, credential rejection, immutable replay')
if __name__=='__main__':main()

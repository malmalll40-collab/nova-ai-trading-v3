"""CI-only integration: execute the real bounded KIS observation SQL."""
import hashlib
import json
import os
import psycopg
from nova_hybrid_archive_preview import read_observations, LIMIT, RAW_LIMIT

DAY='2026-12-04'

def obs(symbol,key,close=110,day=DAY):
    p=dict(symbol=symbol,day=day,basis='KIS_REGULAR_MINUTE',fingerprint=key,
           ohlcv=dict(Open=100,High=120,Low=90,Close=close,Volume=1000))
    raw=json.dumps(p)
    return hashlib.sha256(raw.encode()).hexdigest(),key,raw

def main():
    dsn=os.environ['NOVA_TEST_POSTGRES_DSN']
    if dsn!='postgresql://nova_ci:local_ci_only@127.0.0.1:5432/nova_ci':
        raise ValueError('CI_ONLY')
    with psycopg.connect(dsn) as db,db.cursor() as cur:
        cur.execute('SELECT current_database(),current_user')
        assert cur.fetchone()==('nova_ci','nova_ci')
        cur.execute('CREATE TABLE public.nova_kis_regular_v542 (id text PRIMARY KEY,lookup_key text,payload text)')
        rows=[obs('005930.KS','a'*64),obs('005930.KS','b'*64,111),
              obs('000660.KS','c'*64),obs('000660.KS','d'*64),
              obs('123456.KS-extra','e'*64),obs('000001.KQ','f'*64,day='2026-12-03')]
        cur.executemany('INSERT INTO public.nova_kis_regular_v542 VALUES (%s,%s,%s)',rows)
        ready,conflicts=read_observations(cur,DAY)
        assert set(ready)=={'000660.KS'} and conflicts==['005930.KS']
        # More than LIMIT distinct symbols: deterministic symbol selection,
        # never truncate a selected symbol's revisions before conflict checking.
        rows=[obs(f'{i:06d}.KQ',f'{i+1000:064x}') for i in range(100,100+LIMIT+2)]
        cur.executemany('INSERT INTO public.nova_kis_regular_v542 VALUES (%s,%s,%s)',rows)
        ready,conflicts=read_observations(cur,DAY)
        assert len(ready)==LIMIT and not conflicts
        assert set(ready)=={f'{i:06d}.KQ' for i in range(100,100+LIMIT)}
        rows=[obs('000100.KQ',f'{i+10000:064x}') for i in range(RAW_LIMIT+1)]
        cur.executemany('INSERT INTO public.nova_kis_regular_v542 VALUES (%s,%s,%s)',rows)
        try:read_observations(cur,DAY)
        except ValueError as exc:assert str(exc)=='OBSERVATION_LIMIT'
        else:raise AssertionError('truncated revision set accepted')
        db.rollback()
    print('Hybrid archive PostgreSQL PASS: real SQL, exact symbol/date, conflicts, caps')

if __name__=='__main__':
    main()

"""Opt-in bounded server-side Kiwoom evidence store for the existing one-shot probe.
No automatic polling, order access, signal promotion, or historical availability claim.
Only Samsung, one immutable observation per claimed KST day, at most 12 rows.
"""
from datetime import datetime
import base64
import hashlib
import json
from krx_publication import local,KST
from nova_kiwoom_evidence_bundle import verify,decode,VERSION

TABLE='public.nova_kiwoom_native_evidence_v1'
LOCK=601576229
MAX_ROWS=12
MAX_ENVELOPE_BYTES=1500000
DB_GUARD=350*1024*1024
HEADROOM=16*1024*1024

def prepare(bundle,*,now,credentials):
    report=verify(bundle,cutoff=now)
    observed=local(datetime.fromisoformat(bundle['observed_at']))
    if report['symbol']!='005930.KS' or bundle['kind'] not in ('strength','investor') or observed.date()!=local(now).date() or not 0<=(local(now)-observed).total_seconds()<=120:
        raise ValueError('PILOT_SCOPE')
    raw=base64.b64decode(bundle['response_b64'],validate=True)
    decoded=decode(raw)
    canonical=json.dumps(decoded,ensure_ascii=False,allow_nan=False,sort_keys=True)
    # Check both exact bytes and decoded JSON (including escaped characters).
    for secret in credentials:
        if not isinstance(secret,str) or not secret:raise ValueError('CREDENTIAL_GUARD')
        if secret.encode() in raw or secret in canonical:raise ValueError('CREDENTIAL_ECHO')
    def walk(value):
        if isinstance(value,dict):
            for key,item in value.items():
                if key.lower() in ('token','access_token','refresh_token','appkey','secretkey','authorization','account_no','acnt_no'):
                    raise ValueError('UNEXPECTED_PRIVATE_FIELD')
                walk(item)
        elif isinstance(value,list):
            for item in value:walk(item)
    walk(decoded)
    body=json.dumps(bundle,ensure_ascii=False,allow_nan=False,sort_keys=True,separators=(',',':')).encode()
    if len(body)>MAX_ENVELOPE_BYTES:raise ValueError('ENVELOPE_LIMIT')
    return observed,body,hashlib.sha256(body).hexdigest()

def persist(dsn,bundle,*,now,credentials,extra_claim=False):
    import psycopg
    observed,body,digest=prepare(bundle,now=now,credentials=credentials)
    def guard(c):
        c.execute("SET LOCAL statement_timeout='5s'")
        c.execute("SET LOCAL lock_timeout='3s'")
        if c.execute('SELECT current_database()').fetchone()!=('neondb',):raise ValueError('DB_SCOPE')
    with psycopg.connect(dsn,connect_timeout=5) as c:
        guard(c)
        if c.execute('SELECT pg_try_advisory_xact_lock(%s)',(LOCK,)).fetchone()!=(True,):raise ValueError('STORE_BUSY')
        claimed=c.execute('SELECT claimed_at,clock_timestamp() FROM public.nova_kiwoom_auth_probe_v1 WHERE day=%s',(observed.date(),)).fetchone()
        if not claimed or not claimed[0]<=observed<=claimed[1] or (claimed[1]-observed).total_seconds()>120:raise ValueError('CLAIM_OR_CLOCK')
        if extra_claim:
            from nova_kiwoom_auth_probe import EXTRA_DAY,EXTRA_TABLE
            if observed.date()!=EXTRA_DAY or bundle['kind']!='strength':raise ValueError('EXTRA_SCOPE')
            extra=c.execute(f'SELECT claimed_at FROM {EXTRA_TABLE} WHERE day=%s',(observed.date(),)).fetchone()
            if not extra or not claimed[0]<=extra[0]<=observed:raise ValueError('EXTRA_CLAIM_OR_CLOCK')
        if c.execute('SELECT pg_database_size(current_database())').fetchone()[0]+len(body)+HEADROOM>DB_GUARD:raise ValueError('STORAGE_GUARD')
        c.execute(f"""CREATE TABLE IF NOT EXISTS {TABLE} (
            day date PRIMARY KEY, kind text NOT NULL CHECK(kind IN ('strength','investor')),
            observed_at timestamptz NOT NULL, digest text NOT NULL CHECK(length(digest)=64),
            body bytea NOT NULL CHECK(octet_length(body)<=1500000),
            stored_at timestamptz NOT NULL DEFAULT clock_timestamp())""")
        if c.execute(f'SELECT count(*) FROM {TABLE}').fetchone()[0]>=MAX_ROWS:raise ValueError('PILOT_CAP')
        row=c.execute(f'INSERT INTO {TABLE}(day,kind,observed_at,digest,body) VALUES(%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING RETURNING day',
                      (observed.date(),bundle['kind'],observed,digest,body)).fetchone()
        if row is None:raise ValueError('IMMUTABLE_DAY_EXISTS')
    with psycopg.connect(dsn,connect_timeout=5) as c:
        guard(c)
        got=c.execute(f'SELECT kind,observed_at,digest,body,stored_at FROM {TABLE} WHERE day=%s',(observed.date(),)).fetchone()
        if not got or got[0]!=bundle['kind'] or got[1]!=observed or got[2]!=digest or bytes(got[3])!=body or got[4]<observed:
            raise ValueError('READBACK_MISMATCH')
        verify(json.loads(bytes(got[3])),cutoff=got[4])
    return dict(state='EVIDENCE_READBACK_OK',evidence_stored=True,evidence_sha256=digest,
                observed_at=observed.isoformat(),independent_provenance_verified=False,
                historical_availability_verified=False,signal_authorized=False,orders_enabled=False)

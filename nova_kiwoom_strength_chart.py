"""Read-only projection of the immutable Samsung Kiwoom strength pilot.
No broker calls, writes, schema creation, raw response exposure, or signals.
Only the latest stored observation is displayed; no historical replay claim.
"""
from datetime import datetime
import hashlib,json
from krx_publication import local
from nova_kiwoom_native_evidence_store import TABLE,MAX_ENVELOPE_BYTES
from nova_kiwoom_evidence_bundle import verify

SYMBOL='005930.KS'
VERSION='NOVA-KIWOOM-STRENGTH-CHART-V1'

def empty(state):
    return dict(version=VERSION,state=state,symbol=SYMBOL,provider='KIWOOM',
                series=[],research_only=True,signal_authorized=False,orders_enabled=False,
                scope_verified=False,unit_verified=False,historical_availability_verified=False,
                provider_calls=0)

def project(row,*,now):
    if row is None:return empty('NO_EVIDENCE')
    day,kind,observed,digest,body,stored,claimed=row
    if body is None:raise ValueError('ENVELOPE_LIMIT')
    body=bytes(body)
    if not 0<len(body)<=MAX_ENVELOPE_BYTES or hashlib.sha256(body).hexdigest()!=digest:
        raise ValueError('DIGEST')
    if kind!='strength' or claimed is None or local(observed).date()!=day or not claimed<=observed<=stored<=now:
        raise ValueError('OBSERVATION_SCOPE')
    bundle=json.loads(body)
    report=verify(bundle,cutoff=stored)
    if bundle['kind']!=kind or datetime.fromisoformat(bundle['observed_at'])!=observed or report['symbol']!=SYMBOL:
        raise ValueError('IDENTITY')
    # Only explicitly selected derived fields leave this module.
    out=empty('STORED_RESEARCH_ONLY')
    out.update(asof=report['asof'],observed_at=local(observed).isoformat(),
               stored_at=local(stored).isoformat(),sessions=report['sessions'],
               series=[dict(day=r['day'],native_strength=r['native_strength']) for r in report['series']],
               latest_native_strength=report['latest_native_strength'],
               mean5_native_strength=report['mean5_native_strength'],
               change5_native_points=report['change5_native_points'],integrity_verified=True)
    return out

def read(dsn,*,symbol,now):
    if symbol!=SYMBOL:raise ValueError('SYMBOL')
    now=local(now)
    if not dsn:raise ValueError('DB_CONFIG')
    import psycopg
    with psycopg.connect(dsn,connect_timeout=5) as c:
        c.execute('SET TRANSACTION READ ONLY')
        c.execute("SET LOCAL statement_timeout='4s'")
        c.execute("SET LOCAL lock_timeout='2s'")
        if c.execute('SELECT current_database()').fetchone()!=('neondb',):raise ValueError('DB_SCOPE')
        if c.execute('SELECT to_regclass(%s)',(TABLE,)).fetchone()==(None,):
            return empty('NO_EVIDENCE')
        row=c.execute(f"""SELECT e.day,e.kind,e.observed_at,e.digest,CASE WHEN octet_length(e.body)<=%s THEN e.body ELSE NULL END,e.stored_at,COALESCE((to_jsonb(a)->>'extra_strength_claimed_at')::timestamptz,a.claimed_at)
           FROM {TABLE} e LEFT JOIN public.nova_kiwoom_auth_probe_v1 a ON a.day=e.day
           WHERE e.kind='strength'
           ORDER BY e.day DESC LIMIT 1""",(MAX_ENVELOPE_BYTES,)).fetchone()
        return project(row,now=now)

"""Read-only early pilot readiness. No API calls, lease recovery, writes or scheduling."""
import os
from datetime import datetime
from nova_early_kis_daily import KST
from nova_early_kis_transport import PILOT_DAY
from nova_v578_kis_telemetry import KIS_LOAD

def assess(*,gate,enabled,configured,cap,foreground,research,legacy,undispatched,dispatch_unknown,slots,observations,now):
    counts=(foreground,research,legacy,undispatched,dispatch_unknown,slots,observations)
    if any(type(x) is not int or x<0 for x in counts) or legacy+undispatched+dispatch_unknown!=research or slots>2 or observations>4*slots:
        raise ValueError('invalid counts')
    blockers=[]
    if not enabled:blockers.append('SHARED_ROLLOUT_OFF')
    if not gate:blockers.append('SHARED_GATE_NOT_INSTALLED')
    if not configured:blockers.append('KIS_NOT_CONFIGURED')
    if cap!=3:blockers.append('POLICY_MISMATCH')
    if foreground or research:blockers.append('UNFINISHED_RESERVATIONS')
    if now.astimezone(KST).date()!=PILOT_DAY:blockers.append('OUTSIDE_PILOT_DATE')
    blockers.extend(['PILOT_RUNTIME_NOT_CONNECTED','ACCOUNT_QUOTA_NOT_INDEPENDENTLY_VERIFIED'])
    return dict(state='BLOCKED_RESEARCH_ONLY',gate_installed=gate,shared_rollout_enabled=enabled,kis_configured=configured,policy_cap=cap,
        unfinished_foreground=foreground,unfinished_research=research,legacy_unknown_research=legacy,
        undispatched_research=undispatched,dispatched_unconfirmed_research=dispatch_unknown,claimed_slots=slots,observations=observations,
        blockers=blockers,execution_authorized=False,provider_calls=0,orders_enabled=False)

def probe(dsn):
    try:
        import psycopg
        with psycopg.connect(dsn,connect_timeout=5) as db,db.cursor() as c:
            c.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
            c.execute("SET LOCAL statement_timeout='5s'")
            c.execute('SELECT current_database()')
            if c.fetchone()!=('neondb',):raise ValueError('db')
            c.execute("SELECT (SELECT cap FROM public.nova_kis_shared_policy_v1 WHERE singleton=1),count(*) FILTER(WHERE finished_at IS NULL AND kind='foreground'),count(*) FILTER(WHERE finished_at IS NULL AND kind='research'),count(*) FILTER(WHERE finished_at IS NULL AND kind='research' AND research_claimed_at IS NULL),count(*) FILTER(WHERE finished_at IS NULL AND kind='research' AND research_claimed_at IS NOT NULL AND research_dispatched_at IS NULL),count(*) FILTER(WHERE finished_at IS NULL AND kind='research' AND research_claimed_at IS NOT NULL AND research_dispatched_at IS NOT NULL),(SELECT count(*) FROM nova_early_kis_v1.slot),(SELECT count(*) FROM nova_early_kis_v1.observation) FROM public.nova_kis_shared_quota_v1")
            cap,f,r,l,u,d,s,o=c.fetchone()
        return assess(gate=KIS_LOAD.shared_gate_installed(),enabled=os.getenv('NOVA_RESEARCH_ACTIVATION')=='1',configured=bool(os.getenv('KIS_APP_KEY','').strip() and os.getenv('KIS_APP_SECRET','').strip()),cap=cap,foreground=f,research=r,legacy=l,undispatched=u,dispatch_unknown=d,slots=s,observations=o,now=datetime.now(KST))
    except Exception:return dict(state='READINESS_UNAVAILABLE',execution_authorized=False,provider_calls=0,orders_enabled=False)

def self_test():
    from nova_v578_kis_telemetry import LocalTelemetry
    t=LocalTelemetry();assert not t.shared_gate_installed()
    t.install_shared_gate(object());assert t.shared_gate_installed()
    x=dict(gate=False,enabled=False,configured=True,cap=3,foreground=2,research=1,legacy=1,undispatched=0,dispatch_unknown=0,slots=0,observations=0,now=datetime(2026,12,6,14,tzinfo=KST))
    q=assess(**x);assert 'SHARED_GATE_NOT_INSTALLED' in q['blockers'] and 'UNFINISHED_RESERVATIONS' in q['blockers'] and not q['execution_authorized']
    q=assess(**dict(x,gate=True,enabled=True,foreground=0,research=0,legacy=0,now=datetime(2026,12,7,16,tzinfo=KST)))
    assert q['blockers']==['PILOT_RUNTIME_NOT_CONNECTED','ACCOUNT_QUOTA_NOT_INDEPENDENTLY_VERIFIED']
    try:assess(**dict(x,observations=1))
    except ValueError:pass
    else:raise AssertionError('invalid coverage')
    print('EARLY_KIS_READINESS_SYNTHETIC_OK')
if __name__=='__main__':self_test()

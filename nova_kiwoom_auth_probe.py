"""Single-attempt Kiwoom auth and public program-history connectivity probe.
No orders, balance queries, token persistence, raw response logs or auto retry.
"""
from datetime import date,datetime
import os
from nova_kiwoom_program_pilot import issue_token,post,PROGRAM_PATH,API_ID,plan,native_summary,DAILY_PATH,DAILY_API_ID
from krx_publication import KST

def claim(dsn,day):
    import psycopg
    with psycopg.connect(dsn,connect_timeout=5) as c:
        c.execute("SET LOCAL statement_timeout='5s'")
        c.execute("SET LOCAL lock_timeout='3s'")
        if c.execute('SELECT current_database()').fetchone()!=('neondb',):raise ValueError('DB_SCOPE')
        c.execute('CREATE TABLE IF NOT EXISTS public.nova_kiwoom_auth_probe_v1 (day date PRIMARY KEY, claimed_at timestamptz NOT NULL DEFAULT now())')
        row=c.execute('INSERT INTO public.nova_kiwoom_auth_probe_v1(day) VALUES(%s) ON CONFLICT DO NOTHING RETURNING day',(day,)).fetchone()
    return row is not None

EXTRA_DATE=date(2026,12,8)
EXTRA_TABLE='public.nova_kiwoom_strength_extra_claim_v1'

def claim_strength_extra(dsn,day):
    # Separate immutable receipt; never delete or reset the ordinary daily claim.
    import psycopg
    from nova_kiwoom_native_evidence_store import TABLE,DB_GUARD,HEADROOM
    with psycopg.connect(dsn,connect_timeout=5) as c:
        c.execute("SET LOCAL statement_timeout='5s'")
        c.execute("SET LOCAL lock_timeout='3s'")
        if c.execute('SELECT current_database()').fetchone()!=('neondb',):raise ValueError('DB_SCOPE')
        if c.execute("SELECT (clock_timestamp() AT TIME ZONE 'Asia/Seoul')::date").fetchone()!=(day,):return False
        if not c.execute('SELECT 1 FROM public.nova_kiwoom_auth_probe_v1 WHERE day=%s',(day,)).fetchone():return False
        if c.execute('SELECT pg_database_size(current_database())').fetchone()[0]+HEADROOM>DB_GUARD:return False
        if c.execute('SELECT to_regclass(%s)',(TABLE,)).fetchone()!=(None,):
            if c.execute(f'SELECT 1 FROM {TABLE} WHERE day=%s',(day,)).fetchone():return False
        c.execute(f'CREATE TABLE IF NOT EXISTS {EXTRA_TABLE} (day date PRIMARY KEY, claimed_at timestamptz NOT NULL DEFAULT clock_timestamp())')
        row=c.execute(f'INSERT INTO {EXTRA_TABLE}(day) VALUES(%s) ON CONFLICT DO NOTHING RETURNING day',(day,)).fetchone()
    return row is not None

def run(session,observed,env,now,claim_once=claim,claim_extra=claim_strength_extra):
    mode=env.get('NOVA_KIWOOM_AUTH_PROBE_MODE','program')
    base=dict(authenticated=False,query_verified=False,token_calls=0,quote_calls=0,orders_enabled=False,token_stored=False)
    day=now.astimezone(KST).date()
    if env.get('NOVA_KIWOOM_AUTH_PROBE_DATE')!=day.isoformat():return dict(base,state='DISABLED')
    if observed.get('status')!='OBSERVED' or observed.get('ipv4')!=env.get('NOVA_KIWOOM_REGISTERED_IP') or not observed.get('in_reported_ranges'):
        return dict(base,state='REGISTERED_IP_MISMATCH')
    key=env.get('KIWOOM_APP_KEY','').strip();secret=env.get('KIWOOM_APP_SECRET','').strip();dsn=env.get('DATABASE_URL','').strip()
    if not key or not secret or not dsn:return dict(base,state='CONFIG_MISSING')
    if mode not in ('program','daily','strength','investor'):return dict(base,state='INVALID_MODE')
    extra=env.get('NOVA_KIWOOM_EXTRA_STRENGTH_DATE')==day.isoformat()
    if extra and (day!=EXTRA_DATE or mode!='strength' or env.get('NOVA_KIWOOM_NATIVE_EVIDENCE_ENABLED')!='1'):
        return dict(base,state='EXTRA_SCOPE_REJECTED')
    if extra:base['supplemental_strength']=True
    if mode=='strength':
        try:
            from nova_kiwoom_strength_pilot import plan as strength_plan
            strength_plan('005930.KS',now)
        except Exception:return dict(base,state='STRENGTH_CALENDAR_NOT_READY')
    if mode=='investor':
        try:
            from nova_kiwoom_investor_pilot import plan as investor_plan
            investor_plan('005930.KS',now)
        except Exception:return dict(base,state='INVESTOR_CALENDAR_NOT_READY')
    records={}
    if mode=='daily':
        try:
            from nova_kiwoom_crosscheck_archive_input import run as read_pair
            records,pair=read_pair(dsn,symbol='005930.KS',session_date=date(2026,12,4),now=now)
            if pair.get('state')!='PAIR_RESEARCH_ONLY' or set(records)!={'KRX','KIS'}:
                return dict(base,state='DAILY_ARCHIVE_NOT_READY')
        except Exception:return dict(base,state='DAILY_ARCHIVE_NOT_READY')
    try:
        if not (claim_extra if extra else claim_once)(dsn,day):return dict(base,state='EXTRA_ALREADY_CLAIMED_OR_UNAVAILABLE' if extra else 'ALREADY_CLAIMED')
    except Exception:return dict(base,state='CLAIM_UNAVAILABLE')
    base['token_calls']=1
    try:token=issue_token(session,key,secret)
    except Exception as e:
        reason=str(e) if type(e) is ValueError and str(e) in ('HTTP_REJECTED','PROVIDER_REJECTED','RESPONSE_LIMIT','TOKEN','CREDENTIALS') else 'TRANSPORT_OR_RESPONSE_ERROR'
        return dict(base,state='AUTH_FAILED',reason=reason)
    base['authenticated']=True
    base['quote_calls']=1
    try:
        if mode=='daily':
            from nova_kiwoom_regular_crosscheck import parse_kiwoom,diagnose_values
            _,obj=post(session,DAILY_PATH,{'stk_cd':'005930','base_dt':'20261204','upd_stkpc_tp':'0'},
                       {'authorization':'Bearer '+token,'api-id':DAILY_API_ID,'cont-yn':'N','next-key':''})
            bar=parse_kiwoom(obj,symbol='005930',session_date=date(2026,12,4))
            diagnostic=diagnose_values(records['KRX'],records['KIS'],bar)
            return dict({**base,**diagnostic},state='DAILY_RESEARCH_READBACK',query_verified=True,asof='20261204',
                        krx_kis_mismatch_fields=pair['mismatch_fields'],
                        all_scopes_verified=False,static_ip_verified=False)
        if mode in ('strength','investor') and env.get('NOVA_KIWOOM_NATIVE_EVIDENCE_ENABLED')=='1':
            from nova_kiwoom_evidence_bundle import capture as capture_evidence
            from nova_kiwoom_native_evidence_store import persist
            bundle=capture_evidence(session,token,kind=mode,symbol='005930.KS',clock=lambda:datetime.now(KST))
            report=bundle['report']
            summary=dict(base,query_verified=True,asof=report['asof'],validated_sessions=report['sessions'],
                         scope_verified=False,unit_verified=False,historical_availability_verified=False,
                         live_promotion_authorized=False,evidence_stored=False)
            try:
                kwargs={'supplemental':True} if extra else {}
                saved=persist(dsn,bundle,now=datetime.now(KST),credentials=(key,secret,token),**kwargs)
            except Exception:
                return dict(summary,state='NATIVE_EVIDENCE_STORE_UNCONFIRMED')
            return dict({**summary,**saved},state='NATIVE_EVIDENCE_RESEARCH_READBACK')
        if mode=='strength':
            from nova_kiwoom_strength_pilot import capture
            report=capture(session,token,symbol='005930.KS',now=now)
            # Summary only; no raw provider rows or credentials in operational logs.
            return dict(base,state='STRENGTH_RESEARCH_READBACK',query_verified=True,asof=report['asof'],
                        validated_sessions=report['sessions'],scope_verified=False,unit_verified=False,
                        historical_availability_verified=False,live_promotion_authorized=False)
        if mode=='investor':
            from nova_kiwoom_investor_pilot import capture
            report=capture(session,token,symbol='005930.KS',now=now)
            return dict(base,state='INVESTOR_RESEARCH_READBACK',query_verified=True,asof=report['asof'],
                        validated_sessions=report['sessions'],scope_verified=False,unit_verified=False,
                        historical_availability_verified=False,live_promotion_authorized=False)
        # Prior published fixed date; no account details, orders, or pagination.
        _,obj=post(session,PROGRAM_PATH,{'stk_cd':'005930','amt_qty_tp':'2','date':'20261204'},
                   {'authorization':'Bearer '+token,'api-id':API_ID,'cont-yn':'N','next-key':''})
        rows=obj.get('stk_daly_prm_trde_trnsn')
        if not isinstance(rows,list) or not rows or len(rows)>1000 or not all(isinstance(r,dict) and isinstance(r.get('dt'),str) for r in rows):
            return dict(base,state='AUTH_OK_QUERY_SHAPE_UNVERIFIED')
        if not any(r['dt']=='20261204' for r in rows):return dict(base,state='AUTH_OK_QUERY_DATE_UNVERIFIED')
        report=dict(base,state='AUTH_AND_QUERY_OK',query_verified=True,response_rows=len(rows),asof='20261204',
                    unit_scope_verified=False,static_ip_verified=False,native_quality_verified=False,
                    program_data_verified=False,live_promotion_authorized=False)
        try:
            _,days=plan('005930.KS',date(2026,12,4),now)
            summary=native_summary(obj,days)
            report.update(native_quality_verified=summary['native_quantity_accounting_validated'] is True,
                          validated_sessions=summary['sessions'])
        except Exception:
            report['native_quality_state']='UNVERIFIED'
        return report
    except Exception:return dict(base,state='AUTH_OK_QUERY_FAILED')

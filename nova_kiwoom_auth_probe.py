"""Single-attempt Kiwoom auth and public program-history connectivity probe.
No orders, balance queries, token persistence, raw response logs or auto retry.
"""
from datetime import date,datetime
import os
from nova_kiwoom_program_pilot import issue_token,post,PROGRAM_PATH,API_ID,plan,native_summary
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

def run(session,observed,env,now,claim_once=claim):
    base=dict(authenticated=False,query_verified=False,token_calls=0,quote_calls=0,orders_enabled=False,token_stored=False)
    day=now.astimezone(KST).date()
    if env.get('NOVA_KIWOOM_AUTH_PROBE_DATE')!=day.isoformat():return dict(base,state='DISABLED')
    if observed.get('status')!='OBSERVED' or observed.get('ipv4')!=env.get('NOVA_KIWOOM_REGISTERED_IP') or not observed.get('in_reported_ranges'):
        return dict(base,state='REGISTERED_IP_MISMATCH')
    key=env.get('KIWOOM_APP_KEY','').strip();secret=env.get('KIWOOM_APP_SECRET','').strip();dsn=env.get('DATABASE_URL','').strip()
    if not key or not secret or not dsn:return dict(base,state='CONFIG_MISSING')
    try:
        if not claim_once(dsn,day):return dict(base,state='ALREADY_CLAIMED')
    except Exception:return dict(base,state='CLAIM_UNAVAILABLE')
    base['token_calls']=1
    try:token=issue_token(session,key,secret)
    except Exception as e:
        reason=str(e) if type(e) is ValueError and str(e) in ('HTTP_REJECTED','PROVIDER_REJECTED','RESPONSE_LIMIT','TOKEN','CREDENTIALS') else 'TRANSPORT_OR_RESPONSE_ERROR'
        return dict(base,state='AUTH_FAILED',reason=reason)
    base['authenticated']=True
    base['quote_calls']=1
    try:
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

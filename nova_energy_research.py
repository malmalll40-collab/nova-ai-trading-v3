"""Read-only fixed historical selection dates. No live signal or provider call."""
import hashlib
import json
import math
import re

CUTOFF='20261127'
COUNT=178
CHECKSUM='ba38adafe8de3b0d7a884916d440e325'
RULE='ATR_FIRST_TOP2_THEN_ATR5_LT_ATR20_AND_RET5_GT_ZERO'
PRO_COUNT=90
PRO_CHECKSUM='580ba2d4dfb8cab6a7d17b0a71e96d7168e9ebbf5f7ab0f12255f0120223c843'
PRO_RULE='ENERGY_FIXED_MEDIAN_TWO_OF_THREE'

def checked_report(rows):
    rows=list(rows)
    if len(rows)!=COUNT or len(set(rows))!=COUNT:
        raise ValueError('ENERGY_REPORT_COUNT')
    if any(not isinstance(d,str) or not isinstance(s,str) or not re.fullmatch(r'\d{8}',d) or not '20240701'<=d<=CUTOFF or not re.fullmatch(r'\d{6}\.K[SQ]',s) for d,s in rows):
        raise ValueError('ENERGY_REPORT_FORMAT')
    rows.sort()
    payload='\n'.join(d+','+s for d,s in rows)
    if hashlib.md5(payload.encode('ascii')).hexdigest()!=CHECKSUM:
        raise ValueError('ENERGY_REPORT_CHECKSUM')
    return {'status':'READY','cutoff':CUTOFF,'rule':RULE,'research_only':True,'historical_only':True,
            'price_verified':False,'calendar_verified':False,'inventory_verified':False,
            'orders_enabled':False,'rows':[{'day':d,'symbol':s} for d,s in reversed(rows)]}

def checked_pro_rows(rows,base):
    rows=list(rows)
    if len(rows)!=PRO_COUNT or len(set(rows))!=PRO_COUNT or not set(rows)<= {(r['day'],r['symbol']) for r in base['rows']}:
        raise ValueError('PRO_REPORT_COUNT_OR_SUBSET')
    rows.sort()
    if hashlib.sha256('\n'.join(d+','+s for d,s in rows).encode('ascii')).hexdigest()!=PRO_CHECKSUM:
        raise ValueError('PRO_REPORT_CHECKSUM')
    return [{'day':d,'symbol':s} for d,s in reversed(rows)]

def checked_ai_v3(row,pro_rows):
    if not row:raise ValueError('AI_V3_NOT_READY')
    body,sha=row
    if hashlib.sha256(body.encode()).hexdigest()!=sha:raise ValueError('AI_V3_DIGEST')
    p=json.loads(body)
    if p['kind']!='HISTORICAL_RECONSTRUCTION' or p['version']!='V3-20261202' or p['cutoff']!='20261127' or p['evaluated_sessions']!=402 or p['orders_enabled'] is not False or p['independent_holdout'] is not False or p['strategy_adoption']!='HOLD':raise ValueError('AI_V3_IDENTITY')
    rows=p['rows'];keys={(r['day'],r['symbol']) for r in pro_rows}
    if len(rows)!=48 or len({r['day'] for r in rows})!=48 or any(set(r)!={'day','symbol','mode'} or (r['day'],r['symbol']) not in keys or not '20250331'<=r['day']<='20261120' or r['mode'] not in ('BASELINE_FALLBACK','LEARNED_FILTER') for r in rows):raise ValueError('AI_V3_SUBSET')
    metrics={}
    for k,n,clean,risk in [('pro_first_up',56,31,9),('pro_first_up_nested',48,28,7)]:
        m=p['metrics'][k]
        if (m['mature'],m['clean'],m['adverse_conservative'],m['known'])!=(n,clean,risk,n):raise ValueError('AI_V3_METRICS')
        metrics[k]={'signals':n,'clean':clean,'risk':risk,'mean_net_pct':m['known_mean_net_pct'],'slot_pct':m['slot_mean_unknown_minus100_pct']}
        if any(not isinstance(v,(int,float)) or not math.isfinite(v) for v in metrics[k].values()):raise ValueError('AI_V3_NUMERIC')
    return {'ai_v3_status':'READY','ai_v3_rows':sorted(rows,key=lambda r:r['day'],reverse=True),'ai_v3_metrics':metrics,
            'ai_v3_version':p['version'],'ai_v3_sha256':sha}

def checked_shadow(row):
    if not row:return {'ai_shadow_status':'NOT_RECORDED'}
    body,h,created=row
    if hashlib.sha256(body.encode()).hexdigest()!=h:raise ValueError('AI_SHADOW_DIGEST')
    p=json.loads(body)
    if p['kind']!='UNANCHORED_SHADOW_OBSERVATION' or p['version']!='V3-SHADOW-20261202' or p['orders_enabled'] is not False or p['prospective_receipt'] is not False or p['strategy_adoption']!='HOLD':raise ValueError('AI_SHADOW_IDENTITY')
    if not re.fullmatch(r'202612[0-9]{2}',p['day']) or p['mode'] not in ('LEARNED_FILTER','BASELINE_FALLBACK'):raise ValueError('AI_SHADOW_DAY')
    return {'ai_shadow_status':'RECORDED','ai_shadow_day':p['day'],'ai_shadow_created_at':created.isoformat(),
            'ai_shadow_mode':p['mode'],'ai_shadow_base_count':len(p['base']),'ai_shadow_chosen_count':len(p['chosen']),
            'ai_shadow_training_rows':p['train_rows'],'ai_shadow_tracking':p['tracking']}

def report_in_transaction(cur,conn):
    cur.execute('SELECT day,symbol FROM public.nova_energy_research_20261127 ORDER BY day,symbol LIMIT 179')
    result=checked_report(cur.fetchall())
    result.update(pro_status='UNAVAILABLE',pro_rule=PRO_RULE,pro_rows=[])
    try:
        with conn.transaction():
            cur.execute('SELECT day,symbol FROM public.nova_energy_pro_research_20261127 ORDER BY day,symbol LIMIT 91')
            result['pro_rows']=checked_pro_rows(cur.fetchall(),result)
            result['pro_status']='READY'
    except Exception:
        result.update(pro_status='UNAVAILABLE',pro_rows=[])
    result.update(ai_v3_status='UNAVAILABLE',ai_v3_rows=[],ai_shadow_status='UNAVAILABLE')
    if result['pro_status']=='READY':
        try:
            with conn.transaction():
                cur.execute("SELECT body,sha256 FROM nova_ai_pro_v3.history WHERE id='V3-20261202'")
                result.update(checked_ai_v3(cur.fetchone(),result['pro_rows']))
        except Exception:
            pass
    try:
        with conn.transaction():
            cur.execute("SELECT body,sha256,created_at FROM nova_ai_pro_v3.shadow ORDER BY created_at DESC,id DESC LIMIT 1")
            result.update(checked_shadow(cur.fetchone()))
    except Exception:
        pass
    return result

EXPLANATION_SHA='a5219532c4c8cb345e17908cade0845b1625fce34508cddd553eff2732195ade'

def checked_explanations(row,pro_rows):
    if not row:raise ValueError('EXPLANATION_NOT_READY')
    body,h=row
    if not isinstance(body,str) or len(body.encode())>262144 or h!=EXPLANATION_SHA or hashlib.sha256(body.encode()).hexdigest()!=h:raise ValueError('EXPLANATION_HASH')
    p=json.loads(body)
    if p['id']!='PRO-EXPLANATION-20261127-V1' or p['cutoff']!=CUTOFF or p['kind']!='HISTORICAL_RESEARCH_ONLY' or p['pro_checksum']!=PRO_CHECKSUM or p['horizon']!=5 or p['fee_bps_per_side']!=60 or any(p[k] is not False for k in ('orders_enabled','decision_changed','stock_probability_available','price_verified','independent_holdout')):raise ValueError('EXPLANATION_ID')
    entries=p['entries']
    keys={(r['day'],r['symbol']) for r in entries}
    if len(entries)!=PRO_COUNT or len(keys)!=PRO_COUNT or keys!={(r['day'],r['symbol']) for r in pro_rows}:raise ValueError('EXPLANATION_MEMBERSHIP')
    # Entire content is pinned to the verified immutable projection hash.
    if any(r['decision_changed'] is not False or r['stock_probability'] is not None for r in entries):raise ValueError('EXPLANATION_POLICY')
    return entries

def read_report(dsn):
    # Reuse the connection pattern of the working historical chart endpoint.
    # No startup options (some poolers reject these); timeout set inside transaction.
    from research_krx_archive import tx
    with tx(dsn) as cur:
        cur.execute("SET LOCAL statement_timeout='4s'")
        result=report_in_transaction(cur,cur.connection)
        result.update(pro_explanation_status='UNAVAILABLE',pro_explanations=[])
        if result['pro_status']=='READY':
            try:
                with cur.connection.transaction():
                    cur.execute("SELECT body,sha256 FROM nova_ai_pro_v3.explanation_v1 WHERE id='PRO-EXPLANATION-20261127-V1'")
                    result['pro_explanations']=checked_explanations(cur.fetchone(),result['pro_rows'])
                    result['pro_explanation_status']='READY'
            except Exception:
                pass
        return result

def window_signals(cur,symbol,dates):
    result=report_in_transaction(cur,cur.connection)
    days={x.replace('-','') for x in dates}
    def matching(rows):
        return sorted(r['day'] for r in rows if r['symbol']==symbol and r['day'] in days)
    return dict(status='READY',pro_status=result['pro_status'],energy=matching(result['rows']),
                pro=matching(result['pro_rows']),ai_v3_status=result.get('ai_v3_status','UNAVAILABLE'),
                ai_v3=[{'day':r['day'],'mode':r['mode']} for r in result.get('ai_v3_rows',[]) if r['symbol']==symbol and r['day'] in days],research_only=True,price_verified=False)

def safe_kis_category(exc):
    # No exception text, headers, URL, credentials, or upstream response body in output.
    if isinstance(exc,RuntimeError):
        msg=str(exc)
        if msg in ('KIS_TOKEN_DATABASE_UNAVAILABLE','KIS_TOKEN_STORE_NOT_CONFIGURED','KIS_BAD_JSON','KIS_BAD_PAYLOAD','KIS_RETRY_EXHAUSTED','KIS_UPSTREAM_TIMEOUT','KIS_UPSTREAM_NETWORK'):
            return msg
        if re.fullmatch(r'KIS_(?:HTTP|TOKEN_HTTP)_[1-5][0-9]{2}',msg):return msg
        if msg=='KIS_TOKEN_BAD_PAYLOAD':return msg
        if msg.startswith('KIS 접근토큰 발급 실패'):
            return 'KIS_TOKEN_ISSUE_FAILED'
        code=re.match(r'^KIS 시세 오류 ([A-Za-z0-9_-]{1,30}):',msg)
        if code:return 'KIS_BROKER_'+code.group(1)
    if isinstance(exc,TimeoutError):return 'TIMEOUT'
    return 'UNCLASSIFIED'


def energy_setup(core,atr_ratio,compression,ret5):
    import math
    if core not in ('BUY','HOLD') or not all(math.isfinite(x) for x in (atr_ratio,compression,ret5)) or atr_ratio<=0 or compression<=0:
        return None
    return {'qualified':bool(core=='BUY' and .003<=atr_ratio<=.04 and compression<1 and ret5>0),
            'atr_ratio':atr_ratio,'compression':compression,'ret5':ret5,
            'research_only':True,'market_rank_verified':False,'orders_enabled':False}

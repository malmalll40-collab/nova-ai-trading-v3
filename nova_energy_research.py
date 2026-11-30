"""Read-only fixed historical selection dates. No live signal or provider call."""
import hashlib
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
    return result

def read_report(dsn):
    # Reuse the connection pattern of the working historical chart endpoint.
    # No startup options (some poolers reject these); timeout set inside transaction.
    from research_krx_archive import tx
    with tx(dsn) as cur:
        cur.execute("SET LOCAL statement_timeout='4s'")
        return report_in_transaction(cur,cur.connection)

def window_signals(cur,symbol,dates):
    result=report_in_transaction(cur,cur.connection)
    days={x.replace('-','') for x in dates}
    def matching(rows):
        return sorted(r['day'] for r in rows if r['symbol']==symbol and r['day'] in days)
    return dict(status='READY',pro_status=result['pro_status'],energy=matching(result['rows']),
                pro=matching(result['pro_rows']),research_only=True,price_verified=False)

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

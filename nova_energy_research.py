"""Read-only fixed historical selection dates. No live signal or provider call."""
import hashlib
import re

CUTOFF='20261127'
COUNT=178
CHECKSUM='ba38adafe8de3b0d7a884916d440e325'
RULE='ATR_FIRST_TOP2_THEN_ATR5_LT_ATR20_AND_RET5_GT_ZERO'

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

def read_report(dsn):
    if not isinstance(dsn,str) or not dsn.startswith(('postgres://','postgresql://')):
        raise ValueError('ENERGY_DB_UNAVAILABLE')
    import psycopg
    with psycopg.connect(dsn,connect_timeout=5,options='-c statement_timeout=4000') as conn:
        with conn.cursor() as cur:
            cur.execute('SET TRANSACTION READ ONLY')
            cur.execute('SELECT day,symbol FROM public.nova_energy_research_20261127 ORDER BY day,symbol LIMIT 179')
            return checked_report(cur.fetchall())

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

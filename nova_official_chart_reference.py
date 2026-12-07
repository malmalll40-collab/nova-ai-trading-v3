"""Read-only cached KRX daily chart reference; never invokes a provider."""
from datetime import date
import os,re,time,threading
_LOCK=threading.Lock()
_CACHE={}
def reference(symbol,day):
    if not isinstance(symbol,str) or not re.fullmatch(r'[0-9]{6}[.]K[SQ]',symbol):return None
    try:
        compact=date.fromisoformat(day).strftime('%Y%m%d')
        dsn=os.getenv('DATABASE_URL','').strip()
        if not dsn:return None
        with _LOCK:
            rec=_CACHE.get(compact)
            if rec and time.monotonic()-rec[0]<300:return rec[1].get(symbol)
            import psycopg
            from nova_hybrid_archive_preview import history_rows
            with psycopg.connect(dsn,connect_timeout=3) as db,db.cursor() as c:
                c.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
                c.execute("SET LOCAL statement_timeout='4s'")
                c.execute("SELECT body,digest,summary,stock_rows FROM nova_krx_daily_v1.daily WHERE day=%s AND octet_length(body)<=2000000",(compact,))
                row=c.fetchone()
            if not row:return None
            # Verify full archived payload once per date; bounded stock universe.
            from forward_shadow.daily_archive import verify
            payload=verify(bytes(row[0]),row[1],compact)
            wanted={r['ISU_CD']+suffix for service,suffix in [('stk_bydd_trd','.KS'),('ksq_bydd_trd','.KQ')] for r in payload[service]['OutBlock_1']}
            if len(wanted)>10000:raise ValueError('inventory')
            data=history_rows(row,compact,wanted)
            if len(data)!=row[3]:raise ValueError('count')
            if len(_CACHE)>=4:_CACHE.clear()
            _CACHE[compact]=(time.monotonic(),data)
            return data.get(symbol)
    except Exception:return None

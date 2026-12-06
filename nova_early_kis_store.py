"""Private Neon store for fixed early pilot. No schema creation or provider I/O."""
from contextlib import contextmanager
from datetime import datetime
import hashlib,json
from nova_early_kis_daily import observation,require,PANEL,KST

LIMIT=240*1024*1024
LOCK=601576110
SLOTS={'2026-12-07T16:00:00+09:00','2026-12-07T20:30:00+09:00'}

def validate(slot,code,raw_text,obs):
    require(slot in SLOTS and code in PANEL and type(raw_text) is str and 0<len(raw_text.encode())<=65536,'scope')
    raw=json.loads(raw_text)
    require(json.dumps(raw,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False)==raw_text,'canonical')
    require(observation(raw,'20261207',code,datetime.fromisoformat(obs['observed_at']),datetime.fromisoformat(slot))==obs,'observation identity')
    h=hashlib.sha256(raw_text.encode()).hexdigest()
    require(h==obs['response_sha256'],'hash')
    return h

class Store:
    def __init__(self,dsn):
        require(bool(dsn),'configuration')
        self.dsn=dsn
    @contextmanager
    def transaction(self):
        import psycopg
        with psycopg.connect(self.dsn,connect_timeout=8) as db,db.cursor() as c:
            c.execute("SET LOCAL statement_timeout='10s'")
            c.execute("SET LOCAL lock_timeout='2s'")
            c.execute("SELECT current_database(),current_user,pg_try_advisory_xact_lock(%s)",(LOCK,))
            require(c.fetchone()==('neondb','neondb_owner',True),'identity or busy')
            c.execute('SELECT pg_database_size(current_database())')
            require(c.fetchone()[0]+1048576<=LIMIT,'storage guard')
            yield c
            c.execute('SELECT pg_database_size(current_database())')
            require(c.fetchone()[0]<=LIMIT,'postwrite guard')
    def claim(self,slot):
        require(slot in SLOTS,'slot')
        try:
            with self.transaction() as c:
                c.execute("INSERT INTO nova_early_kis_v1.slot(slot_at) VALUES(%s) ON CONFLICT DO NOTHING RETURNING slot_at",(slot,))
                ok=c.fetchone() is not None
            return ok
        except Exception:return False
    def store(self,slot,code,raw_text,obs):
        try:
            h=validate(slot,code,raw_text,obs)
            with self.transaction() as c:
                c.execute("INSERT INTO nova_early_kis_v1.observation(slot_at,code,observed_at,raw_text,raw_sha256,evidence) VALUES(%s,%s,%s,%s,%s,%s::jsonb) ON CONFLICT DO NOTHING RETURNING raw_sha256",(slot,code,obs['observed_at'],raw_text,h,json.dumps(obs,allow_nan=False)))
                require(c.fetchone()==(h,),'insert not confirmed')
                c.execute("SELECT raw_text,raw_sha256,evidence FROM nova_early_kis_v1.observation WHERE slot_at=%s AND code=%s",(slot,code))
                require(c.fetchone()==(raw_text,h,obs),'readback')
            return True
        except Exception:return False

def self_test():
    slot='2026-12-07T16:00:00+09:00';at=datetime.fromisoformat(slot);code=PANEL[0]
    raw={'rt_cd':'0','output2':[dict(stck_bsop_date='20261207',stck_oprc='100',stck_hgpr='110',stck_lwpr='90',stck_clpr='105',acml_vol='1000',acml_tr_pbmn='100000')]}
    obs=observation(raw,'20261207',code,at,at)
    s=json.dumps(raw,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False)
    assert validate(slot,code,s,obs)==obs['response_sha256']
    for a in [(slot,code,s+' ',obs),(slot,'000660',s,obs),(slot,code,s,dict(obs,activation_authorized=True)),(slot,code,s,dict(obs,response_sha256='0'*64))]:
        try:validate(*a)
        except ValueError:continue
        raise AssertionError('invalid evidence accepted')
    print('EARLY_KIS_STORE_SYNTHETIC_OK')
if __name__=='__main__':self_test()

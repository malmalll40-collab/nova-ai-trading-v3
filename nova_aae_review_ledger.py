"""Private AAE review ledger adapter. No live strategy mutation or order execution."""
import argparse,json,os
from pathlib import Path
from nova_aae_champion_review import review,append_review,verify_chain,restore_preview,digest
TABLE='nova_ai_pro_v3.aae_review_ledger_v1'
MAX_ROWS=10000
MAX_BODY=65536
MAX_LEDGER=16*1024*1024
GUARD=256*1024*1024
HEADROOM=16*1024*1024
LOCK=601576219

def require(ok,reason):
    if not ok:raise ValueError(reason)
def canonical(x):
    return json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False)
def body(event):
    return canonical({k:v for k,v in event.items() if k!='sha256'})
def decode(rows):
    chain=[]
    for seq,prev,h,raw in rows:
        require(len(raw.encode())<=MAX_BODY,'body size')
        x=json.loads(raw)
        require(set(x)=={'sequence','previous_sha256','payload'} and x['sequence']==seq and x['previous_sha256']==prev and canonical(x)==raw and digest(x)==h,'row mismatch')
        chain.append(dict(x,sha256=h))
    verify_chain(chain)
    return chain
def permission(c):
    result=c.execute("SELECT has_table_privilege(current_user,%s,'SELECT'),has_column_privilege(current_user,%s,'body','INSERT'),has_column_privilege(current_user,%s,'created_at','INSERT'),has_table_privilege(current_user,%s,'UPDATE'),has_table_privilege(current_user,%s,'DELETE'),has_table_privilege(current_user,%s,'TRUNCATE')",(TABLE,)*6).fetchone()
    require(result==(True,True,False,False,False,False),'ledger permission')
def load(c):
    n,b=c.execute(f'SELECT count(*),COALESCE(sum(octet_length(body)),0) FROM {TABLE}').fetchone()
    require(n<=MAX_ROWS and b<=MAX_LEDGER,'ledger budget')
    return decode(c.execute(f'SELECT sequence,previous_sha256,sha256,body FROM {TABLE} ORDER BY sequence').fetchall())
def status(dsn,target=None):
    from research_energy_pro.cloud_runner import conn,identity
    with conn(dsn,'neondb') as c:
        identity(c,'neondb');permission(c);chain=load(c)
        result=dict(status='AAE_LEDGER_VERIFIED',records=len(chain),head_sha256=verify_chain(chain),database_bytes=int(c.execute('SELECT pg_database_size(current_database())').fetchone()[0]),live_rollback_authorized=False,live_promotion_authorized=False,orders_enabled=False)
        if target is not None:result['restore_preview']=restore_preview(chain,target)
        return result
def append(dsn,report,expected_head):
    from research_energy_pro.cloud_runner import conn,identity
    payload=review(report)
    with conn(dsn,'neondb') as c:
        identity(c,'neondb',False);permission(c)
        c.execute("SET LOCAL lock_timeout='3s'")
        require(c.execute('SELECT pg_try_advisory_xact_lock(%s)',(LOCK,)).fetchone()==(True,),'ledger busy')
        chain=load(c);head=verify_chain(chain)
        same=[x for x in chain if x['payload']['input_sha256']==payload['input_sha256']]
        if same:
            require(len(same)==1 and same[0]['payload']==payload,'review conflict');event=same[0]
        else:
            require(head==expected_head,'stale expected head')
            event=append_review(chain,payload)[-1];raw=body(event);size=len(raw.encode())
            require(len(chain)<MAX_ROWS and size<=MAX_BODY and sum(len(body(x).encode()) for x in chain)+size<=MAX_LEDGER,'ledger budget')
            require(int(c.execute('SELECT pg_database_size(current_database())').fetchone()[0])+size+HEADROOM<=GUARD,'local database guard')
            c.execute(f'INSERT INTO {TABLE}(sequence,previous_sha256,sha256,body) VALUES(%s,%s,%s,%s)',(event['sequence'],event['previous_sha256'],event['sha256'],raw))
    with conn(dsn,'neondb') as c:
        identity(c,'neondb');permission(c);readback=load(c)
        require(len(readback)>=event['sequence'] and readback[event['sequence']-1]==event,'postcommit readback')
    return dict(status='AAE_REVIEW_READBACK_OK',sequence=event['sequence'],sha256=event['sha256'],live_promotion_authorized=False,orders_enabled=False)
def self_test():
    p=dict(version='NOVA-AAE-CHAMPION-REVIEW-V1',input_sha256='a'*64,live_promotion_authorized=False,orders_enabled=False)
    chain=append_review([],p);chain=append_review(chain,dict(p,input_sha256='b'*64))
    rows=[(e['sequence'],e['previous_sha256'],e['sha256'],body(e)) for e in chain]
    assert decode(rows)==chain and restore_preview(decode(rows),chain[0]['sha256'])['live_rollback_authorized'] is False
    for bad in (rows[1:],[(1,None,'0'*64,rows[0][3])],[(1,None,rows[0][2],rows[0][3]+' ')]):
        try:decode(bad)
        except ValueError:pass
        else:raise AssertionError('invalid ledger accepted')
    print('AAE_LEDGER_SYNTHETIC_OK')
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--test',action='store_true');p.add_argument('--report');p.add_argument('--expected-head');p.add_argument('--restore-preview');a=p.parse_args()
    if a.test:self_test()
    else:
        dsn=os.environ['NOVA_VOLUME_RESEARCH_DSN']
        if a.report:
            require(a.restore_preview is None,'ambiguous mode')
            out=append(dsn,json.loads(Path(a.report).read_text(encoding='utf-8')),a.expected_head)
        else:out=status(dsn,a.restore_preview)
        print(json.dumps(out,ensure_ascii=False,allow_nan=False))

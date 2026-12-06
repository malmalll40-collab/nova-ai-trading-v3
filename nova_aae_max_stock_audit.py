"""Read-only, fixed-scope stock source audit; no training, signals, collection or writes."""
import argparse,gzip,hashlib,io,json,os
from nova_aae_max_cloud_smoke import parse
from nova_aae_precision_runtime_readback import unpack_stock,MARKETS
from nova_aae_precision_source_gate import require

DAYS=('20261126','20261127','20261130','20261201','20261202','20261203','20261204')
LIMIT=64*1024*1024
def digest(b):return hashlib.sha256(b).hexdigest()
def normalized_hash(stock):
    return digest('\n'.join('|'.join(map(str,(code,*stock[code]))) for code in sorted(stock)).encode('utf-8'))
def audit(row):
    day,packed,h,n,summary=row
    require(day in DAYS and len(packed)<=LIMIT,'scope or compressed size')
    with gzip.GzipFile(fileobj=io.BytesIO(bytes(packed))) as f:raw=f.read(LIMIT+1)
    require(0<len(raw)<=LIMIT and digest(raw)==h,'archive hash')
    payload=json.loads(raw)
    require(set(payload)=={'stk_bydd_trd','ksq_bydd_trd','kospi_dd_trd','kosdaq_dd_trd'},'services')
    stock,_=unpack_stock(payload,day)
    counts={m:sum(v[0]==m for v in stock.values()) for m in MARKETS}
    require(summary.get('day')==day and summary.get('source')=='KRX_OFFICIAL' and summary.get('complete') is True and summary.get('market_counts')==counts and len(stock)==n,'metadata')
    return {'day':day,'rows':n,'market_counts':counts,'archive_hash_verified':True,'normalized_sha256':normalized_hash(stock)}
def run(uri):
    import psycopg,certifi
    opts=parse(uri);opts['sslrootcert']=certifi.where()
    out=[]
    with psycopg.connect(**opts) as db,db.cursor() as cur:
        cur.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        cur.execute("SET LOCAL statement_timeout='30s'")
        cur.execute("SELECT current_database(),current_user,has_table_privilege(current_user,'nova_max_checkpoint_v1.stock_input','INSERT,UPDATE,DELETE,TRUNCATE')")
        require(cur.fetchone()==('neondb','nova_max_research_reader',False),'identity')
        for day in DAYS:
            cur.execute('SELECT day,body,digest,stock_rows,summary FROM nova_max_checkpoint_v1.stock_input WHERE day=%s',(day,))
            row=cur.fetchone()
            if row:out.append(audit(row))
    return {'sessions':out,'missing_days':[d for d in DAYS if d not in {x['day'] for x in out}]}
def self_test():
    from nova_aae_precision_runtime_readback import NUMERIC
    d=DAYS[0]
    def stock(m,c):return dict(BAS_DD=d,ISU_CD=c,MKT_NM=m,**{k:'100' for k in NUMERIC})
    p={'stk_bydd_trd':{'OutBlock_1':[stock('KOSPI','000001')]},'ksq_bydd_trd':{'OutBlock_1':[stock('KOSDAQ','000002')]},'kospi_dd_trd':{'OutBlock_1':[dict(BAS_DD=d,IDX_NM='KOSPI',CLSPRC_IDX='100')]},'kosdaq_dd_trd':{'OutBlock_1':[dict(BAS_DD=d,IDX_NM='KOSDAQ',CLSPRC_IDX='100')]}}
    b=json.dumps(p).encode();z=gzip.compress(b);h=digest(b);m=dict(day=d,source='KRX_OFFICIAL',complete=True,market_counts={'KOSPI':1,'KOSDAQ':1})
    q=audit((d,z,h,2,m))
    expected='\n'.join('|'.join([c,m,*(['100']*9)]) for c,m in [('000001','KOSPI'),('000002','KOSDAQ')])
    assert q['normalized_sha256']==digest(expected.encode())
    for r in [(d,z,'0'*64,2,m),(d,z,h,3,m),(d,z,h,2,dict(m,complete=False)),('20261207',z,h,2,m)]:
        try:audit(r)
        except ValueError:continue
        raise AssertionError('bad input accepted')
    print('MAX_STOCK_AUDIT_TEST_OK')
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--test',action='store_true');a=p.parse_args()
    if a.test:self_test()
    else:
        report=dict(state='BLOCKED_RESEARCH_ONLY',activation_authorized=False,orders_enabled=False,prospective_receipt=False,inventory_verified=False,calendar_independently_verified=False,stage_parity_verified=False,etf_verified=False)
        try:
            report.update(run(os.environ.pop('NOVA_MAX_READONLY_DSN')))
            print(json.dumps(report,allow_nan=False))
        except Exception as exc:
            report['error_type']=type(exc).__name__;print(json.dumps(report));raise SystemExit(1) from None

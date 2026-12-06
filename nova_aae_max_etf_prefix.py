"""Read-only MAX ETF context diagnostics. No provider calls, training or signal calculation."""
import argparse,gzip,hashlib,io,json,os,re,sys
from datetime import datetime
from krx_publication import KST
from nova_aae_max_cloud_smoke import parse,ROLE,require
from nova_aae_max_stock_append import DAYS
from nova_aae_precision_source_gate import etf_proxy,LABELS
from decimal import Decimal
LIMIT=8*1024*1024
BASE_COUNT=1191

def verify(row,day):
    d,packed,h,n,prior,meta=row
    require(d==day and day in DAYS and 0<len(packed)<=LIMIT,'ETF scope')
    require(type(n) is int and type(prior) is int and 0<n<=10000 and 0<prior<=10000 and .9*prior<=n<=1.1*prior,'ETF count')
    with gzip.GzipFile(fileobj=io.BytesIO(bytes(packed))) as f:raw=f.read(LIMIT+1)
    require(0<len(raw)<=LIMIT and hashlib.sha256(raw).hexdigest()==h,'ETF digest')
    payload=json.loads(raw);rows=payload['OutBlock_1']
    require(type(rows) is list and len(rows)==n and all(type(r) is dict and r.get('BAS_DD')==day and isinstance(r.get('ISU_CD'),str) and re.fullmatch('[0-9A-Z]{6}',r['ISU_CD']) for r in rows),'ETF row identity')
    require(len({r['ISU_CD'] for r in rows})==n,'ETF duplicate')
    require(meta.get('day')==day and meta.get('rows')==n and meta.get('source')=='KRX_OFFICIAL' and meta.get('orders_enabled') is False,'ETF metadata')
    proxy=etf_proxy(day,rows)
    # Require exact decimal consensus too; float rounding must not hide a discrepancy.
    counts={}
    for label,market in LABELS.items():
        vals=[]
        for r in rows:
            if r.get('IDX_IND_NM')!=label:continue
            try:x=Decimal(str(r.get('OBJ_STKPRC_IDX')).replace(',',''))
            except Exception:continue
            if x.is_finite() and x>0:vals.append(x)
        require(len(vals)>=2 and len(set(vals))==1 and float(vals[0])==proxy[market],'ETF decimal consensus')
        counts[market]=len(vals)
    return dict(day=day,rows=n,prior_count=prior,sha256=h,proxy=proxy,consensus_counts=counts,archive_hash_verified=True)

def assess(rows):
    by={}
    for row in rows:
        day=row[0];require(day in DAYS and day not in by,'ETF scope duplicate')
        by[day]=row
    checked={};invalid=[]
    for day in DAYS:
        if day not in by:continue
        try:checked[day]=verify(by[day],day)
        except Exception:invalid.append(day)
    prefix=[];prior=BASE_COUNT;chain_errors=[]
    for day in DAYS:
        if day not in checked:break
        q=checked[day]
        if q['prior_count']!=prior:
            chain_errors.append(day);break
        prefix.append(day);prior=q['rows']
    return dict(state='BLOCKED_RESEARCH_ONLY',scope=list(DAYS),archive_sessions=len(by),verified_proxy_sessions=len(checked),verified_prefix=prefix,
        prefix_through=prefix[-1] if prefix else '20261125',missing_days=[d for d in DAYS if d not in by],invalid_days=invalid,prior_count_chain_errors=chain_errors,
        proxy_evidence=[checked[d] for d in DAYS if d in checked],context_prefix_complete=len(prefix)==len(DAYS),full_etf_bar_revalidation_performed=False,
        calendar_independently_verified=False,official_inventory_verified=False,live_feature_parity_verified=False,model_executed=False,
        activation_authorized=False,prospective_receipt=False,provider_calls=0,orders_enabled=False)

def run(uri):
    import psycopg,certifi
    opts=parse(uri);opts['sslrootcert']=certifi.where()
    with psycopg.connect(**opts) as db,db.cursor() as c:
        c.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        c.execute("SET LOCAL statement_timeout='30s'")
        c.execute("SELECT current_database(),current_user,has_table_privilege(current_user,'nova_max_checkpoint_v1.etf_input','INSERT,UPDATE,DELETE,TRUNCATE'),has_schema_privilege(current_user,'nova_max_checkpoint_v1','CREATE'),has_schema_privilege(current_user,'nova_aae_etf_daily_v1','USAGE')")
        require(c.fetchone()==('neondb',ROLE,False,False,False),'read-only identity')
        c.execute("SELECT day,body,digest,rows,prior_count,summary FROM nova_max_checkpoint_v1.etf_input ORDER BY day")
        rows=c.fetchall();require(len(rows)<=len(DAYS),'scope')
    return assess(rows)

def self_test():
    def row(day,prior=BASE_COUNT,conflict=False):
        # Synthetic row count is realistic but prices are not provider data.
        rows=[dict(BAS_DD=day,ISU_CD=f'{i:06d}',IDX_IND_NM=label,OBJ_STKPRC_IDX=val) for i,(label,val) in enumerate([('코스피 200','100'),('코스피 200','100.00000000000000001' if conflict else '100.0'),('코스닥 150','200'),('코스닥 150','200.0')]+[('other','1')]*1187)]
        b=json.dumps({'OutBlock_1':rows}).encode()
        return (day,gzip.compress(b),hashlib.sha256(b).hexdigest(),len(rows),prior,dict(day=day,rows=len(rows),source='KRX_OFFICIAL',orders_enabled=False))
    a=assess([]);assert len(a['missing_days'])==6 and not a['context_prefix_complete']
    a=assess([row(DAYS[0]),row(DAYS[2])]);assert a['verified_proxy_sessions']==2 and a['verified_prefix']==[DAYS[0]]
    a=assess([row(DAYS[0]),row(DAYS[1],prior=1192)]);assert a['prior_count_chain_errors']==[DAYS[1]]
    a=assess([row(DAYS[0],conflict=True)]);assert a['invalid_days']==[DAYS[0]] and not a['verified_prefix']
    a=assess([row(d) for d in DAYS]);assert a['context_prefix_complete'] and not a['activation_authorized'] and a['provider_calls']==0
    r=list(row(DAYS[0]));r[2]='0'*64;assert assess([tuple(r)])['invalid_days']==[DAYS[0]]
    print('MAX_ETF_PREFIX_SYNTHETIC_OK')

if __name__=='__main__':
    p=argparse.ArgumentParser();g=p.add_mutually_exclusive_group(required=True);g.add_argument('--test',action='store_true');g.add_argument('--cloud',action='store_true');a=p.parse_args()
    if a.test:self_test()
    else:
        try:print(json.dumps(run(os.environ.pop('NOVA_MAX_READONLY_DSN')),allow_nan=False))
        except Exception as e:
            print(json.dumps(dict(state='BLOCKED_RESEARCH_ONLY',error_type=type(e).__name__,activation_authorized=False,provider_calls=0,orders_enabled=False)));sys.exit(1)

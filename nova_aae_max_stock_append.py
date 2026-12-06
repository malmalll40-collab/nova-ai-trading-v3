"""Read-only stock-state diagnostic. No feature selection, ETF substitution, persistence or orders."""
import argparse,gzip,hashlib,io,json,os,subprocess,sys,tempfile
from pathlib import Path
from nova_aae_max_cloud_smoke import SHA,MANIFEST,BASE,ROLE,MARKETS,restore,parse,require
from nova_aae_max_stock_audit import normalized_hash
from nova_aae_precision_runtime_readback import unpack_stock
DAYS=('20261126','20261127','20261130','20261201','20261202','20261203')
HASHES=('328e6e955d7449a50444337f50c65079dbe468480f6226a88a503c8eea116323','e6760fb8b6d912ebafd1b41680d899b381e7554d6dda4dbc01d957d7d758f9c8','773cc7e4e2a2595b772f9ae9662d71fa6637d1891212d4e74feb22aa8a657755','f73d4dca85bcc8113369d88660c018621bb4f5acaca55b7d543e63d51506293b','6d53c6ec1724178ae71150d527a9565759ea1c45779c93a686db1133010ffd4a','de9d196cc7cc522ecd50ac9c5c5760318b265cf2f0fb4bdc48ce4d52f92ca690')
COLS=('code','day','o','h','l','c','v','chg','shares','cap','turn','seq','seg')
LIMIT=64*1024*1024

def read_stock(row,day,h_expected):
    d,packed,h,n,meta=row
    require(d==day and len(packed)<=LIMIT,'scope')
    with gzip.GzipFile(fileobj=io.BytesIO(bytes(packed))) as f:raw=f.read(LIMIT+1)
    require(0<len(raw)<=LIMIT and hashlib.sha256(raw).hexdigest()==h,'archive hash')
    p=json.loads(raw)
    require(set(p)=={'stk_bydd_trd','ksq_bydd_trd','kospi_dd_trd','kosdaq_dd_trd'},'services')
    stock,_=unpack_stock(p,day)
    require(meta.get('day')==day and meta.get('source')=='KRX_OFFICIAL' and meta.get('complete') is True and n==len(stock) and meta.get('market_counts')=={m:sum(v[0]==m for v in stock.values()) for m in MARKETS},'metadata')
    require(normalized_hash(stock)==h_expected,'previous cross-db stock digest')
    return stock

def read_inputs(uri):
    import psycopg,certifi
    opts=parse(uri);opts['sslrootcert']=certifi.where()
    with psycopg.connect(**opts) as db,db.cursor() as c:
        c.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        c.execute("SET LOCAL statement_timeout='60s'")
        c.execute("SELECT current_database(),current_user,has_table_privilege(current_user,'nova_max_checkpoint_v1.seed','INSERT,UPDATE,DELETE,TRUNCATE'),has_table_privilege(current_user,'nova_max_checkpoint_v1.stock_input','INSERT,UPDATE,DELETE,TRUNCATE'),has_schema_privilege(current_user,'nova_max_checkpoint_v1','CREATE')")
        require(c.fetchone()==('neondb',ROLE,False,False,False),'read-only identity')
        c.execute("SELECT body,sha256,manifest_sha256,to_char(asof_day,'YYYYMMDD') FROM nova_max_checkpoint_v1.seed WHERE sha256=%s",(SHA,))
        r=c.fetchone();require(r is not None and r[1:]==(SHA,MANIFEST,str(BASE)),'seed identity')
        seed=bytes(r[0]);inputs=[]
        for day,h in zip(DAYS,HASHES):
            c.execute('SELECT day,body,digest,stock_rows,summary FROM nova_max_checkpoint_v1.stock_input WHERE day=%s',(day,))
            r=c.fetchone();require(r is not None,'missing session');inputs.append((day,read_stock(r,day,h)))
    return seed,inputs

def append(d,names,days,day,market,stock):
    import numpy as np,pandas as pd
    n=len(days);require(days==sorted(set(days)) and day>days[-1] and d.seq.max()==n-1,'chronology')
    require(len(names)==len(set(names)) and not d.duplicated(['code','day']).any(),'state identity')
    lookup={c:i for i,c in enumerate(names)};rows=[];raw=0;new=0
    for code,values in sorted(stock.items()):
        m,o,h,l,c,chg,v,turn,shares,cap=values
        if m!=market:continue
        raw+=1
        require(all(type(x) is int and -2**63<x<2**63 for x in values[1:]),'integer range')
        if not (0<l<=min(o,c)<=max(o,c)<=h and v>0 and shares>0 and cap==c*shares):continue
        if code not in lookup:lookup[code]=len(names);names.append(code);new+=1
        rows.append(dict(code=lookup[code],day=day,o=o,h=h,l=l,c=c,v=v,chg=chg,shares=shares,cap=cap,turn=turn,seq=n))
    require(raw and rows,'empty market')
    t=pd.DataFrame(rows).astype({k:d[k].dtype for k in rows[0]})
    require(not t.code.duplicated().any(),'daily duplicate')
    prev=d[d.seq.eq(n-1)].set_index('code')
    p=prev.reindex(t.code);p.index=t.index
    # Nullable integers avoid precision loss in the reindex step.
    prev_c=prev.c.astype('Int64').reindex(t.code);prev_c.index=t.index
    prev_sh=prev.shares.astype('Int64').reindex(t.code);prev_sh.index=t.index
    prior=p.seg.notna();price=prior & t.c.sub(t.chg).ne(prev_c).fillna(False);shares=prior & t.shares.ne(prev_sh).fillna(False)
    same=prior & ~price & ~shares
    start=int(d.seg.max())+1
    require(start+len(t)<2**31,'segment range')
    t['seg']=np.where(same,p.seg.fillna(0),np.arange(len(t))+start).astype('int32')
    z=pd.concat([d,t],ignore_index=True).sort_values(['code','day']).reset_index(drop=True)
    active=z.loc[z.seq.eq(n),'seg'];z=z[z.seg.isin(active)|z.seq.ge(n-20)].copy().reset_index(drop=True)
    require(len(z[z.seq.eq(n)])==len(t) and not z.duplicated(['code','day']).any(),'retention')
    require(int(same.sum())+int((~same).sum())==len(t),'accounting')
    return z,names,dict(raw=raw,valid=len(t),excluded=raw-len(t),continued=int(same.sum()),restarted=int((~same).sum()),price_break=int(price.sum()),shares_break=int(shares.sum()),missing_previous=int((~prior).sum()),new_codes=new,state_rows=len(z))

def compute(root):
    import numpy as np,pandas as pd
    inputs=json.loads((root/'stock.json').read_text())
    require([d for d,_ in inputs]==list(DAYS),'session sequence')
    summaries={};calendar=None
    for m in MARKETS:
        with np.load(root/(m+'_private_state.npz'),allow_pickle=False) as v:
            d=pd.DataFrame({k:v[k] for k in COLS});names=v['names'].tolist();days=v['calendar'].tolist()
        require(len(days)==2450 and days[-1]==BASE,'seed calendar')
        if calendar is None:calendar=days.copy()
        else:require(days==calendar,'market calendar')
        summaries[m]=[]
        for day,stock in inputs:
            d,names,q=append(d,names,days,int(day),m,stock);days.append(int(day));summaries[m].append(dict(day=day,**q))
        del d
    require(sum(q['raw'] for rows in summaries.values() for q in rows)==16629,'stock inventory count')
    require(sum(q['valid'] for rows in summaries.values() for q in rows)==15943,'valid count')
    return dict(stock_append_completed=True,asof_day=DAYS[-1],sessions=len(DAYS),markets=summaries,seed_hash_verified=True,prior_cross_db_hashes_matched=True)

def isolated(seed,inputs):
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp);path=root/'seed.zip';path.write_bytes(seed);restore(path,root);path.unlink()
        (root/'stock.json').write_text(json.dumps(inputs,separators=(',',':')))
        env={'PATH':os.defpath,'HOME':tmp,'PYTHONNOUSERSITE':'1','OPENBLAS_NUM_THREADS':'1','OMP_NUM_THREADS':'1','MKL_NUM_THREADS':'1'}
        r=subprocess.run([sys.executable,str(Path(__file__).resolve()),'--child',str(root)],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=180)
        out=root/'aggregate.json';require(r.returncode==0 and out.is_file() and out.stat().st_size<16384,'child')
        return json.loads(out.read_text())

def self_test():
    import pandas as pd
    day=20261125;names=['000001','000002','000003']
    d=pd.DataFrame([dict(code=i,day=day,o=100,h=110,l=90,c=100,v=10,chg=0,shares=100,cap=10000,turn=1000,seq=0,seg=i) for i in range(3)])
    for k in ('code','seq','seg'):d[k]=d[k].astype('int32')
    stock={'000001':['KOSPI',100,110,90,105,5,20,2000,100,10500],'000002':['KOSPI',100,110,90,105,5,20,2000,200,21000],'000003':['KOSPI',100,110,90,105,4,0,0,100,10500],'000004':['KOSPI',100,110,90,105,5,20,2000,100,10500]}
    z,n,q=append(d,names,[day],20261126,'KOSPI',stock)
    assert q['raw']==4 and q['valid']==3 and q['continued']==1 and q['restarted']==2 and q['shares_break']==1 and q['new_codes']==1
    assert z.loc[z.day.eq(20261126)&z.code.eq(0),'seg'].item()==0
    assert z.loc[z.day.eq(20261126)&z.code.eq(1),'seg'].item()!=1
    assert not z.loc[z.day.eq(20261126),'code'].eq(2).any()
    print('MAX_STOCK_APPEND_SYNTHETIC_OK')

if __name__=='__main__':
    a=argparse.ArgumentParser();g=a.add_mutually_exclusive_group(required=True);g.add_argument('--test',action='store_true');g.add_argument('--cloud',action='store_true');g.add_argument('--child',type=Path);p=a.parse_args()
    if p.test:self_test();sys.exit(0)
    if p.child:
        (p.child/'aggregate.json').write_text(json.dumps(compute(p.child),allow_nan=False));sys.exit(0)
    report=dict(state='BLOCKED_RESEARCH_ONLY',activation_authorized=False,prospective_receipt=False,orders_enabled=False,etf_verified=False,calendar_independently_verified=False,official_inventory_verified=False,live_feature_parity_verified=False,model_executed=False,checkpoint_persisted=False)
    try:
        uri=os.environ.pop('NOVA_MAX_READONLY_DSN');seed,inputs=read_inputs(uri);del uri
        report.update(isolated(seed,inputs));print(json.dumps(report,allow_nan=False))
    except Exception as e:
        report.update(stock_append_completed=False,error_type=type(e).__name__);print(json.dumps(report));sys.exit(1)

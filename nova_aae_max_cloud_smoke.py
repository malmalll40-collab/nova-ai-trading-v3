"""Isolated MAX base-day smoke test. Read-only; never capture, train or activate."""
import argparse,hashlib,json,os,re,subprocess,sys,tempfile,zipfile
from pathlib import Path
from urllib.parse import urlsplit,unquote,parse_qsl
SHA='ab555875c21a97f2b4492781d8b34387375953c6d54fcc945c00f9299ff1b578'
MANIFEST='51120827f20a62225c987909e52741f3510a228c9e824e6b7b2278a427aa1107'
SIZE=39234669
HOST='ep-wispy-wave-a1uane6w.ap-southeast-1.aws.neon.tech'
ROLE='nova_max_research_reader'
BASE=20261125
MARKETS=('KOSPI','KOSDAQ')
STATE_HASH={'KOSPI_private_state.npz':'69b3f7c922c25a59a385315f2b43d7d1c2f4a5ece8c0b238b185c7bc222f432b','KOSDAQ_private_state.npz':'ae234ae1be824e6cf9e9713a6432a3fddda862155bc2e4ae21ec87ea4073eb78'}
VERSIONS={'numpy':'2.3.5','pandas':'2.2.3','numba':'0.65.1','llvmlite':'0.47.0','scikit-learn':'1.8.0','orjson':'3.11.9','scipy':'1.17.0','joblib':'1.5.3','threadpoolctl':'3.6.0'}
EXPECTED=dict(state_rows={'KOSPI':863575,'KOSDAQ':1021441},candidate_rows=600,selection_counts={'union':0,'pro_pps':0,'energy_pps_quality':0,'max':0,'pro':0})
def require(ok,reason):
    if not ok:raise ValueError(reason)
def sha(b):return hashlib.sha256(b).hexdigest()
def parse(uri):
    u=urlsplit(uri.strip());q=parse_qsl(u.query,keep_blank_values=True,strict_parsing=True)
    require(u.scheme in ('postgresql','postgres') and u.hostname==HOST and u.port in (None,5432) and not u.fragment,'endpoint')
    require(unquote(u.username or '')==ROLE and u.path=='/neondb' and bool(u.password),'role')
    require(len(q)==len(dict(q)) and all(k in ('sslmode','channel_binding') and v in (('require','verify-ca','verify-full') if k=='sslmode' else ('require','prefer')) for k,v in q),'options')
    return dict(host=HOST,port=5432,dbname='neondb',user=ROLE,password=unquote(u.password),sslmode='verify-full',channel_binding='require',connect_timeout=40)
def read_seed(uri):
    import psycopg,certifi
    opts=parse(uri);opts['sslrootcert']=certifi.where()
    with psycopg.connect(**opts) as db,db.cursor() as c:
        c.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        c.execute("SET LOCAL statement_timeout='60s'")
        c.execute("SELECT current_database(),current_user,has_table_privilege(current_user,'nova_max_checkpoint_v1.seed','INSERT,UPDATE,DELETE,TRUNCATE'),has_schema_privilege(current_user,'nova_max_checkpoint_v1','CREATE')")
        require(c.fetchone()==('neondb',ROLE,False,False),'read-only identity')
        c.execute("SELECT body,sha256,manifest_sha256,to_char(asof_day,'YYYYMMDD') FROM nova_max_checkpoint_v1.seed WHERE sha256=%s",(SHA,))
        r=c.fetchone();require(r is not None and r[1:]==(SHA,MANIFEST,str(BASE)),'seed identity')
        return bytes(r[0])
def restore(path,root):
    require(path.stat().st_size==SIZE and sha(path.read_bytes())==SHA,'archive')
    with zipfile.ZipFile(path) as z:
        names=z.namelist();require(len(names)==len(set(names))==21 and sum(x.file_size for x in z.infolist())<=64*1024*1024,'inventory')
        doc=json.loads(z.read('manifest_draft.json'));m=doc['manifest']
        require(sha(json.dumps(m,sort_keys=True,separators=(',',':'),allow_nan=False).encode())==doc['sha256']==MANIFEST and m['activation_authorized'] is False,'manifest')
        frozen=m['model_and_code_sha256'];require(len(frozen)==17 and all(re.fullmatch(r'[A-Za-z0-9_]+\.(py|json)',k) for k in frozen),'members')
        hashes={**STATE_HASH,**{'frozen/'+k:v for k,v in frozen.items()}}
        require(set(names)=={'manifest_draft.json','report.json',*hashes},'archive members')
        for k,v in hashes.items():
            b=z.read(k);require(sha(b)==v,'member hash');dest=root/k;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(b)
def compute(root):
    from importlib.metadata import version
    require(all(version(k)==v for k,v in VERSIONS.items()),'runtime versions')
    import numpy as np,pandas as pd
    sys.path.insert(0,str(root/'frozen'))
    from asof_v14 import market_day
    from hybrid_x_pps import factors
    from select_max import select,COL
    frames=[];rows={}
    for m in MARKETS:
        with np.load(root/(m+'_private_state.npz'),allow_pickle=False) as v:
            d=pd.DataFrame({k:v[k] for k in ['code','day','o','h','l','c','v','chg','shares','cap','turn','seq','seg']})
            names=pd.Index(v['names'].tolist());days=v['calendar'].tolist();ctx=pd.Series(v['context'].tolist(),index=days)
        require(len(days)==2450 and days==sorted(set(days)) and days[-1]==BASE and np.isfinite(ctx).all() and ctx.min()>0,'calendar')
        q=market_day(d,ctx,BASE,m,names)
        lookup=pd.Series(np.arange(len(d)),index=pd.MultiIndex.from_arrays([d.day,names[d.code.to_numpy()]]));pos=lookup.loc[pd.MultiIndex.from_frame(q[['day','code']])].to_numpy();order=np.argsort(pos)
        _,flags=factors(*(d[k].to_numpy() for k in ['o','h','l','c','v','seg','seq']),ctx.to_numpy(),pos[order]);q['x_quality']=flags[np.argsort(order),1]
        frames.append(q[COL]);rows[m]=len(d);del d,lookup
    require(all(len(q)==300 for q in frames),'candidate rows')
    out=select(pd.concat(frames,ignore_index=True),json.loads((root/'frozen/v13_frozen_models.json').read_text()))
    return dict(state_rows=rows,candidate_rows=sum(map(len,frames)),selection_counts={k:len(v) for k,v in out.items()})
def isolated(path):
    with tempfile.TemporaryDirectory() as t:
        root=Path(t);restore(path,root);out=root/'aggregate.json'
        env={'PATH':os.defpath,'HOME':t,'PYTHONNOUSERSITE':'1','OPENBLAS_NUM_THREADS':'1','OMP_NUM_THREADS':'1','MKL_NUM_THREADS':'1','NUMBA_NUM_THREADS':'1'}
        r=subprocess.run([sys.executable,str(Path(__file__).resolve()),'--child',str(root)],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=240)
        require(r.returncode==0 and out.is_file() and out.stat().st_size<4096,'child replay')
        q=json.loads(out.read_text());require(q==EXPECTED,'aggregate result');return q
def self_test():
    good=f'postgresql://{ROLE}:test@{HOST}/neondb?sslmode=require&channel_binding=require'
    assert parse(good)['sslmode']=='verify-full'
    for bad in (good.replace(ROLE,'neondb_owner'),good.replace(HOST,'example.com'),good.replace('/neondb','/nova_research'),good+'&host=evil',good+'&sslmode=require',good.replace('sslmode=require','sslmode=disable')):
        try:parse(bad)
        except ValueError:continue
        raise AssertionError('bad URI accepted')
    with tempfile.TemporaryDirectory() as t:
        p=Path(t)/'bad.zip';p.write_bytes(b'invalid')
        try:restore(p,Path(t)/'restored')
        except ValueError:pass
        else:raise AssertionError('bad archive accepted')
    print('MAX_CLOUD_SMOKE_TEST_OK')
if __name__=='__main__':
    p=argparse.ArgumentParser();g=p.add_mutually_exclusive_group(required=True);g.add_argument('--test',action='store_true');g.add_argument('--cloud',action='store_true');g.add_argument('--local',type=Path);g.add_argument('--child',type=Path,help=argparse.SUPPRESS);a=p.parse_args()
    if a.test:self_test();sys.exit(0)
    if a.child:
        (a.child/'aggregate.json').write_text(json.dumps(compute(a.child)));sys.exit(0)
    report=dict(state='BLOCKED_RESEARCH_ONLY',activation_authorized=False,prospective_receipt=False,orders_enabled=False,base_only=True,live_feature_parity_verified=False)
    try:
        if a.cloud:
            uri=os.environ.pop('NOVA_MAX_READONLY_DSN','');require(bool(uri),'read-only secret missing')
            with tempfile.TemporaryDirectory() as t:
                path=Path(t)/'seed.zip';path.write_bytes(read_seed(uri));del uri;report.update(isolated(path))
        else:report.update(isolated(a.local))
        report.update(base_replay_completed=True,source='neon_read_only' if a.cloud else 'local_archive',seed_hash_verified=True)
        print(json.dumps(report,allow_nan=False))
    except Exception as exc:
        report.update(base_replay_completed=False,error_type=type(exc).__name__);print(json.dumps(report));sys.exit(1)

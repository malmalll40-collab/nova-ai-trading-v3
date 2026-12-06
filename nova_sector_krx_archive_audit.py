"""Fixed six-session read-only audit of already archived official KRX index bundles.
No KIS/other provider requests, no DB writes, no signal or membership inference.
"""
import gzip,hashlib,io,json,os,argparse
from decimal import Decimal,InvalidOperation
from collections import Counter
DAYS=('20261126','20261127','20261130','20261201','20261202','20261203')
SERVICES={'KOSPI':'kospi_dd_trd','KOSDAQ':'kosdaq_dd_trd'}
ALL=set(SERVICES.values())|{'stk_bydd_trd','ksq_bydd_trd'}
LIMIT=64*1024*1024

SAFE_REASONS=frozenset(('scope','bundle hash','identity','response hashes','index rows','date','index identity','duplicate index','close','broad index mismatch'))

class AuditRejected(ValueError):
    pass

def require(ok,reason):
    if not ok:raise AuditRejected(reason)

def safe_reason(exc):
    return str(exc) if isinstance(exc,AuditRejected) and str(exc) in SAFE_REASONS else 'UNCLASSIFIED_VALIDATION_FAILURE'

def digest(b):return hashlib.sha256(b).hexdigest()

def canonical(p):return json.dumps(p,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()

def close_value(row):
    raw=row.get('CLSPRC_IDX')
    if raw is None:return None,'MISSING'
    if isinstance(raw,bool) or not isinstance(raw,(str,int,float)):return None,'INVALID_TYPE'
    if isinstance(raw,str) and raw.strip() in ('','-','--'):return None,'NOT_REPORTED'
    try:value=Decimal(str(raw).replace(',',''))
    except (InvalidOperation,ValueError):return None,'NOT_NUMERIC'
    if not value.is_finite():return None,'NOT_FINITE'
    if value<=0:return None,'NONPOSITIVE'
    if value>10**12:return None,'OUT_OF_RANGE'
    return value,None

def audit(row,allowed_days=DAYS):
    day,packed,h,n,summary=row
    require(day in allowed_days and 0<len(packed)<=LIMIT and type(n) is int and n>0,'scope')
    with gzip.GzipFile(fileobj=io.BytesIO(bytes(packed))) as f:raw=f.read(LIMIT+1)
    require(0<len(raw)<=LIMIT and digest(raw)==h,'bundle hash')
    p=json.loads(raw)
    require(set(p)==ALL and summary.get('day')==day and summary.get('source')=='KRX_OFFICIAL' and summary.get('complete') is True,'identity')
    hashes=summary.get('response_sha256')
    require(isinstance(hashes,dict) and hashes=={s:digest(canonical(v)) for s,v in p.items()},'response hashes')
    result={}
    for market,service in SERVICES.items():
        rows=p[service].get('OutBlock_1')
        require(isinstance(rows,list) and 0<len(rows)<=1000,'index rows')
        indexes={};quarantine={};seen=set();broad_count=0
        broad_names={'코스피','KOSPI'} if market=='KOSPI' else {'코스닥','KOSDAQ'}
        for r in rows:
            require(isinstance(r,dict) and r.get('BAS_DD')==day,'date')
            name=r.get('IDX_NM');group=r.get('IDX_CLSS','')
            require(isinstance(name,str) and 0<len(name.strip())<=120 and isinstance(group,str) and len(group)<=120,'index identity')
            identity=(group.strip(),name.strip())
            require(identity not in seen,'duplicate index')
            seen.add(identity)
            is_broad=identity[1] in broad_names
            if is_broad:broad_count+=1
            close,reason=close_value(r)
            if reason:
                # A non-broad unusable row cannot invalidate unrelated indices,
                # but it is never converted to zero or a usable price.
                require(not is_broad,'broad index mismatch')
                quarantine[identity]=reason
                continue
            indexes[identity]=close
        broad=[v for (_,name),v in indexes.items() if name in broad_names]
        require(broad_count==1 and len(broad)==1 and broad[0]==Decimal(str(summary['index_close'][market])),'broad index mismatch')
        result[market]={'valid':indexes,'quarantine':quarantine}
    return result

def coverage(daily):
    require(set(daily)<=set(DAYS),'scope')
    out={}
    for market in SERVICES:
        counts=Counter(k for d in daily.values() for k in d[market]['valid'])
        quarantined=Counter(reason for d in daily.values() for reason in d[market]['quarantine'].values())
        invalid_ids={k for d in daily.values() for k in d[market]['quarantine']}
        full={k for k,v in counts.items() if v==len(DAYS) and k not in invalid_ids}
        # Classification labels are provider metadata, not constituent verification.
        groups=Counter(k[0] or 'UNCLASSIFIED' for k in full)
        out[market]={'unique_index_identities':len(counts),'complete_six_session_identities':len(full),
                     'complete_identity_count_by_provider_class':dict(sorted(groups.items())),
                     'partial_index_identities':len(counts)-len(full),
                     'quarantined_rows':sum(quarantined.values()),
                     'quarantined_unique_identities':len(invalid_ids),
                     'quarantine_reasons':dict(sorted(quarantined.items()))}
    state='PARTIAL'
    if len(daily)==len(DAYS):
        state='AUDIT_COMPLETE_WITH_QUARANTINE' if any(m['quarantined_rows'] for m in out.values()) else 'AUDIT_COMPLETE'
    return {'state':state,
            'verified_sessions':sorted(daily),'missing_days':[d for d in DAYS if d not in daily],
            'markets':out,'index_identity_scope':'KRX_NAME_AND_CLASS_ONLY',
            'membership_verified':False,'program_data_verified':False,
            'twenty_session_history_verified':False,'independent_publication_verified':False,
            'provider_calls':0,'storage_written':False,'orders_enabled':False,'live_promotion_authorized':False}

def relative_strength_summary(daily):
    """Compute only 1/5-session features on the exact six-session panel.
    Never infer industrial classification, stock membership or 20-day strength.
    Aggregate output avoids redistribution of individual index price histories.
    """
    if set(daily)!=set(DAYS):
        return {'state':'INCOMPLETE','market_results':{},'live_promotion_authorized':False}
    from statistics import median
    markets={}
    for market in SERVICES:
        frames=[daily[d][market]['valid'] for d in DAYS]
        common=set.intersection(*(set(f) for f in frames))
        bad=set().union(*(set(daily[d][market]['quarantine']) for d in DAYS))
        common-=bad
        broad_names={'코스피','KOSPI'} if market=='KOSPI' else {'코스닥','KOSDAQ'}
        broad=[k for k in common if k[1] in broad_names]
        require(len(broad)==1,'broad index mismatch')
        benchmark=broad[0]
        def ret(k,n):return (frames[-1][k]/frames[-1-n][k]-1)*100
        market_returns={n:ret(benchmark,n) for n in (1,5)}
        candidates=sorted(common-{benchmark})
        excess={n:[ret(k,n)-market_returns[n] for k in candidates] for n in (1,5)}
        def metric(n):
            vals=excess[n]
            return {'benchmark_return_pct':round(float(market_returns[n]),6),
                    'outperforming':sum(x>0 for x in vals),'underperforming':sum(x<0 for x in vals),
                    'equal':sum(x==0 for x in vals),
                    'median_excess_pp':round(float(median(vals)),6) if vals else None}
        markets[market]={'complete_nonbenchmark_indices':len(candidates),
                         'one_session':metric(1),'five_sessions':metric(5),
                         'positive_both':sum(a>0 and b>0 for a,b in zip(excess[1],excess[5]))}
    return {'state':'RESEARCH_FEATURES_READY','first_day':DAYS[0],'last_day':DAYS[-1],
            'market_results':markets,'scope':'NONBENCHMARK_KRX_INDICES_NOT_VERIFIED_SECTORS',
            'twenty_session_available':False,'membership_verified':False,
            'historical_availability_verified':False,'program_data_verified':False,
            'research_only':True,'live_promotion_authorized':False,'orders_enabled':False}


def run(uri):
    import psycopg,certifi
    from nova_aae_max_cloud_smoke import parse
    opts=parse(uri);opts['sslrootcert']=certifi.where()
    daily={};rejected={}
    with psycopg.connect(**opts) as db,db.cursor() as cur:
        cur.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        cur.execute("SET LOCAL statement_timeout='20s'")
        cur.execute("SELECT current_database(),current_user,has_table_privilege(current_user,'nova_max_checkpoint_v1.stock_input','INSERT,UPDATE,DELETE,TRUNCATE')")
        require(cur.fetchone()==('neondb','nova_max_research_reader',False),'identity')
        for day in DAYS:
            cur.execute('SELECT day,body,digest,stock_rows,summary FROM nova_max_checkpoint_v1.stock_input WHERE day=%s',(day,))
            r=cur.fetchone()
            if r:
                try:daily[day]=audit(r)
                except (ValueError,KeyError,TypeError,OSError,EOFError) as exc:
                    rejected[day]=safe_reason(exc)
    report=coverage(daily)
    report['rejected_days']=rejected
    if rejected:report['state']='AUDIT_REJECTED'
    report['relative_strength']=relative_strength_summary(daily)
    return report

def self_test():
    def fixture(day,bad=None,broad_bad=False,duplicate=False):
        p={s:{'OutBlock_1':[]} for s in ALL}
        for m,s in SERVICES.items():
            p[s]['OutBlock_1']=[dict(BAS_DD=day,IDX_CLSS='대표지수',IDX_NM=m,CLSPRC_IDX='-' if broad_bad else '100'),dict(BAS_DD=day,IDX_CLSS='업종',IDX_NM='test',CLSPRC_IDX='101' if bad is None else bad)]
            if duplicate:p[s]['OutBlock_1'].append(dict(p[s]['OutBlock_1'][-1]))
        raw=canonical(p)
        return (day,gzip.compress(raw),digest(raw),2,dict(day=day,source='KRX_OFFICIAL',complete=True,index_close={m:100 for m in SERVICES},response_sha256={s:digest(canonical(v)) for s,v in p.items()}))
    daily={d:audit(fixture(d)) for d in DAYS}
    r=coverage(daily)
    assert r['state']=='AUDIT_COMPLETE' and r['markets']['KOSPI']['complete_six_session_identities']==2
    assert not r['membership_verified'] and not r['program_data_verified'] and r['provider_calls']==0
    daily.pop(DAYS[-1]);assert coverage(daily)['markets']['KOSPI']['complete_six_session_identities']==0
    a=list(fixture(DAYS[0]));a[2]='0'*64
    try:audit(a)
    except ValueError:pass
    else:raise AssertionError('hash mismatch accepted')
    a=list(fixture(DAYS[0]));a[4]['index_close']['KOSPI']=999
    try:audit(a)
    except ValueError:pass
    else:raise AssertionError('broad mismatch accepted')
    # A bad sector row stays unavailable and never completes the 6-day feature.
    q={d:audit(fixture(d,bad='-' if d==DAYS[0] else None)) for d in DAYS}
    x=coverage(q)
    assert x['state']=='AUDIT_COMPLETE_WITH_QUARANTINE'
    assert x['markets']['KOSPI']['complete_six_session_identities']==1
    assert x['markets']['KOSPI']['quarantined_rows']==1
    assert x['markets']['KOSPI']['quarantine_reasons']=={'NOT_REPORTED':1}
    for raw,reason in [('0','NONPOSITIVE'),('NaN','NOT_FINITE'),('invalid','NOT_NUMERIC'),(True,'INVALID_TYPE'),('1000000000001','OUT_OF_RANGE')]:
        assert close_value({'CLSPRC_IDX':raw})==(None,reason)
    assert close_value({})==(None,'MISSING')
    assert close_value({'CLSPRC_IDX':'1,234.50'})==(Decimal('1234.50'),None)
    for bad in (fixture(DAYS[0],broad_bad=True),fixture(DAYS[0],bad='-',duplicate=True)):
        try:audit(bad)
        except AuditRejected:pass
        else:raise AssertionError('invalid broad or duplicate accepted')
    # Equal, positive, and negative excess returns; one invalid close must
    # exclude the whole index from the complete six-session panel.
    panel={}
    for i,d in enumerate(DAYS):
        panel[d]={}
        for m in SERVICES:
            panel[d][m]={'valid':{('broad',m):Decimal(100+i),('other','up'):Decimal(100+2*i),
                              ('other','down'):Decimal(100-i),('other','same'):Decimal(100+i),
                              ('other','gap'):Decimal(100+3*i)},'quarantine':{}}
    for m in SERVICES:
        del panel[DAYS[2]][m]['valid'][('other','gap')]
        panel[DAYS[2]][m]['quarantine'][('other','gap')]='NOT_REPORTED'
    strength=relative_strength_summary(panel)
    assert strength['state']=='RESEARCH_FEATURES_READY' and not strength['twenty_session_available']
    for result in strength['market_results'].values():
        assert result['complete_nonbenchmark_indices']==3 and result['positive_both']==1
        assert result['five_sessions']=={'benchmark_return_pct':5.0,'outperforming':1,'underperforming':1,'equal':1,'median_excess_pp':0.0}
        assert result['one_session']['outperforming']==1
    panel.pop(DAYS[0])
    assert relative_strength_summary(panel)['state']=='INCOMPLETE'
    assert safe_reason(AuditRejected('response hashes'))=='response hashes'
    assert safe_reason(ValueError('private provider detail'))=='UNCLASSIFIED_VALIDATION_FAILURE'
    assert safe_reason(AuditRejected('unrecognized'))=='UNCLASSIFIED_VALIDATION_FAILURE'
    print('SECTOR_KRX_ARCHIVE_AUDIT_SYNTHETIC_OK')

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--test',action='store_true');a=p.parse_args()
    if a.test:self_test()
    else:
        try:
            report=run(os.environ.pop('NOVA_MAX_READONLY_DSN'))
            print(json.dumps(report,ensure_ascii=False,allow_nan=False))
            if report['state'] not in ('AUDIT_COMPLETE','AUDIT_COMPLETE_WITH_QUARANTINE'):raise SystemExit(1)
        except Exception as e:
            print(json.dumps({'state':'AUDIT_FAILED','error_type':type(e).__name__,'reason':safe_reason(e),'provider_calls':0,'orders_enabled':False}))
            raise SystemExit(1) from None

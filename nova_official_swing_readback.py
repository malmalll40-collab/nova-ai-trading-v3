"""Fixed historical 110-session replay through existing restricted collector identity.
All SQL read-only. Separate official archive mirror and normalized daily stage.
No provider calls, orders, prospective signal, model promotion or raw outputs.
"""
from datetime import date,datetime
import json,os
from krx_calendar_verified import get_krx_calendar
from nova_official_swing_input import validate,old_rows,collect_old_rows,require,WINDOW,BASE,session_window
import research_krx_archive as archive
from research_v30.volume_daily_stage import verify
from nova_official_volume_sensitivity import evaluate,diagnostics
DAY='20261204'
# Fixed existing program-research panel, not selected on sensitivity results.
PANEL=('000660.KS','005930.KS','373220.KS','005380.KS','011200.KS',
       '086520.KQ','247540.KQ','196170.KQ','028300.KQ','058470.KQ')
DAYS=('20261126','20261127','20261130','20261201','20261202','20261203','20261204')
FINAL_DIGEST='65744c200159f91ec070e5983fed9f270177708cefa4be0bc24188bc9d3c5699'
ROLE='nova_volume_collector'
def options(dsn):
    from psycopg.conninfo import conninfo_to_dict
    p=conninfo_to_dict(dsn)
    require(p.get('dbname')=='nova_research' and p.get('user')==ROLE and p.get('host','').endswith('.neon.tech') and ',' not in p['host'] and p.get('sslmode') in ('require','verify-ca','verify-full') and not p.get('hostaddr') and not p.get('options') and not p.get('service'),'DSN_SCOPE')
    return p
def scope(c,db):
    c.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
    c.execute("SET LOCAL statement_timeout='60s'")
    require(c.execute('SELECT current_database(),current_user').fetchone()==(db,ROLE),'IDENTITY')
def run(dsn):
    import psycopg
    options(dsn)
    cal=get_krx_calendar(date.fromisoformat(DAY))
    days=session_window(cal,DAY)
    require(tuple(d for d in days if d>BASE)==DAYS,'SESSION_SEQUENCE')
    old={d for d in days if d<=BASE};months={d[:6] for d in old}
    rows={s:[] for s in PANEL}
    monthly_reads=0;legacy_parses=0;batch_parses=0;stage_panel_reads=0;matched_rows=0
    with psycopg.connect(dsn,dbname='neondb',connect_timeout=10) as c:
        scope(c,'neondb')
        require(c.execute("SELECT has_table_privilege(current_user,'nova_energy_pro_archive_read.chunk','INSERT,UPDATE,DELETE,TRUNCATE')").fetchone()==(False,),'MIRROR_READONLY')
        manifests=c.execute('SELECT body,coverage FROM nova_energy_pro_archive_read.manifest LIMIT 2').fetchall()
        require(len(manifests)==1,'MANIFEST')
        m=archive.manifest(bytes(manifests[0][0]))
        require(archive.sha(bytes(manifests[0][1]))==m['coverage_sha256'],'COVERAGE')
        members=c.execute('SELECT name,rows,sha FROM nova_energy_pro_archive_read.verified_member').fetchall()
        require(len(members)==len(m['members']) and all(name in m['members'] and count==m['members'][name]['rows'] and sha==m['members'][name]['sha256'] for name,count,sha in members),'MEMBERS')
        for market,suffix in (('KOSPI','.KS'),('KOSDAQ','.KQ')):
            chunks=[x for x in m['chunks'] if x['market']==market and x['month'] in months]
            require(len(chunks)<=8 and {x['month'] for x in chunks}==months,'MONTHS')
            for x in chunks:
                r=c.execute('SELECT body FROM nova_energy_pro_archive_read.chunk WHERE name=%s',(x['file'],)).fetchone()
                require(r is not None,'CHUNK_MISSING')
                body=archive.chunk(bytes(r[0]),x)
                monthly_reads+=1
                wanted={s for s in PANEL if s.endswith(suffix)}
                batch=collect_old_rows(body,market,wanted,old);batch_parses+=1
                for s in sorted(wanted):
                    legacy=old_rows(body,market,s,old);legacy_parses+=1
                    require(batch[s]==legacy,'BATCH_MONTHLY_MISMATCH')
                    matched_rows+=len(legacy)
                    rows[s].extend(batch[s])
    count=0
    with psycopg.connect(dsn,connect_timeout=10) as c:
        scope(c,'nova_research')
        for d in DAYS:
            iso=date.fromisoformat(d).isoformat()
            q=verify(c,iso,FINAL_DIGEST if d==DAY else None)
            count+=q['stock_rows']
            panel=c.execute('SELECT code,market,payload FROM nova_volume_stage.stock WHERE day=%s AND code=ANY(%s) ORDER BY market,code',(iso,[s[:6] for s in PANEL])).fetchall()
            stage_panel_reads+=1
            seen=set()
            for code,market,p in panel:
                require(market in ('KOSPI','KOSDAQ'),'STAGE_MARKET')
                s=code+('.KS' if market=='KOSPI' else '.KQ')
                if s not in rows:continue
                require(s not in seen and p['ISU_CD']==code and p['market']==market and p['BAS_DD']==d,'STAGE_ROW_ID')
                seen.add(s)
                fields=dict(Open='TDD_OPNPRC',High='TDD_HGPRC',Low='TDD_LWPRC',Close='TDD_CLSPRC',Volume='ACC_TRDVOL',shares='LIST_SHRS',delta='CMPPREVDD_PRC')
                rows[s].append(dict(symbol=s,day=iso,**{k:p[v] for k,v in fields.items()}))
    require(count==19401,'STAGE_TOTAL')
    result=[]
    for s,r in rows.items():
        try:
            frame=validate(sorted(r,key=lambda x:x['day']),[date.fromisoformat(d).isoformat() for d in days],s)
            result.append(dict(symbol=s,state='OFFICIAL_RESEARCH_INPUT_READY',sessions=len(frame),sensitivity=evaluate(frame)))
        except ValueError as e:
            reason=str(e)
            expected={date.fromisoformat(d).isoformat() for d in days}
            actual=[x['day'] for x in r]
            result.append(dict(symbol=s,state='BLOCKED',reason=reason if reason in ('HISTORY_GAP','PRICE_CHAIN_BREAK','SHARE_CHANGE','INVALID_BAR','SYMBOL_SCOPE') else 'VALIDATION_FAILED',
                observed_sessions=len(set(actual)),missing_days=sorted(expected-set(actual))[:10],duplicate_rows=len(actual)-len(set(actual)),share_changes=diagnostics(r)))
    ready=[r for r in result if r['state']=='OFFICIAL_RESEARCH_INPUT_READY']
    aggregates={}
    for ratio in ('1.0','0.95','0.9','0.8'):
        counts=('raw_changes','strict_changes','participation_changes','buy_count','mature_buys','positive_5d')
        aggregates[ratio]={k:sum(r['sensitivity']['variants'][ratio][k] for r in ready) for k in counts}
    aggregate_patterns={}
    for ratio in ('1.0','0.95','0.9','0.8'):
        counts=('evaluated','status_changes','candidate_changes','score_changes','candidates','mature_candidates','positive_5d')
        aggregate_patterns[ratio]={k:sum(r['sensitivity']['pattern_variants'][ratio][k] for r in ready) for k in counts}
    return dict(batch_readback=dict(monthly_payload_reads=monthly_reads,legacy_csv_parses=legacy_parses,batch_csv_parses=batch_parses,matched_monthly_rows=matched_rows,stage_panel_queries=stage_panel_reads,legacy_stage_panel_queries=len(DAYS)*len(PANEL),monthly_equivalence_verified=True,stage_full_digest_verified=True,production_load_many_executed=False),aggregate_pattern_sensitivity=aggregate_patterns,panel_size=len(PANEL),ready_symbols=len(ready),blocked_symbols=len(PANEL)-len(ready),aggregate_sensitivity=aggregates,state='READBACK_COMPLETE',day=DAY,window_start=days[0],expected_sessions=len(days),symbols=result,verified_stage_days=len(DAYS),verified_stage_rows=count,provider_calls=0,minute_calls=0,db_write=False,research_only=True,signal_authorized=False,orders_enabled=False,independent_inventory_verified=False)
if __name__=='__main__':
    try:print(json.dumps(run(os.environ['NOVA_VOLUME_RESEARCH_DSN']),allow_nan=False))
    except Exception as e:
        print(json.dumps(dict(state='READBACK_BLOCKED',error_type=type(e).__name__,provider_calls=0,orders_enabled=False)))
        raise SystemExit(1) from None

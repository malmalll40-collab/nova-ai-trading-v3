"""Read-only fixed multi-window coverage and existing production stats audit.
Do not change live gates, use shortened history, or label KRX as KIS.
"""
from collections import Counter
from datetime import date
from hashlib import sha256
import json,os
import pandas as pd
from engine import Config,WARMUP,feature_frame,decide
from signal_quality import quality_gate
from signal_stats import signal_performance,MIN_TRAIN,MIN_VALIDATION,TRAIN_FRACTION
from quality_validation import HORIZON
from nova_official_swing_input import session_window,collect_old_rows,require,BASE,FIELDS
from nova_official_swing_readback import options,scope,DAY,DAYS,FINAL_DIGEST,PANEL
from nova_official_market_coverage import classify,values
from research_v30.volume_daily_stage import verify
from krx_calendar_verified import get_krx_calendar
import research_krx_archive as archive
WINDOWS=(330,420,550,650)
LONG=max(WINDOWS)
LIMIT=60

def bounds(n):
    h=HORIZON['스윙']
    split=max(WARMUP+h+1,min(n-h-1,int(n*TRAIN_FRACTION)))
    # Inclusive decision indexes; actual BUY observations can only be fewer.
    train=max(0,(split-h-1-(WARMUP-1))//(h+1)+1)
    validation=max(0,(n-h-1-split)//(h+1)+1)
    return dict(bars=n,split=split,max_train=train,max_validation=validation,
                sufficient_in_principle=train>=MIN_TRAIN and validation>=MIN_VALIDATION)

def panel(inventory):
    selected=set(PANEL)
    for suffix in ('.KS','.KQ'):
        candidates=sorted((s for s in inventory if s.endswith(suffix) and s not in selected),
                          key=lambda s:(sha256(('NOVA_LONG_FIXED_DEC04_V1:'+s).encode()).hexdigest(),s))
        selected.update(candidates[:25])
    require(len(selected)==LIMIT and selected.issubset(inventory),'PANEL_SCOPE')
    return sorted(selected)

def validation_rejection(stats):
    """Diagnose the frozen training-selected role; never select on validation.
    Preserve signal_stats as the sole selection/validation authority.
    """
    roles=stats['roles']
    selected=stats.get('selected_id')
    if selected is None:
        return 'NO_POSITIVE_TRAIN_ROLE' if any(r['train_sufficient'] for r in roles) else 'TRAIN_SAMPLE_SHORT'
    row=next((r for r in roles if r['id']==selected),None)
    require(row is not None,'SELECTED_ROLE_MISSING')
    if stats['selected_validation_positive']:
        return 'VALIDATION_PASS_ACTIVE' if stats['selected_active_now'] else 'VALIDATION_PASS_INACTIVE'
    val=row['validation']
    if not row['validation_sufficient']:return 'SELECTED_VALIDATION_SAMPLE_SHORT'
    if val['mean_net_pct'] is None or val['mean_net_pct']<=0:return 'VALIDATION_NET_NONPOSITIVE'
    if val['hit_pct'] is None or val['hit_pct']<=50:return 'VALIDATION_HIT_NOT_ABOVE_50'
    if (val['wilson_lower_pct'] or 0)<40:return 'VALIDATION_CONFIDENCE_LOW'
    return 'VALIDATION_OTHER_HOLD'

def audit(rows,days):
    h={d:r for d,r in rows.items()}
    reason,suffix,flags=classify(h,days)
    result=dict(state=reason,clean_suffix=suffix,issues=sorted(flags))
    if reason!='READY':return result
    f=feature_frame(pd.DataFrame([h[d][:5] for d in days],columns=FIELDS,index=pd.to_datetime(days,format='%Y%m%d')),'스윙')
    require(len(days) in WINDOWS and len(f)==len(days),'CLEANING')
    cfg=Config.for_mode('스윙')
    d=decide(f,cfg);q=quality_gate(f,cfg,raw_signal=d.signal)
    stats=signal_performance(f,cfg)
    return dict(result,validation_reason=validation_rejection(stats),train_sufficient_roles=sum(r['train_sufficient'] for r in stats['roles']),
                validation_sufficient_roles=sum(r['validation_sufficient'] for r in stats['roles']),
                selected_validation_positive=stats['selected_validation_positive'],
                selected_active_now=stats['selected_active_now'],raw_buy=d.signal=='BUY',
                strict_buy=q['strict_signal']=='BUY')

def window_reports(history,days,symbols):
    require(len(days)==LONG and days==sorted(set(days)),'WINDOW_SCOPE')
    out={}
    for n in WINDOWS:
        window=days[-n:]
        markets={}
        for market,suffix in (('KOSPI','.KS'),('KOSDAQ','.KQ')):
            rr=[audit(history[s],window) for s in symbols if s.endswith(suffix)]
            states=Counter(r['state'] for r in rr);ready=[r for r in rr if r['state']=='READY']
            markets[market]=dict(panel=len(rr),states=dict(states),ready=len(ready),
                validation_reasons=dict(sorted(Counter(r['validation_reason'] for r in ready).items())),
                sufficient_train=sum(r['train_sufficient_roles']>0 for r in ready),
                sufficient_validation=sum(r['validation_sufficient_roles']>0 for r in ready),
                positive_selected=sum(r['selected_validation_positive'] for r in ready),
                positive_and_active=sum(r['selected_validation_positive'] and r['selected_active_now'] for r in ready),
                strict_buy=sum(r['strict_buy'] for r in ready),
                joint_strict_and_validated=sum(r['strict_buy'] and r['selected_validation_positive'] and r['selected_active_now'] for r in ready),
                suffix_ge_110=sum(r['clean_suffix']>=110 for r in rr))
        out[str(n)]=dict(first_day=window[0],last_day=window[-1],markets=markets)
    return out

def run(dsn):
    import psycopg
    options(dsn)
    days=session_window(get_krx_calendar(date.fromisoformat(DAY)),DAY,LONG)
    require(tuple(d for d in days if d>BASE)==DAYS,'SESSION_SEQUENCE')
    count=0
    with psycopg.connect(dsn,connect_timeout=10) as c:
        scope(c,'nova_research')
        latest=c.execute('SELECT code,market FROM nova_volume_stage.stock WHERE day=%s',(date.fromisoformat(DAY).isoformat(),)).fetchall()
        inv={code+('.KS' if market=='KOSPI' else '.KQ') for code,market in latest if market in ('KOSPI','KOSDAQ') and len(code)==6 and code.isascii() and code.isdigit()}
        symbols=panel(inv);history={s:{} for s in symbols}
        for day in DAYS:
            iso=date.fromisoformat(day).isoformat()
            q=verify(c,iso,FINAL_DIGEST if day==DAY else None);count+=q['stock_rows']
            records=c.execute('SELECT code,market,payload FROM nova_volume_stage.stock WHERE day=%s AND code=ANY(%s)',(iso,[s[:6] for s in symbols])).fetchall()
            for code,market,p in records:
                require(market in ('KOSPI','KOSDAQ'),'MARKET')
                s=code+('.KS' if market=='KOSPI' else '.KQ')
                if s not in history:continue
                require(day not in history[s] and p['ISU_CD']==code and p['market']==market and p['BAS_DD']==day,'ROW_ID')
                history[s][day]=values(p)
    require(count==19401,'STAGE_TOTAL')
    old={d for d in days if d<=BASE};months={d[:6] for d in old}
    reads=0
    with psycopg.connect(dsn,dbname='neondb',connect_timeout=10) as c:
        scope(c,'neondb')
        require(c.execute("SELECT has_table_privilege(current_user,'nova_energy_pro_archive_read.chunk','INSERT,UPDATE,DELETE,TRUNCATE')").fetchone()==(False,),'READONLY')
        records=c.execute('SELECT body,coverage FROM nova_energy_pro_archive_read.manifest LIMIT 2').fetchall()
        require(len(records)==1,'MANIFEST')
        m=archive.manifest(bytes(records[0][0]))
        require(archive.sha(bytes(records[0][1]))==m['coverage_sha256'],'COVERAGE')
        members=c.execute('SELECT name,rows,sha FROM nova_energy_pro_archive_read.verified_member').fetchall()
        require(len(members)==len(m['members']) and all(n in m['members'] and r==m['members'][n]['rows'] and h==m['members'][n]['sha256'] for n,r,h in members),'MEMBERS')
        chunks=[x for x in m['chunks'] if x['market'] in ('KOSPI','KOSDAQ') and x['month'] in months]
        require(len(chunks)<=68 and {(x['market'],x['month']) for x in chunks}=={(market,month) for market in ('KOSPI','KOSDAQ') for month in months},'CHUNKS')
        for x in chunks:
            market=x['market'];suffix='.KS' if market=='KOSPI' else '.KQ'
            r=c.execute('SELECT body FROM nova_energy_pro_archive_read.chunk WHERE name=%s',(x['file'],)).fetchone()
            require(r is not None,'CHUNK')
            body=archive.chunk(bytes(r[0]),x);reads+=1
            batch=collect_old_rows(body,market,{s for s in symbols if s.endswith(suffix)},old)
            for s,rr in batch.items():
                for row in rr:
                    day=row['day'].replace('-','')
                    require(day not in history[s],'DUPLICATE')
                    v=tuple(row[k] for k in (*FIELDS,'shares','delta'))
                    o,h,l,p,vol,shares,delta=v
                    history[s][day]=v if all(type(x) is int for x in v) and 0<l<=min(o,p)<=max(o,p)<=h and vol>0 and shares>0 else None
    out=window_reports(history,days,symbols);missing=Counter()
    for d in days:
        n=sum(d not in h for h in history.values())
        if n>=LIMIT//2:missing[d]=n
    from nova_official_share_turnover import compare
    turnover=compare(history,days,symbols)
    from nova_official_volume_robustness import summarize,observed_envelope,summarize_missed,summarize_recovery
    robustness=summarize(history,days,symbols)
    observed=observed_envelope(history,days,symbols)
    missed=summarize_missed(history,days,symbols,baseline_report=robustness)
    from nova_recovery_context import ContextAudit
    context=ContextAudit(history,days,symbols)
    recovery=summarize_recovery(history,days,symbols,baseline_report=robustness,context_audit=context)
    recovery_context=context.report(recovery)
    from nova_official_contiguous_segments import summarize as segment_summary
    segment_report=segment_summary(history,days,symbols,baseline_report=robustness)
    from nova_recovery_segments import compare as recovery_segments
    expanded_recovery=recovery_segments(history,days,symbols,segment_report=segment_report,recovery_report=recovery)
    from nova_official_panel_breadth import summarize as breadth_summary
    breadth_report=breadth_summary(history,days,symbols,segment_report=segment_report)
    return dict(expanded_recovery=expanded_recovery,recovery_context=recovery_context,breadth_temporal_stability=breadth_report['filter_replay']['temporal_stability'],breadth_filter_replay=breadth_report['filter_replay'],panel_breadth=breadth_report,contiguous_segments=segment_report,early_recovery=recovery,missed_upside=missed,observed_gap_stress=observed,volume_robustness=robustness,share_turnover_comparison=turnover,state='LONG_WINDOW_READBACK_COMPLETE',first_day=days[0],last_day=DAY,bounds=[bounds(n) for n in (110,*WINDOWS)],
        window_comparisons=out,markets=out['330']['markets'],common_gap_dates=dict(missing),monthly_reads=reads,verified_stage_rows=count,
        latest_inventory_sampling=True,financial_gate_applied=False,independent_holdout=False,
        research_only=True,signal_authorized=False,orders_enabled=False,provider_calls=0,db_write=False)

if __name__=='__main__':
    try:print(json.dumps(run(os.environ['NOVA_VOLUME_RESEARCH_DSN']),allow_nan=False))
    except Exception as e:
        print(json.dumps(dict(state='LONG_WINDOW_BLOCKED',error_type=type(e).__name__,provider_calls=0,orders_enabled=False)))
        raise SystemExit(1) from None

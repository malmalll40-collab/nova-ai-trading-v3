"""Read-only outcome audit of actual stored forward observations.
Missing decisions remain explicit; no inferred signals, no live promotion.
Same five-session next-open return, adverse excursion and independent paths.
"""
from datetime import date,datetime,timedelta
from math import isfinite
from collections import Counter
import pandas as pd
from engine import Config
from krx_publication import local,split_sessions,KST
from krx_calendar_verified import get_krx_session_dates,get_krx_calendar
from nova_official_contiguous_segments import segments
from nova_official_market_nonoverlap import outcome,HORIZON
from nova_official_swing_input import FIELDS
import nova_breadth_forward_snapshot as snap
import nova_breadth_forward_evidence as evidence
import nova_breadth_dedicated_store as store
import nova_breadth_verified_input as source

POLICIES=('baseline','exclude_weak','mixed_only')
MIN_TRADES=30

def require(ok,code):
    if not ok:raise ValueError(code)

def stats():
    return dict(decisions=0,selected=0,entries=0,overlap=0,matured=0,pending=0,unavailable=0,wins=0,clean=0,adverse=0,net_sum=0.,eligible_opportunities=0,clean_opportunities=0,clean_captured=0)

def result_for(rows,days):
    if len(days)!=HORIZON+1 or segments(rows,days)!=[days]:raise ValueError('OUTCOME_GAP_OR_BREAK')
    f=pd.DataFrame([rows[d][:5] for d in days],columns=FIELDS)
    net,mae=outcome(f,0,Config.for_mode('스윙'))
    require(isfinite(net) and isfinite(mae),'OUTCOME_INVALID')
    return net,mae

def session_open(day):
    return local(get_krx_calendar(day).session_open(day.isoformat()).to_pydatetime())

def observation_progress(window,by_day,now):
    stored=[];missing=[];awaiting=[];future=[]
    for d in window:
        label=d.isoformat()
        if d in by_day:
            require(d<=now.date(),'FUTURE_OBSERVATION')
            stored.append(label)
        elif d>now.date():future.append(label)
        elif d==now.date() and now<session_open(d):awaiting.append(label)
        else:missing.append(label)
    due=len(stored)+len(missing)
    return dict(planned_sessions=len(window),due_sessions=due,stored_sessions=len(stored),
                missing_sessions=len(missing),awaiting_open_sessions=len(awaiting),future_sessions=len(future),
                observation_coverage_pct=round(100*len(stored)/due,2) if due else None,
                stored_dates=stored,missing_dates=missing,awaiting_open_dates=awaiting,
                next_unopened_date=(awaiting+future)[0] if awaiting or future else None)

def validate_stored_clock(prepared,opened,stored,now):
    # A valid pre-open observation is already auditable before the opening bell.
    require(prepared<=stored<=now and stored<opened and
            (stored-prepared).total_seconds()<=120,'STORED_CLOCK')

def policy_tradeoffs(market):
    baseline=market['baseline']
    out={}
    for name,q in market.items():
        require(q['decisions']==baseline['decisions'] and
                q['eligible_opportunities']==baseline['eligible_opportunities'] and
                q['clean_opportunities']==baseline['clean_opportunities'] and
                0<=q['selected']<=baseline['selected'] and
                0<=q['clean_captured']<=baseline['clean_captured'],'POLICY_OPPORTUNITY_RECONCILIATION')
        # Matched decision opportunities, not differences between independent entry paths.
        withheld=baseline['selected']-q['selected']
        missed=baseline['clean_captured']-q['clean_captured']
        require(0<=missed<=withheld,'WITHHELD_RECONCILIATION')
        out[name]=dict(withheld_decisions=withheld,withheld_clean_opportunities=missed,
            retained_clean_pct=round(100*q['clean_captured']/baseline['clean_captured'],2)
                if baseline['clean_captured'] else None,
            withheld_clean_pct=round(100*missed/baseline['clean_captured'],2)
                if baseline['clean_captured'] else None,
            descriptive_only=True)
    return out

def outcome_failure(exc):
    if isinstance(exc,KeyError):return 'MISSING_FIELD_OR_BAR'
    if isinstance(exc,TypeError):return 'INVALID_FIELD_TYPE'
    code=str(exc)
    return code if code in ('OUTCOME_GAP_OR_BREAK','OUTCOME_INVALID','PRIOR_BAR_CHANGED',
                            'OUTCOME_UNAVAILABLE') else 'OTHER_VALIDATION_FAILURE'

def audit(observations,*,sessions,now,load):
    now=local(now);sessions=list(sessions)
    require(sessions==sorted(set(sessions)),'CALENDAR')
    window=[d for d in sessions if d>=snap.FIRST][:snap.MAX_SESSIONS]
    require(len(window)==snap.MAX_SESSIONS,'WINDOW')
    by_day={d:obj for d,obj in observations}
    require(len(by_day)==len(observations) and set(by_day)<=set(window),'OBSERVATION_SCOPE')
    progress=observation_progress(window,by_day,now)
    missing_dates=set(progress['missing_dates'])
    published=set(split_sessions(now,sessions)[0])
    coverage=Counter();totals={m:{p:stats() for p in POLICIES} for m in ('KOSPI','KOSDAQ')}
    panel_coverage={market:dict(panel_symbols=sum(s.endswith(suffix) for s in snap.PANEL),
                                evaluated=0,unavailable=0)
                    for market,suffix in (('KOSPI','.KS'),('KOSDAQ','.KQ'))}
    outcome_coverage={m:Counter() for m in totals}
    last={}
    for d in window:
        if d>now.date():continue
        obj=by_day.get(d)
        if obj is None:
            if d.isoformat() in missing_dates:coverage['missing_observation']+=1
            continue
        coverage['stored_observation']+=1
        i=sessions.index(d)
        require(i>0 and len(sessions[i-1:i+HORIZON])==HORIZON+1,'OUTCOME_WINDOW')
        dates=sessions[i-1:i+HORIZON];labels=[x.strftime('%Y%m%d') for x in dates]
        decision=obj['decision'];require(decision['asof']==labels[0] and decision['entry_day']==d.isoformat(),'DECISION_DATE')
        rr=decision['rows'];require([r['symbol'] for r in rr]==list(snap.PANEL),'PANEL_ROWS')
        ready=all(x in published for x in dates)
        for row in rr:
            s=row['symbol'];market='KOSPI' if s.endswith('.KS') else 'KOSDAQ'
            require(row['state'] in ('EVALUATED','UNAVAILABLE') and all(type(row[p]) is bool for p in POLICIES),'DECISION_STATE')
            require(not row['exclude_weak'] or row['baseline'],'POLICY_ORDER')
            require(not row['mixed_only'] or row['exclude_weak'],'POLICY_ORDER')
            panel_coverage[market][row['state'].lower()]+=1
            if row['state']=='UNAVAILABLE':
                require(not any(row[p] for p in POLICIES),'UNAVAILABLE_SELECTED')
                coverage['unavailable_symbol_decision']+=1;continue
            state='PENDING';net=mae=None
            if ready:
                try:
                    bars={day:load(s,day) for day in labels}
                    seed=obj['inputs'][s][-1]
                    require(seed is not None and list(bars[labels[0]])==list(seed),'PRIOR_BAR_CHANGED')
                    net,mae=result_for(bars,labels);state='MATURED'
                except (ValueError,KeyError,TypeError) as exc:
                    state='UNAVAILABLE'
                    outcome_coverage[market]['reason_'+outcome_failure(exc)]+=1
            outcome_coverage[market][state.lower()]+=1
            clean=state=='MATURED' and net>=3 and mae>-5
            for p in POLICIES:
                q=totals[market][p];q['decisions']+=1
                if state=='MATURED':
                    q['eligible_opportunities']+=1;q['clean_opportunities']+=int(clean)
                    q['clean_captured']+=int(clean and row[p])
                if not row[p]:continue
                q['selected']+=1
                key=(s,p)
                # Historical rule skips decisions on the prior position exit day.
                if i-1<=last.get(key,-1):
                    q['overlap']+=1;continue
                last[key]=i+HORIZON-1;q['entries']+=1
                if state=='MATURED':
                    q['matured']+=1;q['wins']+=int(net>0);q['clean']+=int(clean);q['adverse']+=int(mae<=-5);q['net_sum']+=net
                else:q[state.lower()]+=1
    for market in totals.values():
        for q in market.values():
            n=q['matured'];net=q.pop('net_sum')
            require(q['entries']==n+q['pending']+q['unavailable'],'ENTRY_RECONCILIATION')
            q.update(mean_net_pct=round(net/n,4) if n>=MIN_TRADES else None,
                     hit_pct=round(100*q['wins']/n,2) if n>=MIN_TRADES else None,
                     clean_precision_pct=round(100*q['clean']/n,2) if n>=MIN_TRADES else None,
                     adverse_pct=round(100*q['adverse']/n,2) if n>=MIN_TRADES else None,
                     clean_capture_pct=round(100*q['clean_captured']/q['clean_opportunities'],2) if q['clean_opportunities'] else None,
                     sufficient_for_descriptive_rates=n>=MIN_TRADES)
    tradeoffs={m:policy_tradeoffs(q) for m,q in totals.items()}
    for m,q in outcome_coverage.items():
        require(sum(q[k] for k in ('matured','pending','unavailable'))==panel_coverage[m]['evaluated'],
                'OUTCOME_COVERAGE_RECONCILIATION')
        require(sum(v for k,v in q.items() if k.startswith('reason_'))==q['unavailable'],
                'OUTCOME_REASON_RECONCILIATION')
    for q in panel_coverage.values():
        expected=progress['due_sessions']*q['panel_symbols']
        missing=progress['missing_sessions']*q['panel_symbols']
        require(q['evaluated']+q['unavailable']+missing==expected,'PANEL_COVERAGE_RECONCILIATION')
        q.update(expected_decisions=expected,missing_session_decisions=missing,
                 evaluated_pct=round(100*q['evaluated']/expected,2) if expected else None)
    return dict(state='FORWARD_DESCRIPTIVE_ONLY' if observations else 'NO_EVIDENCE',coverage=dict(coverage),observation_progress=progress,panel_coverage=panel_coverage,markets=totals,policy_tradeoffs=tradeoffs,
                outcome_coverage={m:dict(q) for m,q in outcome_coverage.items()},
                horizon=HORIZON,min_matured_per_policy_market=MIN_TRADES,observed_paths_only=True,
                missing_observations_can_change_paths=True,independent_holdout=False,prospective_qualified=False,
                performance_established=False,signal_authorized=False,orders_enabled=False,db_write=False,provider_calls=0)

def read(source_dsn,writer_dsn,*,now):
    import psycopg
    now=local(now);source.options(source_dsn);store.options(writer_dsn)
    sessions=get_krx_session_dates(snap.FIRST-timedelta(days=10),snap.FIRST+timedelta(days=150))
    observations=[]
    with psycopg.connect(writer_dsn,connect_timeout=5) as c:
        c.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY')
        store.scope(c)
        records=c.execute(f'SELECT entry_day,prepared_at,entry_open,digest,packed,stored_at FROM {store.TABLE} ORDER BY entry_day LIMIT 61').fetchall()
        require(len(records)<=60,'CAP')
        for day,prepared,opened,digest,packed,stored in records:
            validate_stored_clock(prepared,opened,stored,now)
            packed=bytes(packed);evidence.verify(packed,digest);obj=evidence.unpack(packed,digest)
            d=obj['decision']
            require(d['entry_day']==day.isoformat() and local(datetime.fromisoformat(d['prepared_at']))==prepared
                    and local(datetime.fromisoformat(d['entry_open']))==opened,'STORED_METADATA')
            observations.append((day,obj))
    cache={}
    with psycopg.connect(source_dsn,connect_timeout=10) as c:
        source.scope(c,'nova_research')
        def load(s,day):
            if day not in cache:
                h={x:{} for x in snap.PANEL}
                try:
                    source.verified_daily(c,h,day,now)
                    cache[day]={x:r.get(day) for x,r in h.items()}
                except (ValueError,KeyError,TypeError):cache[day]={}
            row=cache[day].get(s)
            require(row is not None,'OUTCOME_UNAVAILABLE')
            return row
        return audit(observations,sessions=sessions,now=now,load=load)

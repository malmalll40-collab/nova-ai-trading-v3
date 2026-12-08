"""Explicit operator runner, disabled by default; no scheduler or DDL."""
import argparse,json,os
from pathlib import Path
import nova_atr_forward_source as source
import nova_atr_forward_store as store
import nova_atr_forward_outcomes as outcomes

def run(mode,root=None,*,apply=False,env=None):
    env=os.environ if env is None else env
    if mode not in ('observe','outcomes') or (mode=='outcomes' and apply):raise ValueError('MODE')
    if env.get('NOVA_ATR_FORWARD_ENABLED')!='1':return dict(state='DISABLED',provider_calls=0,orders_enabled=False)
    dsn=env.get('NOVA_ATR_SOURCE_READ_DSN','').strip();writer=env.get('NOVA_ATR_WRITER_DSN','').strip()
    if not dsn or ((apply or mode=='outcomes') and not writer):raise ValueError('CONFIGURATION')
    if mode=='outcomes':return outcomes.run(dsn,writer)
    q=source.prepare(root,dsn)
    if apply:return store.persist(writer,q)
    return dict(state='ATR_PREFLIGHT_ONLY',asof=q['asof'],candidate_count=sum(len(r['rows']) for r in q['reports'].values()),eligible_history_count=sum(r['eligible_history_count'] for r in q['reports'].values()),provider_calls=0,orders_enabled=False,independent_observation_verified=False)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('mode',choices=['observe','outcomes']);p.add_argument('--root',type=Path,help='Pinned local ZIP directory; omit to restore verified Neon CSV members');p.add_argument('--apply',action='store_true');a=p.parse_args()
    try:print(json.dumps(run(a.mode,a.root,apply=a.apply),allow_nan=False))
    except Exception as exc:
        print(json.dumps(dict(state='ATR_RESEARCH_BLOCKED',error_type=type(exc).__name__,orders_enabled=False)))
        raise SystemExit(1) from None

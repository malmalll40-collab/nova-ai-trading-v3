"""Explicit operator runner, disabled by default; no scheduler or DDL."""
import argparse,json,os
from pathlib import Path
import nova_atr_forward_source as source
import nova_atr_forward_store as store
import nova_atr_forward_outcomes as outcomes

def run(mode,root=None,*,apply=False,env=None,cache_dir=None):
    env=os.environ if env is None else env
    if mode not in ('observe','outcomes','prewarm','preflight') or (mode!='observe' and apply) or (root is not None and cache_dir is not None):raise ValueError('MODE')
    if mode!='preflight' and env.get('NOVA_ATR_FORWARD_ENABLED')!='1':return dict(state='DISABLED',provider_calls=0,orders_enabled=False)
    dsn=env.get('NOVA_ATR_SOURCE_READ_DSN','').strip();writer=env.get('NOVA_ATR_WRITER_DSN','').strip()
    if not dsn or ((apply or mode in ('outcomes','preflight')) and not writer):raise ValueError('CONFIGURATION')
    if mode=='preflight':
        from nova_atr_connection_preflight import run as preflight
        return preflight(dsn,writer)
    if mode=='outcomes':return outcomes.run(dsn,writer)
    if mode=='prewarm':
        if cache_dir is None or root is not None:raise ValueError('CACHE_DIR_REQUIRED')
        from nova_atr_history_cache import prewarm
        return prewarm(dsn,cache_dir)
    q=source.prepare(root,dsn) if cache_dir is None else source.prepare(root,dsn,cache_dir=cache_dir)
    if apply:return store.persist(writer,q)
    return dict(state='ATR_PREFLIGHT_ONLY',asof=q['asof'],candidate_count=sum(len(r['rows']) for r in q['reports'].values()),eligible_history_count=sum(r['eligible_history_count'] for r in q['reports'].values()),provider_calls=0,orders_enabled=False,independent_observation_verified=False)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('mode',choices=['observe','outcomes','prewarm','preflight']);p.add_argument('--root',type=Path,help='Pinned local ZIP directory; omit to restore verified Neon CSV members');p.add_argument('--cache-dir',type=Path);p.add_argument('--apply',action='store_true');a=p.parse_args()
    try:print(json.dumps(run(a.mode,a.root,apply=a.apply,cache_dir=a.cache_dir),allow_nan=False))
    except Exception as exc:
        print(json.dumps(dict(state='ATR_RESEARCH_BLOCKED',error_type=type(exc).__name__,orders_enabled=False)))
        raise SystemExit(1) from None

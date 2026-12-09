"""Operator-only forward observation entry point, default disabled.
No scheduler, no provider calls, no runtime DDL. Writer credentials separate.
"""
import os
def run(cache_dir,*,apply=False,env=None,mode="observe"):
    if mode not in ("observe","outcomes") or (mode=="outcomes" and apply):raise ValueError("MODE")
    env=os.environ if env is None else env
    if env.get("NOVA_EVOLUTION_FORWARD_ENABLED")!="1":
        return dict(state="DISABLED",provider_calls=0,orders_enabled=False,signal_authorized=False)
    source=env.get("NOVA_ATR_SOURCE_READ_DSN","").strip()
    writer=env.get("NOVA_EVOLUTION_WRITER_DSN","").strip()
    if not source or cache_dir is None or ((apply or mode=="outcomes") and not writer):raise ValueError("CONFIGURATION")
    if mode=="outcomes":
        from nova_evolution_forward_outcomes import run as evaluate
        return evaluate(source,writer,cache_dir)
    from nova_evolution_forward_source import prepare
    q=prepare(source,cache_dir)
    if apply:
        from nova_evolution_forward_store import persist
        return persist(writer,q)
    from nova_evolution_forward_batch import validate
    validate(q)
    return dict(state="EVOLUTION_PREFLIGHT_ONLY",asof=q["asof"],entry_day=q["entry_day"],
                observed_count=sum(len(x["receipts"]) for x in q["reports"].values()),
                missing_count=sum(len(x["unavailable"]) for x in q["reports"].values()),
                provider_calls=0,orders_enabled=False,signal_authorized=False,independent_observation_verified=False)

if __name__=="__main__":
    import argparse,json
    from pathlib import Path
    p=argparse.ArgumentParser();p.add_argument("--mode",choices=["observe","outcomes"],default="observe");p.add_argument("--cache-dir",type=Path,required=True);p.add_argument("--apply",action="store_true")
    a=p.parse_args()
    try:print(json.dumps(run(a.cache_dir,apply=a.apply,mode=a.mode),allow_nan=False))
    except Exception as e:
        print(json.dumps(dict(state="EVOLUTION_BLOCKED",error_type=type(e).__name__,orders_enabled=False)))
        raise SystemExit(1) from None

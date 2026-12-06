"""Short private in-process cache; caller holds the existing endpoint lock."""
from copy import deepcopy
from datetime import time
import time as monotonic_clock
from recommendation_freshness import targets,clock
def run(dsn,now):
    from nova_hybrid_archive_preview import run as load
    return load(dsn,now)

TTL=30
_entry=None

def read(dsn,now):
    global _entry
    moment=clock(now)
    day=targets(moment).get('completed')
    # Never reuse a report across a completed-session boundary or before settlement.
    cacheable=bool(dsn and day and (day!=moment.strftime('%Y%m%d') or moment.time()>=time(18)))
    key=(dsn,day)
    tick=monotonic_clock.monotonic()
    if cacheable and _entry and _entry[0]==key and 0<=tick-_entry[1]<TTL:
        return dict(deepcopy(_entry[2]),read_cache='HIT',read_cache_age_seconds=round(tick-_entry[1],2))
    _entry=None
    q=run(dsn,moment)
    # Empty, unavailable, incomplete archive and conflicting data must be reread.
    if cacheable and q.get('day','').replace('-','')==day and q.get('ready',0)>0 and q.get('missing_archive_days')==[] and q.get('conflicts')==[]:
        _entry=(key,monotonic_clock.monotonic(),deepcopy(q))
    return dict(q,read_cache='MISS',read_cache_age_seconds=0)

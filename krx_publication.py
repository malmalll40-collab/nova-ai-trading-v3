"""Conservative KRX Open API publication eligibility (KST), not a data guarantee."""
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

KST=ZoneInfo("Asia/Seoul")
PUBLICATION=time(8,0)
## Existing isolated historical/interactive collector windows remain unchanged.
FIRST_REQUEST=time(8,15)
SECOND_REQUEST=time(11,15)
# Earlier slots apply only to the official daily archive, not other collectors.
ARCHIVE_FIRST_REQUEST=PUBLICATION
ARCHIVE_SECOND_REQUEST=time(8,20)
ARCHIVE_EVENING_REQUEST=time(19,30)

def local(now):
    if not isinstance(now,datetime) or now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("timezone-aware analysis time required")
    return now.astimezone(KST)

def split_sessions(now,sessions):
    """Only eligible on/after 08:00 of next reviewed exchange session.
    Input includes current session if applicable, including non-trading dates
    through a reviewed calendar. A missing next session never implies release.
    """
    now=local(now)
    ds=list(sessions)
    if any(type(d) is not date or d.weekday()>=5 for d in ds) or ds!=sorted(set(ds)):
        raise ValueError("invalid reviewed sessions")
    completed=[d for d in ds if d<now.date()]
    eligible=[d for d,nxt in zip(ds,ds[1:]) if nxt<now.date() or (nxt==now.date() and now.time()>=PUBLICATION)]
    return eligible,[d for d in completed if d not in eligible]

def request_slot(now,sessions):
    now=local(now)
    if now.date() not in sessions or now.time()<ARCHIVE_FIRST_REQUEST:return None
    suffix=("-published-evening" if now.time()>=ARCHIVE_EVENING_REQUEST else
            "-published-late" if now.time()>=ARCHIVE_SECOND_REQUEST else "-published-early")
    return now.date().isoformat()+suffix

def latest_published(now,sessions):
    eligible,_=split_sessions(now,sessions)
    return eligible[-1] if eligible else None

def self_test():
    ds=[date(2026,12,d) for d in (1,2,3,4,7,8)]
    def at(d,h,m=0):return datetime(2026,12,d,h,m,tzinfo=KST)
    assert latest_published(at(4,7,59),ds)==date(2026,12,2)
    assert latest_published(at(4,8),ds)==date(2026,12,3)
    assert latest_published(at(4,22),ds)==date(2026,12,3)
    assert latest_published(at(5,12),ds)==date(2026,12,3)
    assert latest_published(at(7,7,59),ds)==date(2026,12,3)
    assert latest_published(at(7,8),ds)==date(2026,12,4)
    assert split_sessions(at(4,7,59),ds)[1]==[date(2026,12,3)]
    assert request_slot(at(4,7,59),ds) is None
    assert request_slot(at(4,8),ds)=="2026-12-04-published-early"
    assert request_slot(at(4,8,19),ds)=="2026-12-04-published-early"
    assert request_slot(at(4,8,20),ds)=="2026-12-04-published-late"
    assert request_slot(at(4,19,29),ds)=="2026-12-04-published-late"
    assert request_slot(at(4,19,30),ds)=="2026-12-04-published-evening"
    assert request_slot(at(7,8,2),ds)=="2026-12-07-published-early"
    assert request_slot(at(5,12),ds) is None
    # Holiday gap: Friday release deferred until next reviewed session.
    assert latest_published(at(7,12),[date(2026,12,3),date(2026,12,4),date(2026,12,8)])==date(2026,12,3)
    print("PUBLICATION_KST_BOUNDARIES_OK")

if __name__=="__main__":self_test()

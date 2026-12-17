from datetime import datetime, timezone, timedelta
import pandas as pd
import pytest
import nova_long_frozen_source as s
import nova_adaptive_multifactor_v1 as v1

def fixture():
    days=["20261125"]
    frames={m:pd.DataFrame(dict(day=days,code=["000001"])) for m in v1.MARKETS}
    index={m:{"20261125":100.} for m in v1.MARKETS}
    panel={m:["000001"] for m in v1.MARKETS}
    now=datetime(2026,12,22,tzinfo=timezone.utc)
    return frames,index,days,panel,now

def test_append_verified_and_missing():
    frames,index,days,panel,now=fixture()
    required=["20261126","20261127"]
    def fetch(day):
        return day,b"x","a"*64,2,{"index_close":{m:101. for m in v1.MARKETS}},now
    def unpack(row,day,prior,cutoff):
        return {m:pd.DataFrame(dict(day=[day],code=["000001"])) for m in v1.MARKETS},prior,row[2]
    out,ix,ds,proof=s.append_days(frames,index,days,panel,required,fetch,now,unpack,base_counts={})
    assert ds==days+required and len(proof)==2
    assert all(len(x)==3 for x in out.values()) and all(set(x)==set(ds) for x in ix.values())
    with pytest.raises(ValueError,match="MISSING_ARCHIVE_DAY"): s.append_days(frames,index,days,panel,required,lambda d:None,now,unpack,base_counts={})

def test_append_refuses_late_evidence():
    frames,index,days,panel,now=fixture()
    with pytest.raises(ValueError,match="LATE_OR_WRONG_ARCHIVE_DAY"):
        s.append_days(frames,index,days,panel,["20261126"],lambda d:(d,b"x","a"*64,2,{},now+timedelta(seconds=1)),now,base_counts={})

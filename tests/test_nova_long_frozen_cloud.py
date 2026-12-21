from datetime import date, datetime, time, timedelta
import hashlib
import io
import zipfile

import pytest
import nova_long_frozen_cloud as c
import nova_long_frozen_forward as f

PIN="a"*40
SOURCE="b"*64
ENV={"NOVA_LONG_FROZEN_REVIEWED_SHA":PIN,"NOVA_LONG_FROZEN_KEY":"22"*32,
     "NOVA_ATR_SOURCE_READ_DSN":"postgresql://nova_atr_source_reader:fake@db.example/neondb?sslmode=require","GITHUB_RUN_ID":"42"}
NOW=datetime(2026,12,22,8,30,tzinfo=c.KST)
DAYS=["20261221"]
SCOPE=("20261221","20261222","2026-12-22T09:00:00+09:00")
SELECTIONS={m:dict(regime="D",eligible=1,picks={a:None if a=="cash" else "000001" for a in f.ARMS})
            for m in ("KOSPI","KOSDAQ")}


def sessions(start,end):
    return [start+timedelta(days=i) for i in range((end-start).days+1)
            if (start+timedelta(days=i)).weekday()<5]

def opening(day):
    return datetime.combine(day,time(9),c.KST)

def sc(now,**kwargs):
    return c.scope(now,sessions=sessions,opening=opening,**kwargs)

def read(*args):
    return {},{},DAYS,{},SOURCE

def select(*args):
    return SELECTIONS

def fetch(*args):
    pass

def receipt():
    return c.capture(ENV,"unused",clock=lambda:NOW,read=read,select=select,
                     scope_for=sc,fetch=fetch)

def archive(q):
    b=io.BytesIO()
    with zipfile.ZipFile(b,"w") as z:
        z.writestr(c.MEMBER,c.canonical(q))
    return b.getvalue()

def metadata(data,stamp=NOW+timedelta(minutes=1)):
    run=dict(id=42,path=c.WORKFLOW,event="schedule",repository=dict(id=c.REPO_ID),
             head_repository=dict(id=c.REPO_ID),head_branch="main",run_attempt=1,
             status="completed",conclusion="success",head_sha=PIN,
             created_at=(NOW-timedelta(minutes=2)).isoformat(),
             run_started_at=(NOW-timedelta(minutes=1)).isoformat(),
             updated_at=(stamp+timedelta(minutes=1)).isoformat())
    art=dict(id=7,name="long-frozen-preopen-42",expired=False,size_in_bytes=len(data),
             digest="sha256:"+hashlib.sha256(data).hexdigest(),created_at=stamp.isoformat(),
             workflow_run=dict(id=42,repository_id=c.REPO_ID,head_repository_id=c.REPO_ID,
                               head_branch="main",head_sha=PIN))
    return run,dict(total_count=1,artifacts=[art])

class Client:
    def __init__(self,data,stamp=NOW+timedelta(minutes=1)):
        self.data=data
        self.run,self.listing=metadata(data,stamp)
    def get(self,path):
        return self.listing if "/artifacts?" in path else self.run
    def download(self,aid):
        assert aid==7
        return self.data

def review(client):
    return c.review(ENV,"unused",42,client=client,clock=lambda:NOW+timedelta(hours=3),
                    read=read,select=select,scope_for=sc,head_check=lambda *a:None,fetch=fetch)

def test_scope_enforces_fixed_cohort_and_opening():
    assert sc(NOW)==SCOPE
    assert sc(NOW.replace(hour=7,minute=59)) is None
    assert sc(NOW.replace(minute=55)) is None
    assert sc(NOW.replace(day=21)) is None
    ds=c.cohort(sessions)
    assert len(ds)==65
    assert sc(datetime.combine(ds[60],time(8,30),c.KST)) is not None
    assert sc(datetime.combine(ds[61],time(8,30),c.KST)) is None
    assert c.scope(NOW,sessions=sessions,opening=lambda d:NOW+timedelta(minutes=1)) is None

def test_closed_gate_does_not_download_or_read():
    def forbidden(*a):
        raise AssertionError("must not access source")
    assert c.capture(ENV,"unused",clock=lambda:NOW.replace(hour=9),read=forbidden,
                     select=forbidden,scope_for=sc,fetch=forbidden) is None

def test_source_gap_is_not_a_cash_day():
    def missing(*a):
        raise ValueError("MISSING_ARCHIVE_DAY:20261221")
    with pytest.raises(ValueError,match="MISSING_ARCHIVE_DAY"):
        c.capture(ENV,"unused",clock=lambda:NOW,read=missing,scope_for=sc,fetch=fetch)

def test_capture_rechecks_deadline_after_computation():
    times=iter([NOW,NOW.replace(minute=55)])
    with pytest.raises(ValueError,match="DEADLINE"):
        c.capture(ENV,"unused",clock=lambda:next(times),read=read,select=select,scope_for=sc,fetch=fetch)

def test_capture_only_hmac_and_counts():
    q=receipt()
    assert q["state"]=="LONG_FORWARD_PREOPEN_DRAFT"
    assert q["decision_day"]=="20261221" and q["entry_day"]=="20261222"
    assert q["source_sha256"]==c.pinned_source(SOURCE,PIN)
    assert "000001" not in c.canonical(q).decode()
    assert q["signal_authorized"] is False and q["external_provenance_verified"] is False

def test_independent_review_rebuilds_receipt():
    q=review(Client(archive(receipt())))
    assert q["receipt_verified"] and q["external_provenance_verified"]
    assert not q["performance_verified"] and not q["signal_authorized"]

def test_tampering_or_late_upload_fails():
    q=receipt()
    q["commitment_hmac_sha256"]="0"*64
    with pytest.raises(ValueError,match="RECONSTRUCTION"):
        review(Client(archive(q)))
    with pytest.raises(ValueError,match="ARTIFACT_PREOPEN"):
        review(Client(archive(receipt()),stamp=NOW.replace(minute=56)))

def test_wrong_origin_and_bad_hash_fail():
    client=Client(archive(receipt()))
    client.run["head_branch"]="other"
    with pytest.raises(ValueError,match="RUN_ORIGIN"):
        review(client)
    client=Client(archive(receipt()))
    client.listing["artifacts"][0]["digest"]="sha256:"+"0"*64
    with pytest.raises(ValueError,match="ZIP_HASH"):
        review(client)

def test_automatic_inventory_does_not_accept_duplicate_capture():
    class Inventory:
        def __init__(self,ids):self.ids=ids
        def get(self,path):
            if "/workflows/" in path:
                return dict(total_count=len(self.ids),workflow_runs=[dict(id=i) for i in self.ids])
            rid=int(path.split("/")[3])
            return dict(total_count=1,artifacts=[dict(name=f"long-frozen-preopen-{rid}")])
    assert c.find_capture(Inventory([]),NOW) is None
    assert c.find_capture(Inventory([42]),NOW)==42
    with pytest.raises(ValueError,match="DUPLICATE_CAPTURE"):
        c.find_capture(Inventory([42,43]),NOW)

def test_seed_transport_rejects_wrong_bytes(monkeypatch,tmp_path):
    import boto3
    class Bad:
        def get_object(self,**kw):
            assert kw==dict(Bucket=c.BUCKET,Key=c.OBJECT_KEY)
            return {"ContentLength":3,"Body":io.BytesIO(b"bad")}
        def close(self):pass
    monkeypatch.setattr(boto3,"client",lambda *a,**k:Bad())
    out=tmp_path/"seed.zip"
    with pytest.raises(ValueError,match="STORAGE_OBJECT_HASH"):
        c.fetch_pack({"NOVA_LONG_FROZEN_STORAGE_ID":"test",
                      "NOVA_LONG_FROZEN_STORAGE_SECRET":"test"},out)
    assert not out.exists()

def test_only_tls_reader_dsn():
    assert c.source_dsn(ENV)==ENV["NOVA_ATR_SOURCE_READ_DSN"]
    for dsn in ("postgresql://owner:secret@db.example/neondb?sslmode=require",
                "postgresql://nova_atr_source_reader:secret@db.example/neondb?sslmode=disable"):
        with pytest.raises(ValueError,match="SOURCE_DSN_CONFIGURATION"):
            c.source_dsn(dict(ENV,NOVA_ATR_SOURCE_READ_DSN=dsn))

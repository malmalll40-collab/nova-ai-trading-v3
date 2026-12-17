"""Pinned locally derived research seed, no cloud upload or write authority."""
import gzip
import hashlib
import io
import json
from pathlib import Path
import zipfile
import numpy as np
import pandas as pd
import nova_adaptive_multifactor_v1 as v1
import nova_composite_discovery as cd
import nova_atr_down_index_source as idx
import nova_long_frozen_forward as f

PACK_SHA256="c65761b9e08f263e1aa1dd91ba231b3d6720471e68d95c721ff8ecfb36d772b1"
MANIFEST_SHA256="cf25461a1a5ee33ed3342c9dcc939dc653c2a4d7ab7ade26775623cd86f3e3ce"
MAX_PACK=16*1024*1024
MAX_STOCK_RAW=19*1024*1024
MEMBER_LIMITS={"manifest.json":4096,"KOSPI.csv.gz":8*1024*1024,
               "KOSDAQ.csv.gz":8*1024*1024,"index.csv":128*1024}
COUNTS={"KOSPI":222646,"KOSDAQ":228585}

def sha(x):return hashlib.sha256(x).hexdigest()

def load(path):
    path=Path(path)
    f.need(path.is_file(),"SEED_PACK_MISSING")
    f.need(0<path.stat().st_size<=MAX_PACK,"SEED_PACK_SIZE")
    body=path.read_bytes()
    f.need(0<len(body)<=MAX_PACK and sha(body)==PACK_SHA256,"SEED_PACK_HASH")
    with zipfile.ZipFile(io.BytesIO(body)) as z:
        infos=z.infolist()
        f.need(len(infos)==len(MEMBER_LIMITS) and {i.filename for i in infos}==set(MEMBER_LIMITS),"SEED_MEMBERS")
        for i in infos:
            f.need(0<i.file_size<=MEMBER_LIMITS[i.filename] and i.compress_type==zipfile.ZIP_STORED and not i.flag_bits&1,"SEED_MEMBER_SIZE")
        raw=z.read("manifest.json")
        f.need(sha(raw)==MANIFEST_SHA256,"SEED_MANIFEST_HASH")
        q=json.loads(raw)
        frozen,_=f.manifest()
        f.need(q["state"]=="VERIFIED_LOCAL_DERIVED_SEED" and q["source_first"]=="20161128" and q["source_last"]=="20261125" and q["sessions"]==2450,"SEED_SCOPE")
        f.need(q["panel_sha256"]==frozen["fixed_panel_sha256"] and q["source_annual_sha256"]==dict(zip(map(str,range(2016,2024)),cd.PINS)) and q["source_recent_sha256"]==cd.RECENT and q["source_index_sha256"]==idx.SEED_SHA,"SEED_SOURCE")
        f.need(set(q["members"])==set(MEMBER_LIMITS)-{"manifest.json"},"SEED_METADATA")
        index_raw=z.read("index.csv")
        f.need(sha(index_raw)==q["members"]["index.csv"]["sha256"],"SEED_INDEX_HASH")
        ix=pd.read_csv(io.BytesIO(index_raw),dtype={"day":str,"market":str},float_precision="round_trip")
        f.need(list(ix.columns)==["day","market","close"] and len(ix)==4900==q["members"]["index.csv"]["rows"] and not ix.duplicated(["day","market"]).any(),"SEED_INDEX_ROWS")
        f.need(set(ix.market)==set(v1.MARKETS) and np.isfinite(ix.close).all() and ix.close.gt(0).all(),"SEED_INDEX_VALUES")
        days=sorted(ix.day.unique())
        f.need(len(days)==2450 and days[0]=="20161128" and days[-1]=="20261125" and all(f.valid_day(d) for d in days),"SEED_CALENDAR")
        index={m:dict(zip(ix.loc[ix.market.eq(m),"day"],ix.loc[ix.market.eq(m),"close"])) for m in v1.MARKETS}
        f.need(all(set(x)==set(days) for x in index.values()),"SEED_INDEX_COVERAGE")
        frames={}
        panel={}
        for m in v1.MARKETS:
            name=m+".csv.gz"
            entry=q["members"][name]
            gz=z.read(name)
            f.need(sha(gz)==entry["sha256"],"SEED_STOCK_HASH")
            with gzip.GzipFile(fileobj=io.BytesIO(gz)) as g:
                data=g.read(MAX_STOCK_RAW+1)
            f.need(len(data)<=MAX_STOCK_RAW and sha(data)==entry["raw_sha256"],"SEED_STOCK_RAW_HASH")
            frame=pd.read_csv(io.BytesIO(data),dtype={"day":str,"code":str},float_precision="round_trip")
            f.need(list(frame.columns)==cd.NAMES and len(frame)==entry["rows"]==COUNTS[m],"SEED_STOCK_ROWS")
            f.need(frame.day.isin(days).all() and not frame.duplicated(["day","code"]).any(),"SEED_STOCK_IDENTITY")
            frames[m]=frame
            panel[m]=sorted(frame.code.unique())
        f.need(f.panel_digest(panel)==q["panel_sha256"],"SEED_PANEL")
    return frames,index,days,panel,PACK_SHA256

def read_prefix(pack,dsn,decision,cutoff):
    """Same guarded daily source as the raw local bridge; no new credentials."""
    from nova_long_frozen_source import append_verified_prefix
    frames,index,days,panel,seed_hash=load(pack)
    return append_verified_prefix(frames,index,days,panel,
        dict(compact_seed_sha256=seed_hash,manifest_sha256=MANIFEST_SHA256),
        dsn,decision,cutoff)

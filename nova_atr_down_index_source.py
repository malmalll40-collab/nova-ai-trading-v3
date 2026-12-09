"""Read-only verified index bridge for down-regime ATR research.
Not an active runner, storage writer, scheduler, or live signal.
"""
import csv
import hashlib
import io
import math
from datetime import date
import nova_atr_forward_contract as base
import nova_atr_forward_source as src
import nova_atr_down_forward_contract as down

SEED_SHA="65f04eed245d764cde4cbf8ac42e1a6b775ee6895dffdc80f873b459f0b1af81"
DATE_SHA="e59b8bbaf336f637bc99179608cca53834309ce07345c5918fdfe5e91295cfc6"
MARKETS=("KOSPI","KOSDAQ")

def positive(value):
    if isinstance(value,bool):
        raise ValueError("INDEX_NUMBER")
    x=float(value)
    if not math.isfinite(x) or x<=0:
        raise ValueError("INDEX_NUMBER")
    return x

def seed(raw,days):
    raw=bytes(raw)
    if hashlib.sha256(raw).hexdigest()!=SEED_SHA:
        raise ValueError("INDEX_SEED_HASH")
    if len(days)!=729 or days!=sorted(set(days)) or hashlib.sha256(",".join(days).encode()).hexdigest()!=DATE_SHA:
        raise ValueError("INDEX_SEED_DATES")
    reader=csv.DictReader(io.StringIO(raw.decode("utf-8")))
    if reader.fieldnames!=["day","market","close"]:
        raise ValueError("INDEX_HEADER")
    result={m:{} for m in MARKETS}
    for row in reader:
        m,day=row["market"],row["day"]
        if m not in result or day not in days or day in result[m]:
            raise ValueError("INDEX_IDENTITY")
        result[m][day]=positive(row["close"])
    if any(set(v)!=set(days) for v in result.values()):
        raise ValueError("INDEX_COVERAGE")
    return result

def append_verified(index,expected_days,rows,observed_at):
    """Only append a contiguous official bundle prefix verified by existing unpack.
    expected_days must be derived from the reviewed calendar by the caller.
    Revalidates raw archive digest, service dates, reconstructed metadata and
    stored timestamp. Never accepts summary-only index closes.
    """
    if expected_days!=sorted(set(expected_days)) or [r[0] for r in rows]!=expected_days:
        raise ValueError("INDEX_ARCHIVE_GAP")
    out={m:dict(index[m]) for m in MARKETS}
    if any(set(out[m])!=set(out[MARKETS[0]]) for m in MARKETS):
        raise ValueError("INDEX_PREFIX_SCOPE")
    prior=dict(src.d.BASE_COUNTS)
    proofs=[]
    for day,row in zip(expected_days,rows):
        if any(day in out[m] or (out[m] and day<=max(out[m])) for m in MARKETS):
            raise ValueError("INDEX_REWRITE")
        _,prior,digest=src.unpack(row,day,prior,observed_at)
        closes=row[4].get("index_close")
        if not isinstance(closes,dict) or set(closes)!=set(MARKETS):
            raise ValueError("INDEX_CLOSES")
        for m in MARKETS:
            out[m][day]=positive(closes[m])
        proofs.append([day,digest])
    return out,proofs

def prior_window(index,days,session):
    if days!=sorted(set(days)) or session not in days:
        raise ValueError("INDEX_CALENDAR")
    i=days.index(session)
    if i<21:
        raise ValueError("INDEX_WARMUP")
    window=days[i-21:i]
    if any(d not in index for d in window):
        raise ValueError("INDEX_WINDOW_GAP")
    return [positive(index[d]) for d in window]

def evaluate(prefix,i,market,index,days,entry_session):
    """Evaluate a verified continuous stock prefix with dated index windows.
    The next session must immediately follow the completed signal bar.
    Caller retains calendar/publication and source timestamp admission checks.
    """
    if market not in MARKETS or i<0 or i>=len(prefix):
        raise ValueError("INDEX_MARKET_OR_ANCHOR")
    anchor=str(prefix.day.iloc[i]);signal=str(prefix.day.iloc[-1])
    if entry_session not in days or days.index(entry_session)==0 or days[days.index(entry_session)-1]!=signal:
        raise ValueError("INDEX_ENTRY_SCOPE")
    return down.candidates(prefix,i,prior_window(index[market],days,anchor),
                           prior_window(index[market],days,entry_session))

def read_seed(db,days):
    """Explicit existing read-only transaction; no automatic grants."""
    if db.execute("SELECT current_database(),current_user").fetchone()!=("neondb","nova_atr_source_reader"):
        raise ValueError("SOURCE_IDENTITY")
    if db.execute("SELECT has_table_privilege(current_user,'nova_krx_archive_v1.index_seed','INSERT,UPDATE,DELETE,TRUNCATE')").fetchone()!=(False,):
        raise ValueError("SOURCE_WRITE_PRIVILEGE")
    rows=db.execute("SELECT body FROM nova_krx_archive_v1.index_seed LIMIT 2").fetchall()
    if len(rows)!=1:
        raise ValueError("INDEX_SEED_COUNT")
    return seed(rows[0][0],days)

"""Frozen research-only candle definitions; no provider, DB, signals or orders.
Approximate quantitative definitions, not an assertion of predictive value.
Input must be one verified contiguous completed-session price segment.
"""
import numpy as np
import pandas as pd

PAIRS=(
 ("hammer","hanging_man"),("inverted_hammer","shooting_star"),
 ("bullish_engulfing","bearish_engulfing"),("piercing","dark_cloud"),
 ("bullish_harami","bearish_harami"),("tweezer_bottom","tweezer_top"),
 ("morning_star","evening_star"),("three_white_soldiers","three_black_crows"),
 ("bullish_harami_cross","bearish_harami_cross"),("bullish_abandoned_baby","bearish_abandoned_baby"),
)
PATTERNS=tuple(n for pair in PAIRS for n in pair)
HORIZONS=(1,3,5,10,20)

def masks(g):
    raw=g[["open","high","low","close"]].astype(float)
    if not np.isfinite(raw.to_numpy()).all() or (raw<=0).any().any() or (raw.high<raw[["open","close"]].max(axis=1)).any() or (raw.low>raw[["open","close"]].min(axis=1)).any():
        raise ValueError("INVALID_OHLC")
    out={}
    for sign in (1,-1):
        # Reflection swaps high/low and reverses trend; no future inputs.
        o=sign*raw.open;c=sign*raw.close
        h=raw.high if sign==1 else -raw.low
        l=raw.low if sign==1 else -raw.high
        r=h-l;b=(c-o).abs();top=pd.concat([o,c],axis=1).max(axis=1);bot=pd.concat([o,c],axis=1).min(axis=1)
        up=c>o;dn=c<o;doji=(r>0)&(b<=.1*r)
        prior=(c.shift(1)<c.shift(6))
        prior2=(c.shift(2)<c.shift(7))
        prior3=(c.shift(3)<c.shift(8))
        body=(r>0)&(b>=.1*r)&(b<=.4*r)
        long=(r>0)&(b>=.6*r)
        lowtail=body&(bot-l>=2*b)&(h-top<=.3*b)
        hightail=body&(h-top>=2*b)&(bot-l<=.3*b)
        prevlong=long.shift(1,fill_value=False)&dn.shift(1,fill_value=False)
        mid=(o.shift()+c.shift())/2
        engulf=prior2&dn.shift(1,fill_value=False)&up&(o<=c.shift())&(c>=o.shift())&(b>b.shift())
        pierce=prior2&prevlong&up&(o<l.shift())&(c>mid)&(c<o.shift())
        inside=(top<=top.shift())&(bot>=bot.shift())&(b<=.5*b.shift())
        harami=prior2&prevlong&inside&(~doji)&up
        tweezer=prior2&dn.shift(1,fill_value=False)&up&((l-l.shift()).abs()<=.1*pd.concat([r,r.shift()],axis=1).max(axis=1))&(r>0)&(r.shift()>0)
        star=prior3&long.shift(2,fill_value=False)&dn.shift(2,fill_value=False)&(b.shift(1)<=.4*b.shift(2))&(top.shift(1)<bot.shift(2))&up&long&(c>(o.shift(2)+c.shift(2))/2)
        soldiers=prior3&up&up.shift(1,fill_value=False)&up.shift(2,fill_value=False)&long&long.shift(1,fill_value=False)&long.shift(2,fill_value=False)&(c>c.shift())&(c.shift()>c.shift(2))&(o>=bot.shift())&(o<=top.shift())&(o.shift()>=bot.shift(2))&(o.shift()<=top.shift(2))
        cross=prior2&prevlong&inside&doji
        abandoned=star&doji.shift(1,fill_value=False)&(h.shift(1)<l.shift(2))&(l>h.shift(1))
        vals=(prior&lowtail,prior&hightail,engulf,pierce,harami,tweezer,star,soldiers,cross,abandoned)
        # Hanging man / shooting star are same geometry in an uptrend,
        # not reflected hammer geometry. Use original geometry for both.
        if sign==-1:
            vals=(prior&hightail,prior&lowtail,*vals[2:])
        for pair,v in zip(PAIRS,vals):
            out[pair[0 if sign==1 else 1]]=v.fillna(False).astype(bool)
    return pd.DataFrame(out,index=g.index)[list(PATTERNS)]

def audit_segment(g,states):
    """Descriptive event study, non-overlap per pattern/horizon across one segment.
    No claim of portfolio PnL; bearish patterns are risk diagnostics, not short trades.
    Unknown outcomes count separately; no selection on future availability.
    """
    m=masks(g);n=len(g);report=[]
    if len(states)!=n or any(s not in ("A","D","S","V","U") for s in states):raise ValueError("REGIME_SCOPE")
    opens=g.open.to_numpy(float);closes=g.close.to_numpy(float);lows=g.low.to_numpy(float)
    for j,name in enumerate(PATTERNS):
        direction="up" if j%2==0 else "down"
        hits=np.flatnonzero(m[name].to_numpy())
        for h in HORIZONS:
            bins={};last=-1
            for i in hits:
                if i<=last:continue
                last=i+h
                for group in ("all",states[i]):
                    q=bins.setdefault(group,dict(events=0,resolved=0,unknown=0,directional_hits=0,net_sum=0.,stress_sum=0.,adverse=0))
                    q["events"]+=1
                    if i+h>=n:q["unknown"]+=1;continue
                    entry=opens[i+1];exit_=closes[i+h]
                    q["resolved"]+=1
                    q["directional_hits"]+=int(exit_>entry if direction=="up" else exit_<entry)
                    q["net_sum"]+=100*(exit_*(1-.0015)/(entry*(1+.0015))-1)
                    q["stress_sum"]+=100*(exit_*(1-.003)/(entry*(1+.003))-1)
                    q["adverse"]+=int(lows[i+1:i+h+1].min()/entry-1<=-.05)
            for group,q in bins.items():
                report.append(dict(pattern=name,direction=direction,horizon=h,regime=group,**q))
    return report

def audit(stock_zip,index_csv,panel_offset=100):
    """Fixed 200-stock recent archive replay. U denotes unknown market regime.
    Same pinned source/panel as the resumed missed-winner research.
    Counts aggregate per segment; no portfolio or independent validation claim.
    """
    import zipfile
    from nova_rebound_entry_research import STOCK_SHA,INDEX_SHA,MARKETS,COLS,NAMES,file_sha,panel,segments,require
    from nova_regime_breakout_research import regimes
    require(file_sha(stock_zip)==STOCK_SHA and file_sha(index_csv)==INDEX_SHA,"SOURCE_HASH")
    index=pd.read_csv(index_csv,dtype={"day":str})
    days=sorted(index.day.unique())
    require(len(days)==729 and days[0]=="20231127" and days[-1]=="20261125","CALENDAR")
    states=regimes(index,days)
    report={}
    with zipfile.ZipFile(stock_zip) as z:
        for market in MARKETS:
            files=sorted(n for n in z.namelist() if n.startswith(market+"_") and n.endswith(".csv"))
            require(len(files)==4,"ARCHIVE_SCOPE")
            dtype={"BAS_DD":str,"ISU_CD":str}
            first=pd.read_csv(z.open(files[0]),usecols=COLS,dtype=dtype)
            codes=panel(first.loc[first.BAS_DD.eq(days[0]),"ISU_CD"],100,panel_offset)
            require(len(codes)==100,"PANEL")
            frames=[];seen=set()
            for name in files:
                for chunk in pd.read_csv(z.open(name),usecols=COLS,dtype=dtype,chunksize=100000):
                    seen.update(chunk.BAS_DD.unique())
                    frames.append(chunk[chunk.ISU_CD.isin(codes)].rename(columns=dict(zip(COLS,NAMES))))
            require(sorted(seen)==days,"STOCK_CALENDAR")
            bins={};count=0
            fields=("events","resolved","unknown","directional_hits","net_sum","stress_sum","adverse")
            for g in segments(pd.concat(frames,ignore_index=True),days):
                if len(g)<7:continue
                count+=1
                for row in audit_segment(g,g.day.map(states[market]).tolist()):
                    key=(row["pattern"],row["direction"],row["horizon"],row["regime"])
                    q=bins.setdefault(key,{k:0 for k in fields})
                    for k in fields:q[k]+=row[k]
            results=[]
            for key,q in sorted(bins.items()):
                n=q["resolved"];total=q["events"]
                require(total==n+q["unknown"],"DENOMINATOR")
                results.append(dict(zip(("pattern","direction","horizon","regime"),key),**q,
                    directional_hit_pct=100*q["directional_hits"]/n if n>=30 else None,
                    directional_hit_lower_pct=100*q["directional_hits"]/total if total>=30 else None,
                    hypothetical_long_mean_stress_pct=q["stress_sum"]/n if n>=30 else None,
                    adverse_long_pct=100*q["adverse"]/n if n>=30 else None))
            report[market]=dict(panel_symbols=len(codes),segments=count,results=results)
    return dict(state="CANDLE_PATTERN_EXPLORATORY_ONLY",markets=report,panel_offset=panel_offset,
        historical_reuse=True,independent_holdout=False,production_parity=False,
        overlap_across_patterns=True,segment_only_dedup=True,signal_authorized=False,orders_enabled=False,provider_calls=0,db_write=False)

if __name__=="__main__":
    import argparse,json
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--stock-zip",required=True);p.add_argument("--index-csv",required=True)
    p.add_argument("--panel-offset",type=int,choices=(0,100),default=100)
    a=p.parse_args()
    print(json.dumps(audit(a.stock_zip,a.index_csv,a.panel_offset),allow_nan=False))

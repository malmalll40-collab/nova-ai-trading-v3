"""Read-only sector/program research pilot. No live scores, storage, orders or schedules."""
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
import math
import re
from krx_calendar_verified import get_krx_session_dates
from krx_publication import local, latest_published

INDEX_PATH='/uapi/domestic-stock/v1/quotations/inquire-daily-indexchartprice'
PROGRAM_PATH='/uapi/domestic-stock/v1/quotations/program-trade-by-stock-daily'
MARKETS={'KOSPI':'0001','KOSDAQ':'1001'}
VERSION='NOVA-SECTOR-PROGRAM-PILOT-V1'


def number(value, *, integer=False, signed=False):
    if isinstance(value,bool):raise ValueError('NUMBER')
    try:d=Decimal(str(value))
    except (InvalidOperation,ValueError,TypeError):raise ValueError('NUMBER') from None
    if not d.is_finite() or abs(d)>10**16 or (not signed and d<0) or (integer and d!=d.to_integral_value()):
        raise ValueError('NUMBER')
    return int(d) if integer else float(d)


def rows(payload,key,days):
    if not isinstance(payload,dict) or not isinstance(payload.get(key),list) or not 0<len(payload[key])<=1000:
        raise ValueError('RESPONSE')
    wanted=set(days);seen={}
    for r in payload[key]:
        if not isinstance(r,dict):raise ValueError('RESPONSE')
        stamp=r.get('stck_bsop_date')
        if not isinstance(stamp,str) or not re.fullmatch(r'\d{8}',stamp):raise ValueError('DATE')
        try:day=date.fromisoformat(stamp)
        except ValueError:raise ValueError('DATE') from None
        if day>days[-1]:raise ValueError('FUTURE_ROW')
        if day<days[0]:continue
        if day not in wanted or day in seen:raise ValueError('SESSION_OR_DUPLICATE')
        seen[day]=r
    if set(seen)!=wanted:raise ValueError('MISSING_SESSION')
    return [seen[d] for d in days]


def index_series(payload,code,days):
    header=payload.get('output1') if isinstance(payload,dict) else None
    if isinstance(header,list) and len(header)==1:header=header[0]
    if not isinstance(header,dict) or str(header.get('bstp_cls_code',''))!=code:
        raise ValueError('INDEX_IDENTITY')
    name=header.get('hts_kor_isnm')
    if not isinstance(name,str) or not 0<len(name.strip())<=80:raise ValueError('INDEX_NAME')
    series=[]
    for r in rows(payload,'output2',days):
        o,h,l,c=[number(r[k]) for k in ('bstp_nmix_oprc','bstp_nmix_hgpr','bstp_nmix_lwpr','bstp_nmix_prpr')]
        if not 0<l<=min(o,c)<=max(o,c)<=h:raise ValueError('INDEX_OHLC')
        series.append(c)
    return name.strip(),series


def relative_strength(sector,benchmark):
    if len(sector)!=21 or len(benchmark)!=21:raise ValueError('HISTORY_LENGTH')
    def ret(a,n):return 100*(a[-1]/a[-1-n]-1)
    out={}
    for n in (1,5,20):
        sr=ret(sector,n);br=ret(benchmark,n)
        out[f'sector_return_{n}d_pct']=round(sr,6)
        out[f'market_return_{n}d_pct']=round(br,6)
        out[f'excess_return_{n}d_pp']=round(sr-br,6)
    return out


def program_series(payload,days):
    net=[];buy=[];sell=[]
    for r in rows(payload,'output',days):
        b=number(r['whol_smtn_shnu_vol'],integer=True)
        s=number(r['whol_smtn_seln_vol'],integer=True)
        n=number(r['whol_smtn_ntby_qty'],integer=True,signed=True)
        if b-s!=n:raise ValueError('PROGRAM_SHARE_ACCOUNTING')
        buy.append(b);sell.append(s);net.append(n)
    return buy,sell,net


def program_features(payload,days):
    buy,sell,net=program_series(payload,days)
    gross=sum(buy)+sum(sell)
    streak=0
    for n in reversed(net):
        if n<=0:break
        streak+=1
    return {'latest_net_shares':net[-1],'net_shares_5d':sum(net),
            'positive_days_5d':sum(n>0 for n in net),'positive_streak_within_5d':streak,
            'net_to_gross_program_shares_5d_pct':round(100*sum(net)/gross,6) if gross else None,
            'currency_amount_used':False,'cross_session_volume_scope_verified':False}


def request_plan(*, symbol, market, sector_code, asof, now):
    """Exact three-request scope; no I/O to KIS."""
    now=local(now)
    if market not in MARKETS or not re.fullmatch(r'\d{6}\.(KS|KQ)',symbol) or not symbol.endswith('.KS' if market=='KOSPI' else '.KQ'):
        raise ValueError('SYMBOL_MARKET')
    if not re.fullmatch(r'\d{4}',sector_code) or sector_code in MARKETS.values():
        raise ValueError('SECTOR_CODE')
    if type(asof) is not date or not now.date()-timedelta(days=30)<=asof<now.date():raise ValueError('ASOF')
    calendar=get_krx_session_dates(asof-timedelta(days=100),now.date())
    eligible=latest_published(now,calendar)
    if eligible is None or asof>eligible or asof not in calendar:raise ValueError('PUBLICATION_PENDING')
    days=[d for d in calendar if d<=asof][-21:]
    if len(days)!=21:raise ValueError('HISTORY_LENGTH')
    def index(code):
        return (INDEX_PATH,'FHKUP03500100',{'FID_COND_MRKT_DIV_CODE':'U','FID_INPUT_ISCD':code,
                'FID_INPUT_DATE_1':days[0].strftime('%Y%m%d'),'FID_INPUT_DATE_2':asof.strftime('%Y%m%d'),'FID_PERIOD_DIV_CODE':'D'})
    return days,(index(sector_code),index(MARKETS[market]),(PROGRAM_PATH,'FHPPG04650201',{'FID_COND_MRKT_DIV_CODE':'J','FID_INPUT_ISCD':symbol[:6],
                'FID_INPUT_DATE_1':asof.strftime('%Y%m%d')}))


def collect(api, *, symbol, market, sector_code, asof, now, include_series=False):
    """Three logical quote requests; the injected transport must authorize physical I/O."""
    now=local(now)
    days,requests=request_plan(symbol=symbol,market=market,sector_code=sector_code,asof=asof,now=now)
    name,sector=index_series(api.get(*requests[0]),sector_code,days)
    market_name,benchmark=index_series(api.get(*requests[1]),MARKETS[market],days)
    raw=api.get(*requests[2])
    flow=program_features(raw,days[-5:])
    result={'version':VERSION,'symbol':symbol,'market':market,'sector_code':sector_code,'sector_name':name,
            'market_index_name':market_name,'asof':asof.isoformat(),'observed_at':now.isoformat(),
            'sector':relative_strength(sector,benchmark),'program':flow,
            'provider':'KIS','membership_verified':False,'historical_availability_verified':False,
            'research_only':True,'live_promotion_authorized':False,'orders_enabled':False,
            'provider_get_calls':3,'storage_written':False}
    if include_series:
        buy,sell,net=program_series(raw,days[-5:])
        result['series']={'index_days':[d.isoformat() for d in days],'sector_close':sector,'market_close':benchmark,
                          'program_days':[d.isoformat() for d in days[-5:]],'buy_shares':buy,'sell_shares':sell,'net_shares':net}
    return result


def main():
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--symbol',required=True)
    parser.add_argument('--market',choices=sorted(MARKETS),required=True)
    parser.add_argument('--sector-code',required=True,help='Reviewed KIS sector code, not a stock code')
    parser.add_argument('--asof',required=True,type=date.fromisoformat)
    parser.add_argument('--execute',action='store_true',help='Explicitly authorize one read-only pilot (3 quote GETs)')
    parser.add_argument('--output',help='New local observation file; refuses overwrite. No DB write.')
    a=parser.parse_args()
    if not a.execute:parser.error('Explicit --execute required')
    parser.exit(2,'Live pilot coordinator not installed. Direct shared-account CLI requests are disabled; no provider call attempted.\n')

if __name__=='__main__':main()

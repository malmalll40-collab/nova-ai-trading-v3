"""Local one-query Kiwoom research pilot, not wired into NOVA server.
No orders, account queries, auto retry, pagination, DB writes, or signal changes.
An existing token or explicitly requested local token issue is supported.
Native quantity scale and exchange response semantics remain unverified.
"""
from datetime import date,datetime,timedelta
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import time
from krx_publication import KST,local,latest_published
from krx_calendar_verified import get_krx_session_dates

BASE_URL='https://api.kiwoom.com'
TOKEN_PATH='/oauth2/token'
PROGRAM_PATH='/api/dostk/mrkcond'
DAILY_PATH='/api/dostk/chart'
INVESTOR_PATH='/api/dostk/stkinfo'
INVESTOR_API_ID='ka10059'
DAILY_API_ID='ka11081'
API_ID='ka90013'
MAX_BYTES=1024*1024

def plan(symbol,asof,now):
    now=local(now)
    if not isinstance(symbol,str) or not re.fullmatch(r'\d{6}\.(KS|KQ)',symbol):
        raise ValueError('SYMBOL')
    if type(asof) is not date or not now.date()-timedelta(days=30)<=asof<now.date():
        raise ValueError('ASOF')
    calendar=get_krx_session_dates(asof-timedelta(days=40),now.date())
    eligible=latest_published(now,calendar)
    days=[d for d in calendar if d<=asof][-5:]
    if eligible is None or asof>eligible or len(days)!=5 or days[-1]!=asof:
        raise ValueError('PUBLICATION_OR_CALENDAR')
    return {'stk_cd':symbol[:6],'amt_qty_tp':'2','date':asof.strftime('%Y%m%d')},days

def post(session,path,body,headers):
    if path not in (TOKEN_PATH,PROGRAM_PATH,DAILY_PATH,INVESTOR_PATH):raise ValueError('PATH')
    if path==DAILY_PATH and (headers.get('api-id')!=DAILY_API_ID or body!={'stk_cd':'005930','base_dt':'20261204','upd_stkpc_tp':'0'} or headers.get('cont-yn')!='N' or headers.get('next-key')!=''):
        raise ValueError('DAILY_REQUEST_SCOPE')
    if headers.get('api-id')=='ka10047' and (path!=PROGRAM_PATH or body not in ({'stk_cd':'005930'},{'stk_cd':'000660'},{'stk_cd':'247540'}) or headers.get('cont-yn')!='N' or headers.get('next-key')!=''):
        raise ValueError('STRENGTH_REQUEST_SCOPE')
    if headers.get('api-id')=='ka10025':
        if path!=INVESTOR_PATH or body!={'mrkt_tp':'001','prps_cnctr_rt':'0','cur_prc_entry':'1','prpscnt':'10','cycle_tp':'50','stex_tp':'1'} or headers.get('cont-yn')!='N' or headers.get('next-key')!='':raise ValueError('PROFILE_REQUEST_SCOPE')
    elif path==INVESTOR_PATH or headers.get('api-id')==INVESTOR_API_ID:
        if (path!=INVESTOR_PATH or headers.get('api-id')!=INVESTOR_API_ID
            or set(body)!={'stk_cd','dt','amt_qty_tp','trde_tp','unit_tp'}
            or body.get('stk_cd') not in ('005930','000660','247540')
            or body.get('amt_qty_tp')!='2' or body.get('trde_tp')!='0' or body.get('unit_tp')!='1'
            or not isinstance(body.get('dt'),str) or not re.fullmatch(r'\d{8}',body['dt'])
            or headers.get('cont-yn')!='N' or headers.get('next-key')!=''):
            raise ValueError('INVESTOR_REQUEST_SCOPE')
        date.fromisoformat(body['dt'])
    if headers.get('api-id')=='ka10004' and (path!=PROGRAM_PATH or body!={'stk_cd':'005930'} or headers.get('cont-yn')!='N' or headers.get('next-key')!=''):raise ValueError('DEPTH_REQUEST_SCOPE')
    return _transport(session,path,body,headers)

def _transport(session,path,body,headers):
    # Internal network primitive. Callers must construct and validate their own
    # fixed read-only request; legacy pilot guards remain in post().
    deadline=time.monotonic()+15
    with session.post(BASE_URL+path,json=body,headers={'Content-Type':'application/json;charset=UTF-8',**headers},
                      timeout=(5,8),allow_redirects=False,stream=True) as response:
        if response.status_code==429:raise ValueError('HTTP_RATE_LIMITED')
        if response.status_code!=200:raise ValueError('HTTP_REJECTED')
        chunks=[];n=0
        for chunk in response.iter_content(chunk_size=65536):
            n+=len(chunk)
            if n>MAX_BYTES or time.monotonic()>deadline:raise ValueError('RESPONSE_LIMIT')
            chunks.append(chunk)
        raw=b''.join(chunks)
        obj=json.loads(raw)
        if not isinstance(obj,dict) or type(obj.get('return_code')) is not int or obj['return_code']!=0:
            raise ValueError('PROVIDER_REJECTED')
        return raw,obj

def issue_token(session,key,secret):
    if not isinstance(key,str) or not isinstance(secret,str) or not key.strip() or not secret.strip():
        raise ValueError('CREDENTIALS')
    _,obj=post(session,TOKEN_PATH,{'grant_type':'client_credentials','appkey':key,'secretkey':secret},{'api-id':'au10001'})
    token=obj.get('token')
    if not isinstance(token,str) or not re.fullmatch(r'[A-Za-z0-9._~+/=-]{1,1000}',token) or str(obj.get('token_type','')).lower()!='bearer':
        raise ValueError('TOKEN')
    return token

def native_summary(obj,days):
    rows=obj.get('stk_daly_prm_trde_trnsn')
    if not isinstance(rows,list) or not 0<len(rows)<=1000:raise ValueError('ROWS')
    wanted={d.strftime('%Y%m%d') for d in days};seen={}
    def qty(v,net=False):
        if type(v) not in (str,int):raise ValueError('NATIVE_QUANTITY')
        s=str(v)
        # Match historical program parser convention, net only; retain accounting checks.
        if net and re.fullmatch(r'--[0-9]{1,20}',s):s=s[1:]
        if not re.fullmatch(r'[+-]?[0-9]{1,20}',s):raise ValueError('NATIVE_QUANTITY')
        return int(s)
    for r in rows:
        if not isinstance(r,dict):raise ValueError('ROW')
        stamp=r.get('dt')
        if not isinstance(stamp,str) or not re.fullmatch(r'\d{8}',stamp):raise ValueError('DATE')
        date.fromisoformat(stamp)
        if stamp>max(wanted):raise ValueError('FUTURE_ROW')
        if stamp<min(wanted):continue
        if stamp not in wanted or stamp in seen:raise ValueError('DUPLICATE_OR_NONSESSION')
        b,s,n=(qty(r.get(k),k=='prm_netprps_qty') for k in ('prm_buy_qty','prm_sell_qty','prm_netprps_qty'))
        if b<0 or s<0 or b-s!=n:raise ValueError('NATIVE_ACCOUNTING')
        exchange=r.get('stex_tp')
        if not isinstance(exchange,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,16}',exchange):raise ValueError('EXCHANGE_CODE_UNRECOGNIZED')
        seen[stamp]=(b,s,n,exchange)
    if set(seen)!=wanted:raise ValueError('MISSING_SESSION')
    if len({x[3] for x in seen.values()})!=1:raise ValueError('MIXED_EXCHANGE_CODES')
    net=[seen[d][2] for d in sorted(seen)]
    return {'sessions':len(net),'positive_native_net_days':sum(n>0 for n in net),
            'native_quantity_accounting_validated':True,'native_exchange_code':next(iter(seen.values()))[3],
            'unit_scope_independently_verified':False,'program_data_verified':False}

def capture(session,token,*,symbol,asof,clock):
    start=local(clock())
    body,days=plan(symbol,asof,start)
    if not isinstance(token,str) or not re.fullmatch(r'[A-Za-z0-9._~+/=-]{1,1000}',token):raise ValueError('TOKEN')
    raw,obj=post(session,PROGRAM_PATH,body,{'authorization':'Bearer '+token,'api-id':API_ID,'cont-yn':'N','next-key':''})
    report=native_summary(obj,days)
    finish=local(clock())
    if finish<start:raise ValueError('CLOCK')
    # Do not persist a response that unexpectedly includes the credential.
    if token.encode() in raw:raise ValueError('UNEXPECTED_CREDENTIAL_IN_RESPONSE')
    report.update(version='NOVA-KIWOOM-PROGRAM-PILOT-V1',symbol=symbol,asof=asof.isoformat(),
                  started_at=start.isoformat(),observed_at=finish.isoformat(),source='KIWOOM',
                  source_sha256=hashlib.sha256(raw).hexdigest(),historical_availability_verified=False,
                  quote_calls=1,research_only=True,orders_enabled=False,live_promotion_authorized=False)
    return {'report':report,'original_response_base64':base64.b64encode(raw).decode('ascii')}

def save_new(path,result):
    data=json.dumps(result,ensure_ascii=False,allow_nan=False).encode()+b'\n'
    fd=os.open(Path(path),os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    try:
        with os.fdopen(fd,'wb') as f:f.write(data)
    except Exception:
        Path(path).unlink(missing_ok=True)
        raise

def main():
    import argparse,getpass,requests
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--symbol',required=True);p.add_argument('--asof',type=date.fromisoformat,required=True)
    p.add_argument('--output',required=True,help='Private new local JSON file; never commit it')
    p.add_argument('--execute',action='store_true')
    p.add_argument('--issue-token',action='store_true',help='Explicitly permit one token issue if no existing token')
    a=p.parse_args()
    if not a.execute:p.error('Explicit --execute required')
    try:
        plan(a.symbol,a.asof,datetime.now(KST))
        if Path(a.output).exists():raise ValueError('OUTPUT_EXISTS')
        with requests.Session() as session:
            session.trust_env=False
            token=os.getenv('KIWOOM_ACCESS_TOKEN','').strip()
            token_calls=0
            if not token:
                if a.issue_token:
                    key=getpass.getpass('Kiwoom App Key: ')
                    secret=getpass.getpass('Kiwoom Secret Key: ')
                    token=issue_token(session,key,secret);token_calls=1
                    del key,secret
                else:token=getpass.getpass('Existing Kiwoom access token: ').strip()
            result=capture(session,token,symbol=a.symbol,asof=a.asof,clock=lambda:datetime.now(KST))
            result['report']['token_issue_calls']=token_calls
            save_new(a.output,result)
        print(json.dumps(result['report'],ensure_ascii=False,allow_nan=False))
    except Exception:
        p.exit(2,'Pilot stopped: check authorized IP, credentials, date, and response schema locally. No validated file accepted.\n')

if __name__=='__main__':main()

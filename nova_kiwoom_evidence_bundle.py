"""Explicit one-request native Kiwoom evidence capture, offline revalidation.
No credentials in evidence, no auto-retry, no DB write, no order or signal.
SHA-256 checks accidental corruption, not provider authenticity or timestamps.
A historical row first retrieved today is NOT evidence of past availability.
"""
from datetime import datetime
import base64
import hashlib
import json
import re
from krx_publication import local
import nova_kiwoom_strength_pilot as strength
import nova_kiwoom_investor_pilot as investor
from nova_kiwoom_program_pilot import PROGRAM_PATH,INVESTOR_PATH,post,MAX_BYTES,save_new

VERSION='NOVA-KIWOOM-NATIVE-EVIDENCE-V1'
ADAPTERS={'strength':(strength.plan,strength.native_strength,PROGRAM_PATH,strength.API_ID),
          'investor':(investor.plan,investor.native_investor,INVESTOR_PATH,investor.INVESTOR_API_ID)}

def decode(raw):
    if type(raw) is not bytes or not 0<len(raw)<=MAX_BYTES:raise ValueError('RESPONSE_SIZE')
    def unique(pairs):
        obj={}
        for k,v in pairs:
            if k in obj:raise ValueError('DUPLICATE_JSON_KEY')
            obj[k]=v
        return obj
    def reject_constant(v):raise ValueError('NONFINITE_JSON')
    obj=json.loads(raw,object_pairs_hook=unique,parse_constant=reject_constant)
    if not isinstance(obj,dict):raise ValueError('RESPONSE')
    return obj

def normalized(kind,symbol,start,finish,raw):
    if kind not in ADAPTERS:raise ValueError('KIND')
    start=local(start);finish=local(finish)
    if start.date()!=finish.date() or not 0<=(finish-start).total_seconds()<=30:
        raise ValueError('OBSERVATION_WINDOW')
    plan,parse,path,api=ADAPTERS[kind]
    body,days=plan(symbol,start)
    if plan(symbol,finish)!=(body,days):raise ValueError('PUBLICATION_BOUNDARY')
    result=dict(parse(decode(raw),days,start.date()),symbol=symbol,observed_at=finish.isoformat())
    return dict(version=VERSION,kind=kind,symbol=symbol,started_at=start.isoformat(),
                observed_at=finish.isoformat(),asof=days[-1].isoformat(),
                api_id=api,path=path,request=body,response_sha256=hashlib.sha256(raw).hexdigest(),
                response_bytes=len(raw),response_b64=base64.b64encode(raw).decode('ascii'),
                report=result,independent_provenance_verified=False,
                historical_availability_verified=False,research_only=True,
                signal_authorized=False,orders_enabled=False)

def capture(session,token,*,kind,symbol,clock):
    if kind not in ADAPTERS:raise ValueError('KIND')
    if not isinstance(token,str) or not re.fullmatch(r'[A-Za-z0-9._~+/=-]{1,1000}',token):
        raise ValueError('TOKEN')
    start=local(clock())
    plan,parse,path,api=ADAPTERS[kind]
    body,_=plan(symbol,start)
    raw,_=post(session,path,body,{'authorization':'Bearer '+token,'api-id':api,
                                  'cont-yn':'N','next-key':''})
    finish=local(clock())
    # Do not retain a provider response that unexpectedly echoes the token.
    if token.encode() in raw:raise ValueError('UNEXPECTED_CREDENTIAL_IN_RESPONSE')
    return normalized(kind,symbol,start,finish,raw)

def verify(bundle,*,cutoff):
    """Reparse raw response, reconcile derived data, prohibit look-ahead.
    A self-reported observation timestamp is not independently authenticated.
    """
    if not isinstance(bundle,dict) or bundle.get('version')!=VERSION:raise ValueError('BUNDLE')
    encoded=bundle.get('response_b64')
    if not isinstance(encoded,str) or not 0<len(encoded)<=4*((MAX_BYTES+2)//3):raise ValueError('RESPONSE_SIZE')
    try:raw=base64.b64decode(encoded,validate=True)
    except Exception:raise ValueError('BASE64') from None
    if bundle.get('response_sha256')!=hashlib.sha256(raw).hexdigest():raise ValueError('DIGEST')
    start=local(datetime.fromisoformat(bundle['started_at']))
    finish=local(datetime.fromisoformat(bundle['observed_at']))
    if finish>local(cutoff):raise ValueError('NOT_YET_OBSERVED')
    rebuilt=normalized(bundle['kind'],bundle['symbol'],start,finish,raw)
    if bundle!=rebuilt:raise ValueError('BUNDLE_RECONCILIATION')
    return rebuilt['report']

def align_bundles(strength_bundle,investor_bundle,*,cutoff):
    if strength_bundle.get('kind')!='strength' or investor_bundle.get('kind')!='investor':
        raise ValueError('KIND')
    a=verify(strength_bundle,cutoff=cutoff);b=verify(investor_bundle,cutoff=cutoff)
    result=investor.align_native(a,b)
    return dict(result,first_usable_observed_at=max(a['observed_at'],b['observed_at']),
                evidence_reparsed=True,independent_provenance_verified=False,
                historical_availability_verified=False,signal_authorized=False)

def save(path,bundle,*,cutoff):
    verify(bundle,cutoff=cutoff)
    # Reuse existing exclusive-create, private-permissions local JSON writer.
    save_new(path,bundle)

"""GitHub Actions short-lived identity; no stored scheduler secret."""
from datetime import datetime, timezone
import hashlib
import re
import threading
import time
import jwt
from krx_publication import KST

ISSUER='https://token.actions.githubusercontent.com'
AUDIENCE='https://nova-ai-trading-v3-mobile.onrender.com/api/research/etf-daily/pilot-v1'
REPO='malmalll40-collab/nova-ai-trading-v3'
WORKFLOW=REPO+'/.github/workflows/aae-etf-daily.yml@refs/heads/main'
EXPECTED={'repository':REPO,'repository_id':'1450967919','repository_owner_id':'349713062',
          'ref':'refs/heads/main','workflow_ref':WORKFLOW,'runner_environment':'github-hosted'}
REQUIRED=['exp','iat','nbf','iss','aud','sub','jti',*EXPECTED,'event_name']
client=jwt.PyJWKClient(ISSUER+'/.well-known/jwks',cache_jwk_set=True,lifespan=300,timeout=5)
lock=threading.Lock()

def pilot_event(c):
    if c.get('event_name')=='workflow_dispatch':return True
    if c.get('event_name')!='schedule' or type(c.get('iat')) is not int:return False
    try:
        utc=datetime.fromtimestamp(c['iat'],timezone.utc)
        if utc.strftime('%Y%m%d%H') in ('2026120623','2026120700','2026120702','2026120703','2026120711','2026120712','2026120811','2026120812','2026120911','2026120912'):return True
        local=utc.astimezone(KST)
        hm=(local.hour,local.minute)
        return local.strftime('%Y%m%d')>='20261210' and local.weekday()<5 and ((8,50)<=hm<(10,0) or (11,35)<=hm<(13,0) or (20,10)<=hm<(22,0))
    except (ValueError,OverflowError,OSError):return False

def identity(c):
    return (all(str(c.get(k))==v for k,v in EXPECTED.items())
            and pilot_event(c)
            and c.get('iss')==ISSUER and c.get('aud')==AUDIENCE
            and isinstance(c.get('jti'),str) and 1<=len(c['jti'])<=200)

def authenticate(token,*,keys=client,clock=time.time):
    if not isinstance(token,str) or not 1<=len(token)<=8192:raise ValueError('IDENTITY_INVALID')
    try:
        h=jwt.get_unverified_header(token)
        if h.get('alg')!='RS256' or not isinstance(h.get('kid'),str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,128}',h['kid']):
            raise ValueError('IDENTITY_INVALID')
        preview=jwt.decode(token,options={'verify_signature':False})
        if not identity(preview):raise ValueError('IDENTITY_INVALID')
        # Select only a key from the fixed issuer's cached set; never fetch an
        # attacker-specified URL or force a refresh for an unknown kid.
        with lock:
            matches=[k for k in keys.get_signing_keys() if k.key_id==h['kid']]
        if len(matches)!=1:raise ValueError('IDENTITY_KEY_UNAVAILABLE')
        c=jwt.decode(token,matches[0].key,algorithms=['RS256'],audience=AUDIENCE,issuer=ISSUER,
                     options={'require':REQUIRED,'strict_aud':True},leeway=15)
        if not identity(c) or not 0<=c['exp']-c['iat']<=600 or not -15<=clock()-c['iat']<=600:
            raise ValueError('IDENTITY_INVALID')
        return hashlib.sha256(c['jti'].encode()).hexdigest()
    except Exception:
        raise ValueError('IDENTITY_INVALID') from None

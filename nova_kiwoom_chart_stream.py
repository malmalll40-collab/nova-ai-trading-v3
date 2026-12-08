"""Opt-in, read-only Kiwoom KRX daily partial candle relay.

Never modifies completed candles, analysis input, or orders. One bounded
connection per process, no automatic reconnect; provider credentials stay
server-side. Official 0B guide fields 10, 13, 16, 17, 18, 20, 290, 9081.
"""
import asyncio,json,os,re,threading,time
from datetime import datetime,time as walltime
from krx_publication import KST,local
from market_sessions import krx_session
from nova_kiwoom_symbol_research import symbol_ok,sessions,load_scope
from nova_kiwoom_program_pilot import issue_token
from nova_render_egress_probe import observe
from nova_kiwoom_evidence_bundle import decode

URL='wss://api.kiwoom.com:10000/api/websocket'
BUSY=threading.Lock()
MAX_SECONDS=180
LAST_ATTEMPT=0.
MIN_CONNECTION_GAP=60
MIN_PUSH_INTERVAL=.5

def enabled(env,now):
    now=local(now)
    return (env.get('NOVA_KIWOOM_CHART_WS_ENABLED')=='1'
        and env.get('NOVA_KIWOOM_CHART_WS_DATE')==now.date().isoformat()
        and all(env.get(k) for k in ('NOVA_ACCESS_TOKEN','KIWOOM_APP_KEY','KIWOOM_APP_SECRET','DATABASE_URL','NOVA_KIWOOM_REGISTERED_IP'))
        and env.get('NOVA_PROGRAM_CLOUD_ENABLED')!='1'
        and env.get('NOVA_KIWOOM_ON_DEMAND_ENABLED')!='1'
        and all(env.get(k)!=now.date().isoformat() for k in ('NOVA_RENDER_EGRESS_PROBE_DATE','NOVA_KIWOOM_AUTH_PROBE_DATE','NOVA_KIWOOM_REMAINING_DATE','NOVA_KIWOOM_UNIVERSE_DATE')))

def status(env,now):
    s=krx_session(now)
    return dict(enabled=bool(enabled(env,now) and s['calendar_verified'] and s['is_open']),
        provider='KIWOOM',scope='KRX',timeframe='1d',max_seconds=MAX_SECONDS,max_push_hz=2,
        provider_connection_validated=False,orders_enabled=False,signal_authorized=False)

def positive(value,signed=False):
    if not isinstance(value,str) or not re.fullmatch(r'[+-]?[0-9]{1,15}' if signed else r'[+]?[0-9]{1,15}',value):
        raise ValueError('NUMBER')
    n=abs(int(value)) if signed else int(value)
    if n<=0 or n>9007199254740991:raise ValueError('NUMBER')
    return n

def parse_event(event,symbol,now,session):
    now=local(now)
    if not symbol_ok(symbol) or not session.get('calendar_verified') or not session.get('is_open') or session.get('day')!=now.date().isoformat():raise ValueError('SESSION')
    if not isinstance(event,dict) or event.get('type')!='0B' or event.get('item')!=symbol[:6] or not isinstance(event.get('values'),dict):raise ValueError('EVENT')
    v=event['values']
    if v.get('9081')!='KRX' or v.get('290')!='2':raise ValueError('VENUE')
    stamp=v.get('20')
    if not isinstance(stamp,str) or not re.fullmatch(r'[0-9]{6}',stamp):raise ValueError('TIME')
    t=walltime(int(stamp[:2]),int(stamp[2:4]),int(stamp[4:]))
    observed=datetime.combine(now.date(),t,tzinfo=KST)
    if not walltime.fromisoformat(session['open_kst'])<=t<walltime.fromisoformat(session['close_kst']) or not 0<=(now-observed).total_seconds()<=5:raise ValueError('STALE')
    o,h,l,c=(positive(v.get(k),True) for k in ('16','17','18','10'))
    volume=positive(v.get('13'))
    if not l<=min(o,c)<=max(o,c)<=h:raise ValueError('OHLC')
    return dict(type='daily_partial',symbol=symbol,day=now.date().isoformat(),trade_time=observed.isoformat(),
        observed_at=now.isoformat(),bar=dict(open=o,high=h,low=l,close=c,volume=volume),
        source='KIWOOM_0B_KRX',partial=True,display_only=True,orders_enabled=False,signal_authorized=False)

def advances(prev,event):
    if prev is None:return True
    a,b=prev['bar'],event['bar']
    return (event['symbol']==prev['symbol'] and event['day']==prev['day'] and event['trade_time']>=prev['trade_time']
        and b['volume']>a['volume'] and b['open']==a['open'] and b['high']>=a['high'] and b['low']<=a['low'])

def preflight(env,symbol,now):
    import requests
    if not status(env,now)['enabled'] or not symbol_ok(symbol):raise ValueError('DISABLED')
    if symbol not in load_scope(env['DATABASE_URL'],sessions(now)):raise ValueError('SYMBOL')
    with requests.Session() as s:
        s.trust_env=False
        ip=observe(s)
        if ip.get('status')!='OBSERVED' or ip.get('ipv4')!=env['NOVA_KIWOOM_REGISTERED_IP'] or not ip.get('in_reported_ranges'):raise ValueError('IP')
        if not status(env,datetime.now(KST))['enabled']:raise ValueError('CLOSED')
        return issue_token(s,env['KIWOOM_APP_KEY'],env['KIWOOM_APP_SECRET'])

async def relay(client,symbol):
    global LAST_ATTEMPT
    now=datetime.now(KST)
    if not symbol_ok(symbol) or not status(os.environ,now)['enabled']:
        await client.send_json({'type':'unavailable','reason':'DISABLED_OR_CLOSED'});return
    if not BUSY.acquire(blocking=False):
        await client.send_json({'type':'unavailable','reason':'BUSY'});return
    try:
        if time.monotonic()-LAST_ATTEMPT<MIN_CONNECTION_GAP and LAST_ATTEMPT:
            await client.send_json({'type':'unavailable','reason':'COOLDOWN'});return
        LAST_ATTEMPT=time.monotonic()
        # No async cancellation of a token worker followed by immediate reuse.
        token=await asyncio.to_thread(preflight,os.environ,symbol,now)
        if not status(os.environ,datetime.now(KST))['enabled']:return
        import websockets
        async with websockets.connect(URL,open_timeout=5,close_timeout=2,max_size=65536,max_queue=8) as broker:
            async def send(obj):await broker.send(json.dumps(obj,separators=(',',':')))
            async def receive(timeout):
                end=time.monotonic()+timeout
                for _ in range(100):
                    remaining=end-time.monotonic()
                    if remaining<=0:raise TimeoutError()
                    raw=await asyncio.wait_for(broker.recv(),remaining)
                    q=decode(raw.encode() if isinstance(raw,str) else raw)
                    if q.get('trnm')=='PING':await send(q);continue
                    return q
                raise TimeoutError()
            await send({'trnm':'LOGIN','token':token})
            ack=await receive(8)
            if ack.get('trnm')!='LOGIN' or type(ack.get('return_code')) is not int or ack['return_code']!=0:raise ValueError('LOGIN')
            item={'item':[symbol[:6]],'type':['0B']}
            await send({'trnm':'REG','grp_no':'1','refresh':'0','data':[item]})
            ack=await receive(8)
            if ack.get('trnm')!='REG' or type(ack.get('return_code')) is not int or ack['return_code']!=0:raise ValueError('REG')
            await client.send_json({'type':'registered','symbol':symbol,'provider_connection_validated':False})
            end=time.monotonic()+MAX_SECONDS;last=None;last_push=0.;pending=None
            # A client disconnect closes the upstream feed even for illiquid stocks.
            disconnected=asyncio.create_task(client.receive())
            try:
                while time.monotonic()<end:
                    if disconnected.done():break
                    now=datetime.now(KST);s=krx_session(now)
                    if not s['calendar_verified'] or not s['is_open']:break
                    try:q=await receive(min(1,max(.01,end-time.monotonic())))
                    except TimeoutError:q={}
                    if q.get('trnm')=='REAL' and isinstance(q.get('data'),list):
                        for item_event in q['data'][:200]:
                            try:event=parse_event(item_event,symbol,datetime.now(KST),s)
                            except (ValueError,TypeError,KeyError):continue
                            if advances(last,event):last=event;pending=event
                    if pending is not None and time.monotonic()-last_push>=MIN_PUSH_INTERVAL:
                        if (datetime.now(KST)-datetime.fromisoformat(pending['trade_time'])).total_seconds()<=5:
                            await asyncio.wait_for(client.send_json(pending),3);last_push=time.monotonic()
                        pending=None
            finally:
                disconnected.cancel()
                await asyncio.gather(disconnected,return_exceptions=True)
                try:await asyncio.wait_for(send({'trnm':'REMOVE','grp_no':'1','refresh':'1','data':[item]}),2)
                except Exception:pass
        await client.send_json({'type':'complete','reason':'OBSERVATION_ENDED'})
    except Exception:
        try:await client.send_json({'type':'unavailable','reason':'STREAM_UNCONFIRMED'})
        except Exception:pass
    finally:BUSY.release()

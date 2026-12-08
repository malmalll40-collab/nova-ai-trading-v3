"""Read-only chart projection for any supported symbol.
Retain old Samsung evidence, no brokerage calls, no new scores or orders.
"""
from datetime import datetime
from nova_kiwoom_symbol_research import symbol_ok
from nova_kiwoom_on_demand import read_latest as read
from nova_kiwoom_strength_chart import empty,read as samsung_read,SYMBOL

def summarize(reports):
    labels={'investor':'투자자 수급','program':'프로그램 매매','daily':'일봉 비교'}
    out=[]
    for k,label in labels.items():
        r=reports.get(k)
        if not r:continue
        state=r.get('state')
        if state=='QUERY_OR_VALIDATION_FAILED':
            text=label+' · 실제 자료 검증 실패'
        elif k=='investor' and state=='NATIVE_INVESTOR_RESEARCH_ONLY':
            n=r['net5_native']
            if set(n)!={'foreign','institution','individual'} or any(type(v) is not int for v in n.values()):raise ValueError('INVESTOR_SUMMARY')
            text=f"{label} · {r['asof']} · 5일 외국인 {n['foreign']:+,}, 기관 {n['institution']:+,}, 개인 {n['individual']:+,} (원천 수량)"
        elif k=='program' and state=='PROGRAM_NATIVE_RESEARCH_ONLY':
            n=r['positive_native_net_days']
            if type(n) is not int or not 0<=n<=5:raise ValueError('PROGRAM_SUMMARY')
            text=f"{label} · {r['asof']} · 5일 중 순매수 {n}일 (원천 수량)"
        elif k=='daily' and state=='DAILY_NUMERICAL_RESEARCH_ONLY':
            fields={'open','high','low','close','volume'}
            def msg(v):
                if not isinstance(v,list) or not set(v)<=fields:raise ValueError('DAILY_SUMMARY')
                return '일치' if not v else ', '.join(v)+' 차이'
            a=msg(r['krx_mismatch']);b=msg(r['kis_mismatch']) if r['kis_available'] is True else '저장 자료 없음'
            text=f"{label} · {r['asof']} · KRX {a} / KIS {b} (수치 비교)"
        else:raise ValueError('SUMMARY_STATE')
        out.append(dict(kind=k,text=text))
    return out

def projection(data,symbol):
    if not symbol_ok(symbol) or data.get('symbol')!=symbol or data.get('provider')!='KIWOOM' or data.get('research_only') is not True or data.get('signal_authorized') is not False or data.get('orders_enabled') is not False or data.get('provider_calls')!=0:raise ValueError('SCOPE')
    q=dict(empty('NO_EVIDENCE'),symbol=symbol,supplement=[])
    if data.get('state')=='NO_EVIDENCE':return q
    if data.get('state')!='STORED_RESEARCH_ONLY' or data.get('integrity_verified') is not True:raise ValueError('INTEGRITY')
    reports=data['reports'];q['supplement']=summarize(reports)
    r=reports.get('strength',{})
    if r.get('state')=='QUERY_OR_VALIDATION_FAILED':return q
    if r.get('state')!='NATIVE_STRENGTH_RESEARCH_ONLY' or r.get('symbol')!=symbol or r.get('asof')!=data['archive_day'] or r.get('sessions')!=5:raise ValueError('STRENGTH')
    q.update(state='STORED_RESEARCH_ONLY',integrity_verified=True,asof=r['asof'],observed_at=r['observed_at'],stored_at=data['stored_at'],sessions=5,
        series=[dict(day=x['day'],native_strength=x['native_strength']) for x in r['series']],
        latest_native_strength=r['latest_native_strength'],mean5_native_strength=r['mean5_native_strength'],change5_native_points=r['change5_native_points'])
    return q

def read_chart(dsn,*,symbol,now):
    if not symbol_ok(symbol):raise ValueError('SYMBOL')
    data=read(dsn,symbol,now)
    if symbol==SYMBOL:
        # Preserve legacy evidence; use a newer successfully collected
        # strength report only when it is available and dated.
        q=samsung_read(dsn,symbol=symbol,now=now)
        if q['state']=='STORED_RESEARCH_ONLY':
            if data.get('state')!='STORED_RESEARCH_ONLY' or data.get('reports',{}).get('strength',{}).get('state')!='NATIVE_STRENGTH_RESEARCH_ONLY' or data.get('archive_day','')<q['asof']:
                return q
    return projection(data,symbol)

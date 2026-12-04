"""Read-only research evidence classes, not calibrated trade probabilities."""
LANES=('atr','energy','pro','core_eligible_scope')
def grade(lanes,passed,known=True):
    if not known:return dict(grade='U',label='검증 자료 부족',research_only=True,orders_enabled=False)
    if 'atr' in passed:return dict(grade='A',label='ATR PPS 우선 검증군',research_only=True,orders_enabled=False)
    if 'core_eligible_scope' in passed:return dict(grade='B',label='5-Core 범위 PPS 탐색군',research_only=True,orders_enabled=False)
    if lanes:return dict(grade='C',label='기존 후보 · PPS 미충족',research_only=True,orders_enabled=False)
    return dict(grade='U',label='연구 범위 미확인',research_only=True,orders_enabled=False)
def annotate(rows,days):
    by={(d['day'],r['symbol']):r for d in days for r in d['rows'] if r.get('symbol')}
    for r in rows:
        p=by.get((r['day'],r['symbol']))
        r['pps_grade']=grade(p['lanes'],p['pps_lanes'],p['status']=='READY') if p else grade([],[],False)
    return rows
def self_test():
    assert grade(['atr','energy','pro'],['atr','energy','pro'])['grade']=='A'
    assert grade(['atr'],['atr'])['grade']=='A'
    assert grade(['core_eligible_scope'],['core_eligible_scope'])['grade']=='B'
    assert grade(['atr'],[])['grade']=='C'
    assert grade(['atr'],[],False)['grade']=='U'
    assert grade([],[])['grade']=='U'
    assert grade(['atr'],['atr'])['orders_enabled'] is False
    print('PPS_RESEARCH_GRADE_OK')
if __name__=='__main__':self_test()

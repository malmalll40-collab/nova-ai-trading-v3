from nova_official_long_window import bounds,panel,PANEL

def test_production_sample_bounds_require_longer_history():
    assert bounds(110)['max_train']==2
    assert bounds(110)['max_validation']==5
    assert not bounds(110)['sufficient_in_principle']
    assert bounds(330)['max_train']>=20 and bounds(330)['max_validation']>=15
    assert bounds(330)['sufficient_in_principle']

def test_long_window_panel_fixed_and_bounded():
    inv=set(PANEL)|{f'{i:06}.{suffix}' for i in range(100) for suffix in ('KS','KQ')}
    p=panel(inv)
    assert len(p)==60 and set(PANEL).issubset(p)
    assert p==panel(set(reversed(sorted(inv))))

def test_window_comparison_keeps_same_panel_and_uses_only_exact_suffix():
    import pandas as pd
    from nova_official_long_window import LONG,WINDOWS,window_reports
    days=[d.strftime('%Y%m%d') for d in pd.bdate_range(end='2026-12-04',periods=LONG)]
    bar=(100,110,90,100,1000,1000,0)
    h=dict.fromkeys(days,bar)
    for d in days[100:]:h[d]=(100,110,90,100,1000,2000,0)
    result=window_reports({'005930.KS':h},days,['005930.KS'])
    assert set(result)=={str(n) for n in WINDOWS}
    for n in (330,420,550):
        q=result[str(n)]
        assert q['first_day']==days[-n] and q['last_day']==days[-1]
        assert q['markets']['KOSPI']['ready']==1
        assert q['markets']['KOSPI']['joint_strict_and_validated']==0
    assert result['650']['markets']['KOSPI']['states']=={'SHARE_CHANGE':1}
    assert result['650']['markets']['KOSPI']['ready']==0

def test_validation_rejection_does_not_choose_validation_winner():
    from nova_official_long_window import validation_rejection
    def row(id,train=True,sufficient=True,net=1.,hit=60.,lower=41.):
        return dict(id=id,train_sufficient=train,validation_sufficient=sufficient,
                    validation=dict(mean_net_pct=net,hit_pct=hit,wilson_lower_pct=lower))
    def s(roles,selected=None,positive=False,active=False):
        return dict(roles=roles,selected_id=selected,selected_validation_positive=positive,selected_active_now=active)
    assert validation_rejection(s([row('01',train=False)]))=='TRAIN_SAMPLE_SHORT'
    assert validation_rejection(s([row('01')]))=='NO_POSITIVE_TRAIN_ROLE'
    for candidate,reason in [
        (row('01',sufficient=False),'SELECTED_VALIDATION_SAMPLE_SHORT'),
        (row('01',net=-1.),'VALIDATION_NET_NONPOSITIVE'),
        (row('01',hit=50.),'VALIDATION_HIT_NOT_ABOVE_50'),
        (row('01',lower=39.),'VALIDATION_CONFIDENCE_LOW')]:
        assert validation_rejection(s([candidate,row('02')],'01'))==reason
    assert validation_rejection(s([row('01')],'01',True,False))=='VALIDATION_PASS_INACTIVE'
    assert validation_rejection(s([row('01')],'01',True,True))=='VALIDATION_PASS_ACTIVE'

from nova_hybrid_price_pilot import evaluate

DAYS=['2026-11-27','2026-11-30','2026-12-01','2026-12-02','2026-12-03','2026-12-04']
SYM='005930.KS'

def inputs():
    h=[dict(symbol=SYM,day=d,Open=100,High=110,Low=90,Close=100,shares=1000,delta=0) for d in DAYS[:-1]]
    r=dict(symbol=SYM,day=DAYS[-1],basis='KIS_REGULAR_MINUTE',ohlcv=dict(Open=100,High=115,Low=90,Close=110))
    return h,r

def test_hybrid_price_preview_never_authorizes_selection_or_volume():
    h,r=inputs()
    q=evaluate(SYM,DAYS,h,r)
    assert q['status']=='PRICE_PREVIEW_ONLY'
    assert q['metrics']==dict(return_1d_pct=10.,return_5d_pct=10.,prior_5d_high_distance_pct=0.)
    assert q['extra_provider_calls']==0
    assert all(q[k] is False for k in ('volume_used','model_executed','orders_enabled','activation_authorized','selection_authorized','krx_latest_confirmed','latest_corporate_action_verified'))

def test_hybrid_rejects_missing_days_identity_and_historical_actions():
    h,r=inputs()
    for history,regular in [(h[1:],r),(h,dict(r,symbol='000660.KS')),
                            (h,dict(r,basis='NATIVE')),(h,dict(r,day=DAYS[-2])),
                            ([*h[:-1],dict(h[-1],shares=2000)],r),
                            ([*h[:-1],dict(h[-1],delta=1)],r),
                            (h,dict(r,ohlcv=dict(r['ohlcv'],Close=999)))]:
        q=evaluate(SYM,DAYS,history,regular)
        assert q['status']=='BLOCKED' and q['metrics'] is None

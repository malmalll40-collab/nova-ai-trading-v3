from datetime import datetime
import pandas as pd
import pytest
from nova_chart_db_bridge import project,compare_native,symbol_args,DateUnavailable

DAYS=['20261125','20261126','20261127']
BARS={'20261125':(100,110,90,105,1000),'20261126':(105,115,100,110,1200),'20261127':(110,120,105,115,1300)}

def test_raw_chart_and_native_cache_are_never_joined():
    native=pd.DataFrame([[100,110,90,105,900],[105,115,100,110,1200],[110,121,105,115,1300],[115,123,110,120,1400]],
      columns=['Open','High','Low','Close','Volume'],index=pd.to_datetime(['2026-11-25','2026-11-26','2026-11-27','2026-11-30']))
    r=project('005930.KS',DAYS,BARS,native);k=r['kis_comparison']
    assert r['selected_day']=='2026-11-27' and r['chart']['close']==[105,110,115]
    assert r['before']==2 and r['after']==0 and not r['series_joined'] and r['extra_provider_calls']==0
    assert k['common_days']==3 and k['ohlc_matches']==2 and k['volume_matches']==2
    assert k['latest_kis_day']=='2026-11-30' and k['latest_kis_close']==120
    assert not k['splice_allowed'] and not k['price_basis_verified'] and not r['orders_enabled']
    assert compare_native(BARS,None)['state']=='NO_KIS_CACHE'
    assert compare_native(BARS,pd.concat([native,native.iloc[-1:]]))['state']=='INVALID_KIS_CACHE'

def test_explicit_gap_and_invalid_archive_rejection():
    r=project('005930.KS',DAYS,{d:BARS[d] for d in DAYS[:2]})
    assert r['missing_stock_sessions']==1 and r['archive_cutoff']=='2026-11-27' and r['selected_day']=='2026-11-26'
    with pytest.raises(DateUnavailable):project('005930.KS',DAYS,{DAYS[0]:BARS[DAYS[0]]})
    for days,bars in [(DAYS+DAYS[:1],BARS),(DAYS,dict(BARS,**{'20261130':BARS[DAYS[0]]})),
                      (DAYS,dict(BARS,**{DAYS[0]:(100,90,80,105,100)}))]:
        with pytest.raises(ValueError):project('005930.KS',days,bars)
    with pytest.raises(ValueError):symbol_args('DEMO')

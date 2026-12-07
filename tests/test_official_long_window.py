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

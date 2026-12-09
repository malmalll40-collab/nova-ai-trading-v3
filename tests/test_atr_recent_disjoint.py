import pytest
from nova_atr_recent_disjoint import additional_panel
from nova_atr_reversal_research import panel

def test_additional_panel_is_deterministic_and_disjoint():
    codes=[str(i).zfill(6) for i in range(500)]
    q=additional_panel(codes)
    assert len(q)==100 and not q&panel(codes)
    assert q==additional_panel(list(reversed(codes)))
    with pytest.raises(ValueError):additional_panel(codes[:199])

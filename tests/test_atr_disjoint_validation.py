import pytest
from nova_atr_disjoint_validation import validation_panel
from nova_atr_retest_filters import ranked

def test_disjoint_predefined_ranks():
    codes=[str(i).zfill(6) for i in range(500)]
    p=validation_panel(codes)
    assert len(p)==100 and not p.intersection(ranked(codes)[:300])
    assert p==set(ranked(codes)[300:400])==validation_panel(reversed(codes))
    with pytest.raises(ValueError,match='PANEL_SIZE'):validation_panel(codes[:399])

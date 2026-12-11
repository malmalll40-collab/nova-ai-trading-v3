import json
import numpy as np
import pytest
import nova_rre_path_diagnostic as m
FLAT=(100,101,99,100)
def test_early_up_then_later_down():
    q=m.inspect([(100,105,99,100),(100,101,94,95),FLAT,FLAT,FLAT])
    assert q[1]["first"]=="up_first" and q[5]["first"]=="up_first"
    assert q[5]["up_touched"] and q[5]["down_touched"]
def test_same_bar_ambiguous_not_success():
    q=m.inspect([(100,105,94,100),FLAT,FLAT,FLAT,FLAT])
    assert q[1]["first"]=="ambiguous" and q[5]["first"]=="ambiguous"
    a=m.summarize([q],0)[2]
    assert a["up_first_pct"]==0 and a["up_first_upper_bound_resolved_pct"]==100
def test_later_gap_determines_first_touch():
    q=m.inspect([FLAT,(105,106,94,100),FLAT,FLAT,FLAT])
    assert q[3]["first"]=="up_first" and q[3]["first_day"]==2
    q=m.inspect([FLAT,(94,106,93,100),FLAT,FLAT,FLAT])
    assert q[3]["first"]=="down_first"
def test_cost_adjusted_target_and_horizon():
    q=m.inspect([(100,103.5,99,103),FLAT,(100,105,99,100),FLAT,FLAT])
    assert not q[1]["up_touched"] and q[3]["up_touched"]
    assert q[1]["first"]=="neither" and q[3]["first_day"]==3
def test_fade_and_unresolved_bounds_strict_json():
    q=m.inspect(np.array([(100,105,99,100),FLAT,FLAT,FLAT,FLAT],dtype=float))
    a=m.summarize([q],2)[2]
    assert a["up_first_pct"]==100 and a["fade_share_of_up_touched_pct"]==100
    assert a["up_first_lower_bound_all_entries_pct"]==100/3
    json.dumps(a,allow_nan=False)
def test_no_resolved_not_zero():
    a=m.summarize([],2)[0]
    assert a["up_touch_pct"] is None and a["mean_mfe_stress_pct"] is None
    assert a["up_first_lower_bound_all_entries_pct"]==0
def test_invalid_later_bar_rejected():
    with pytest.raises(Exception):m.inspect([FLAT,FLAT,FLAT,FLAT,(100,90,99,100)])

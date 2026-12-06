from datetime import datetime, timezone
from unittest.mock import MagicMock
import pytest
import nova_render_egress_probe as p
def test_in_range():
    r=p.classify(b"74.220.52.7\n")
    assert r["in_reported_ranges"] and not r["kiwoom_route_verified"] and not r["static_ip_verified"]
def test_outside():
    assert not p.classify(b"8.8.8.8")["in_reported_ranges"]
def test_invalid_addresses():
    for x in (b"10.0.0.1",b"2001:db8::1",b"<html>no",b"x"*65):
        with pytest.raises(ValueError):p.classify(x)
def test_date_gate():
    now=datetime(2026,12,6,22,tzinfo=timezone.utc)
    assert p.allowed({"NOVA_RENDER_EGRESS_PROBE_DATE":"2026-12-07"},now)
    assert not p.allowed({},now)
    assert not p.allowed({"NOVA_RENDER_EGRESS_PROBE_DATE":"2026-12-06"},now)
def test_single_fixed_url_without_redirects():
    s=MagicMock()
    resp=s.get.return_value.__enter__.return_value
    resp.status_code=200
    resp.iter_content.return_value=[b"74.220.60.5"]
    assert p.observe(s)["ipv4"]=="74.220.60.5"
    s.get.assert_called_once_with(p.URL,headers={"Accept":"text/plain"},timeout=(3,4),allow_redirects=False,stream=True)

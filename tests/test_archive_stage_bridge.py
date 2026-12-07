from datetime import datetime
from zoneinfo import ZoneInfo
import pytest
from forward_shadow import daily_archive as a
from forward_shadow import collector as c
from research_energy_pro.archive_stage_bridge import prepare

DAY='20261204'
NOW=datetime(2026,12,7,8,2,tzinfo=ZoneInfo('Asia/Seoul'))

def fixture():
    p={}
    for service,(kind,market) in c.SERVICES.items():
        if kind=='idx':
            row=dict(BAS_DD=DAY,IDX_NM='코스피' if market=='KOSPI' else '코스닥',CLSPRC_IDX='1000.10')
        else:
            row=dict(BAS_DD=DAY,MKT_NM=market,ISU_CD='000001' if market=='KOSPI' else '000002',TDD_CLSPRC='100',CMPPREVDD_PRC='0',TDD_OPNPRC='100',TDD_HGPRC='100',TDD_LWPRC='100',ACC_TRDVOL='100',ACC_TRDVAL='10000',MKTCAP='100000',LIST_SHRS='1000')
        p[service]=c.canonical(dict(OutBlock_1=[row]))
    packed,digest=a.encode(p)
    _,summary=c.convert(p,DAY,dict(KOSPI=1,KOSDAQ=1))
    return packed,digest,2,summary

def test_verified_archive_normalizes_without_provider():
    stocks,indices,digest=prepare(fixture(),DAY,NOW)
    assert len(stocks)==2 and len(indices)==2 and len(digest)==64
    assert {r['ISU_CD'] for r in stocks}=={'000001','000002'}
    assert all(r['ACC_TRDVOL']==100 for r in stocks)
    assert all(r['close']=='1000.10' for r in indices)

@pytest.mark.parametrize('case',['digest','count','response_hash','early'])
def test_bad_or_unpublished_archive_rejected(case):
    packed,digest,n,summary=fixture()
    now=NOW
    if case=='digest':digest='0'*64
    if case=='count':n+=1
    if case=='response_hash':summary['response_sha256']['stk_bydd_trd']='0'*64
    if case=='early':now=NOW.replace(hour=7,minute=59)
    with pytest.raises(ValueError):prepare((packed,digest,n,summary),DAY,now)

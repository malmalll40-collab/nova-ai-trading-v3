import hashlib,gzip,json
import pytest
from nova_rebound_annual_archive import member,index_close
from nova_rebound_entry_research import panel

def fixture(rows):
    day='20161128';s='KOSPI';b=gzip.compress(json.dumps(dict(day=day,service=s,OutBlock_1=rows)).encode())
    return dict(service=s,day=day,file=f'{s}/{day}.json.gz',rows=len(rows),sha256=hashlib.sha256(b).hexdigest()),b

def test_annual_member_hash_and_identity():
    row=dict(BAS_DD='20161128',ISU_CD='000001',MKT_NM='KOSPI')
    meta,b=fixture([row]);assert member(meta,b,'2016')==[row]
    with pytest.raises(ValueError,match='MEMBER_HASH'):member(meta,b+b'x','2016')
    with pytest.raises(ValueError,match='MEMBER_IDENTITY'):member(meta,b,'2017')

def test_annual_member_duplicate_market_or_date_rejected():
    row=dict(BAS_DD='20161128',ISU_CD='000001',MKT_NM='KOSPI')
    for rows,reason in [([row,row],'STOCK_IDENTITY'),([dict(row,MKT_NM='KOSDAQ')],'STOCK_IDENTITY'),([dict(row,BAS_DD='20161129')],'ROW_IDENTITY')]:
        meta,b=fixture(rows)
        with pytest.raises(ValueError,match=reason):member(meta,b,'2016')

def test_index_close_requires_exact_market():
    row=dict(IDX_NM='코스피',CLSPRC_IDX='1,978.13')
    assert index_close([row,dict(IDX_NM='코스피 (외국주포함)',CLSPRC_IDX='')],'KOSPI')==1978.13
    with pytest.raises(ValueError,match='INDEX_IDENTITY'):index_close([row,row],'KOSPI')
    with pytest.raises(ValueError,match='INDEX_CLOSE'):index_close([dict(row,CLSPRC_IDX='nan')],'KOSPI')

def test_rebound_nested_200_panel():
    codes=[str(i).zfill(6) for i in range(200)]
    assert len(panel(codes,100))==100 and panel(codes,100)[:30]==panel(codes)
    assert panel(codes[::-1],100)==panel(codes,100)
    with pytest.raises(ValueError,match='PANEL_SIZE'):panel(codes,200)


def test_second_panel_disjoint_and_deterministic():
    codes=[str(i).zfill(6) for i in range(400)]
    a=panel(codes,100);b=panel(codes,100,100)
    assert len(a)==len(b)==100 and not set(a)&set(b)
    assert b==panel(codes[::-1],100,100)

def test_invalid_panel_offset_rejected():
    for size,offset in [(30,100),(100,1),(100,-1),(100,True)]:
        with pytest.raises(ValueError,match='PANEL_OFFSET'):panel(['000001'],size,offset)

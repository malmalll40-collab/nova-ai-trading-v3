import unittest
from research_v30.forward_krx_daily import collect,normalize,index_row,NUM,MARKETS
D='20261126'
class KRXTests(unittest.TestCase):
    def setUp(self):
        self.inventory=[dict(BAS_DD=D,market=m,ISU_CD=c) for m,c in [('KOSPI','000020'),('KOSDAQ','000250')]]
        self.calls=[]
    def request(self,endpoint,day,key):
        self.calls.append(endpoint)
        for r in self.inventory:
            stock,index,name=MARKETS[r['market']]
            if endpoint==stock:return [dict(r,MKT_NM=r['market'],**{k:'-10' if k=='CMPPREVDD_PRC' else '1,000' for k in NUM})]
            if endpoint==index:return [dict(BAS_DD=D,IDX_NM=name,CLSPRC_IDX='1,234.56')]
        raise AssertionError(endpoint)
    def test_four_requests(self):
        s,i=collect(D,'fake',self.inventory,self.request);self.assertEqual(len(self.calls),4);self.assertEqual(len(s),2);self.assertEqual(s[0]['CMPPREVDD_PRC'],-10);self.assertEqual(i[0]['close'],'1234.56')
    def test_missing_stock(self):
        inv=self.inventory+[dict(BAS_DD=D,market='KOSPI',ISU_CD='000040')]
        with self.assertRaisesRegex(ValueError,'universe'):collect(D,'fake',inv,self.request)
    def test_duplicate_inventory(self):
        with self.assertRaises(ValueError):collect(D,'fake',self.inventory+self.inventory,self.request)
        self.assertEqual(self.calls,[])
    def test_invalid_values(self):
        r=self.request('sto/stk_bydd_trd',D,'fake')[0]
        for change in [dict(BAS_DD='20261127'),dict(ISU_CD='20'),dict(TDD_CLSPRC='-'),dict(LIST_SHRS='-1')]:
            with self.assertRaises(ValueError):normalize([dict(r,**change)],'KOSPI',D)
    def test_index_ambiguity(self):
        r=dict(BAS_DD=D,IDX_NM='코스피',CLSPRC_IDX='1234')
        with self.assertRaises(ValueError):index_row([r,r],'KOSPI',D)
if __name__=='__main__':unittest.main()

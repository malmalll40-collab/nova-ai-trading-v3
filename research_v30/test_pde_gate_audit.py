import unittest,itertools
import pandas as pd
try:
    from research_v30.pde_gate_audit import masks,failures,choose,GATES
except ModuleNotFoundError:
    from pde_gate_audit import masks,failures,choose,GATES
class GateAuditTests(unittest.TestCase):
    def test_truth_table(self):
        p=pd.DataFrame(list(itertools.product([False,True],repeat=5)),columns=GATES);m=masks(p);f=failures(p)
        self.assertEqual(m.core.tolist(),[a and b and c and (d or e) for a,b,c,d,e in p.itertuples(index=False,name=None)])
        self.assertTrue((f.eq(0)==m.core).all())
        for name,bit in [('market',1),('trend',2),('risk',4),('confirmation',8)]:self.assertTrue((m['omit_'+name]==f.isin([0,bit])).all())
        self.assertTrue((~m.strength_only|m.core).all());self.assertTrue((~m.entry_only|m.core).all())
    def test_fill_preserves_core(self):
        p=pd.DataFrame([(True,True,True,True,False),(False,True,True,True,False),(False,True,True,True,True)],columns=GATES).join(pd.DataFrame(dict(day=['a']*3,code=['A','B','C'],turnover_log=[1.,3.,2.])))
        p=p.join(masks(p));self.assertEqual(choose(p,'fill_market').code.tolist(),['A','B']);self.assertEqual(choose(p,'omit_market').code.tolist(),['B','C'])
    def test_labels_do_not_affect_choice(self):
        p=pd.DataFrame([(True,True,True,True,False),(False,True,True,True,True)],columns=GATES).join(pd.DataFrame(dict(day=['a']*2,code=['A','B'],turnover_log=[1.,2.])))
        p=p.join(masks(p));self.assertEqual(choose(p,'fill_market').index.tolist(),choose(p.assign(r5=-99,mae5=-99),'fill_market').index.tolist())

import unittest
import pandas as pd
try:
    from research_v30.pde_adaptive_core import candidates,freeze,RULES
except ModuleNotFoundError:
    from pde_adaptive_core import candidates,freeze,RULES
class AdaptiveTests(unittest.TestCase):
    def test_core_gate_and_veto(self):
        p=pd.DataFrame(dict(day=['a']*4,code=['A','B','C','D'],core=[True,True,True,False],strength_gate=[True,True,False,True],entry_gate=[True,False,True,True],relative20=[.1]*4,relative20_d5_0=[.01]*4,relative20_d10_5=[.01]*4,index20=[0.]*4,turnover_log=[3.,2.,1.,4.],risk_active=[True]*4,risk_score=[.9,.2,.1,.1]))
        self.assertEqual(candidates(p,'strength_veto').code.tolist(),['B'])
        self.assertEqual(candidates(p.assign(risk_active=False),'strength_veto').code.tolist(),['A','B'])
        self.assertEqual(candidates(p,'core').code.tolist(),['A','B'])
    def test_freeze_requires_both_stress_cases_and_retention(self):
        base=dict(clean_winners=10,trades=20,unknown=0,adverse_rate=.3,terminal_return_pct=2.,recovery=4.)
        r={k:base.copy() for k in RULES[:-1]}
        r['strength']=dict(base,terminal_return_pct=4.,recovery=4.)
        self.assertEqual(freeze(r),'core')
        r['strength'].update(recovery=6.,clean_winners=8)
        self.assertEqual(freeze(r),'core')
        r['strength']['clean_winners']=9
        self.assertEqual(freeze(r),'strength')
    def test_no_activation_on_insufficient_support(self):
        base=dict(clean_winners=0,trades=0,unknown=0,adverse_rate=float('nan'),terminal_return_pct=0.,recovery=0.)
        self.assertEqual(freeze({k:base.copy() for k in RULES[:-1]}),'core')

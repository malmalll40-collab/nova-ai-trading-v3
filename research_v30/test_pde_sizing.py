import unittest
import numpy as np,pandas as pd
try:from research_v30.pde_sizing import weights,portfolio
except ModuleNotFoundError:from pde_sizing import weights,portfolio
class SizingTests(unittest.TestCase):
    def test_weights_and_fallback(self):
        p=pd.DataFrame({'risk_score':[.2,.5,.8]})
        np.testing.assert_allclose(weights(p,'step',True),[1,1,.5]);np.testing.assert_allclose(weights(p,'step',False),[.75]*3)
        np.testing.assert_allclose(weights(p,'linear',True)+weights(p,'reverse',True),[1.5]*3)
        with self.assertRaises(ValueError):weights(p.assign(risk_score=np.nan),'step',True)
    def test_unknown_ticket(self):
        p=pd.DataFrame(dict(day=['0'],code=['A'],r5=[np.nan],weight=[.5]));days=list(map(str,range(6)))
        self.assertEqual(portfolio(p,days,.006,0)['terminal_return_pct'],-5)
        self.assertEqual(portfolio(p,days,.006,1)['terminal_return_pct'],0)
    def test_duplicate_and_known_return(self):
        p=pd.DataFrame(dict(day=['0','1'],code=['A','A'],r5=[10.,10.],weight=[.5,1.]));r=portfolio(p,list(map(str,range(7))),0,0)
        self.assertEqual(r['trades'],1);self.assertEqual(r['duplicate_skips'],1);self.assertAlmostEqual(r['terminal_return_pct'],.5)

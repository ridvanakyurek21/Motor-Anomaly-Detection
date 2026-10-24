import unittest
from types import SimpleNamespace
try:
    import numpy as np
    from App.AI.tools.operating_context_study import context_vector
    from App.AI.tools.diagnose_healthy_v1 import PGSpeed
    AVAILABLE=True
except ImportError:AVAILABLE=False

@unittest.skipUnless(AVAILABLE,'Optional research packages required')
class OperatingContextTests(unittest.TestCase):
    def test_pg_six_pulses_per_revolution(self):
        pg=PGSpeed();value=None
        for n in range(7):
            for state,stamp in [(0,n*10000),(1,n*10000+100)]:
                s=SimpleNamespace(time_issues=(),values=[0]*9+[state],timestamp_us=stamp,usable=lambda indices:True)
                speed=pg.push(s)
                if speed is not None:value=speed
        self.assertAlmostEqual(value,1000.)
    def test_feature_order_and_spread(self):
        d={k:dict(median=i,p05=i-1,p95=i+2) for k,i in [('rpm',1000),('current_a',.1),('bus_voltage_v',24)]}
        np.testing.assert_allclose(context_vector(d),[1000,3,.1,3,24,3])

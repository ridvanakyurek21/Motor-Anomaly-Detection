import unittest
try:
    import numpy as np
    from App.AI.tools.supervised_band_study import features
    AVAILABLE=True
except ImportError:
    AVAILABLE=False

@unittest.skipUnless(AVAILABLE,'Optional numpy/scipy/sklearn research environment required')
class BandStudyTests(unittest.TestCase):
    def test_amplitude_retained_and_spectrum_localized(self):
        t=np.arange(4000)/1000
        x=np.column_stack([np.sin(2*np.pi*100*t)]*3)
        edges=[1,10,20,35,80,150,300,450]
        a=np.array(features(x,1000,edges));b=np.array(features(2*x,1000,edges))
        np.testing.assert_allclose(b[:3]-a[:3],np.log(2),atol=1e-8)
        bands=a[9:].reshape(-1,3)
        self.assertEqual(int(np.argmax(bands[:,0])),4)
    def test_nonfinite_rejected(self):
        with self.assertRaises(ValueError):features(np.full((4000,3),np.nan),1000,[1,10,35])

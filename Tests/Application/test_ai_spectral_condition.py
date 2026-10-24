import math
import unittest
from App.AI.tools.spectral_condition_v3 import spectral_features

class SpectralFeatureTests(unittest.TestCase):
    def signal(self,f,scale=1,offset=0):
        return [(offset+scale*math.sin(2*math.pi*f*n/100),0.,0.) for n in range(400)]
    def test_band_localization(self):
        for frequency,band in [(5,0),(15,1),(25,2)]:
            x=spectral_features(self.signal(frequency))
            self.assertEqual(max(range(3),key=x.__getitem__),band)
            self.assertGreater(math.exp(x[band]),.99)
    def test_amplitude_and_dc_invariance(self):
        a=spectral_features(self.signal(15))
        b=spectral_features(self.signal(15,3,7))
        for x,y in zip(a,b):self.assertAlmostEqual(x,y,places=6)
    def test_invalid_and_zero_energy_rejected(self):
        for x in [[],[(0.,0.,0.)]*400,[(math.nan,0.,0.)]*400]:
            with self.assertRaises(ValueError):spectral_features(x)

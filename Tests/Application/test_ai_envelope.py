import unittest
try:
    import numpy as np
    from App.AI.tools.envelope_study import envelope_features
    AVAILABLE=True
except ImportError:AVAILABLE=False

@unittest.skipUnless(AVAILABLE,'Optional research packages required')
class EnvelopeTests(unittest.TestCase):
    def test_modulation_band_and_amplitude_preserved(self):
        t=np.arange(4000)/1000
        signal=(1+.5*np.sin(2*np.pi*25*t))*np.sin(2*np.pi*200*t)
        x=np.column_stack([signal]*3)
        a=np.array(envelope_features(x,1000));b=np.array(envelope_features(x*2,1000))
        self.assertEqual(int(np.argmax(a[3:].reshape(6,3)[:,0])),2)
        np.testing.assert_allclose(b[:3]-a[:3],np.log(2),atol=1e-7)
    def test_lowrate_rejected(self):
        with self.assertRaises(ValueError):envelope_features(np.zeros((400,3)),100)

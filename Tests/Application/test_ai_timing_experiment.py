import unittest
from App.AI.timing_experiment import PhaseWindows,synthetic_sample


class TimingExperimentTests(unittest.TestCase):
    def test_jitter_boundary_and_rms_invariance(self):
        baseline=PhaseWindows(0);jitter=PhaseWindows(2000)
        for n in range(400):
            a=baseline.push('d',synthetic_sample(n))
            b=jitter.push('d',synthetic_sample(n,stamp_us=n*10000+(1000 if n%2 else -1000)))
        self.assertEqual(a['rms_demeaned'],b['rms_demeaned'])
        self.assertEqual(b['observed_phase_span_us'],2000)
        self.assertFalse(b['timing_verified'])

    def test_one_microsecond_over_bound_breaks(self):
        b=PhaseWindows(2000)
        for n in range(399):b.push('d',synthetic_sample(n))
        self.assertIsNone(b.push('d',synthetic_sample(399,stamp_us=3990000+2001)))
        self.assertEqual(b.summary()['discarded_samples'],399)

    def test_slow_drift_cannot_accumulate_unbounded(self):
        b=PhaseWindows(2000)
        for n in range(400):b.push('d',synthetic_sample(n,stamp_us=n*10010))
        self.assertEqual(b.summary()['windows'],0)
        self.assertGreater(b.summary()['reasons']['phase_span'],0)

    def test_large_pause_and_sequence_loss(self):
        for change in (dict(stamp_us=9990000),dict(sequence=401)):
            b=PhaseWindows(2000)
            for n in range(399):b.push('d',synthetic_sample(n))
            self.assertIsNone(b.push('d',synthetic_sample(399,**change)))
            self.assertEqual(b.summary()['pending_samples'],1)

    def test_missing_physical_sample_can_be_hidden_by_retimestamping(self):
        # Deliberate counterexample: metadata alone cannot establish true continuity.
        b=PhaseWindows(2000)
        for n in range(400):w=b.push('d',synthetic_sample(n,value=1 if n>=200 else 0))
        self.assertIsNotNone(w)
        self.assertFalse(w['training_reference_eligible'])

    def test_invalid_and_identity_reset(self):
        b=PhaseWindows(2000)
        for n in range(399):b.push('d',synthetic_sample(n))
        self.assertIsNone(b.push('other',synthetic_sample(399)))
        s=synthetic_sample(400);s['flags']=3
        b.push('other',s)
        self.assertEqual(b.summary()['rejected_samples'],1)

    def test_wrap_and_nonpositive_timestamp(self):
        b=PhaseWindows(2000)
        for n in range(400):w=b.push('d',synthetic_sample(n,sequence=(0xFFFFFF00+n)%(1<<32)))
        self.assertIsNotNone(w)
        b=PhaseWindows(2000);b.push('d',synthetic_sample(0))
        b.push('d',synthetic_sample(1,stamp_us=0))
        self.assertEqual(b.summary()['reasons']['continuity'],1)

if __name__=='__main__':unittest.main()

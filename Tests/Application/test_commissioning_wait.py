import types,unittest
from App.AI import commissioning as C

class CalibrationWaitTests(unittest.TestCase):
    def monitor(self,n=4,fast=20):
        return types.SimpleNamespace(comm_recs=[dict(pwm_percent=40) for _ in range(n)],comm_fast={40:[{}]*fast})
    def test_four_windows_at_deadline_waits(self):
        self.assertTrue(C.wait_for_phase(self.monitor(),40,30,30,30))
    def test_fifth_window_ends_wait_immediately(self):
        self.assertFalse(C.wait_for_phase(self.monitor(5),40,30.1,30,30))
    def test_fast_samples_also_required(self):
        self.assertTrue(C.wait_for_phase(self.monitor(5,9),40,31,30,30))
    def test_wait_is_bounded_even_with_no_data(self):
        self.assertFalse(C.wait_for_phase(self.monitor(0,0),40,40,30,30))
    def test_short_explicit_diagnostic_not_extended(self):
        self.assertFalse(C.wait_for_phase(self.monitor(0),40,1,1,1))
    def test_other_duty_cannot_satisfy_phase(self):
        self.assertFalse(C.phase_complete(self.monitor(10),60))
    def test_before_deadline_wait_helper_not_used(self):
        self.assertFalse(C.wait_for_phase(self.monitor(),40,29,30,30))

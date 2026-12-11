"""Minimal executable counterexamples, asserting original failure and isolated fix."""
import unittest
from unittest.mock import patch
from App.AI.tools.v3_statefix import H,OriginalMonitor,PhaseSafeMonitor


def record(duty=40,start=0,end=10_000_000,label='overload'):
    return dict(pwm_percent=duty,start_us=start,end_us=end,label=label,ai_window={'vib_centroid':99},
                scores={'overload':150},features={},extra={},residual={},fired=[])


class Pipe:
    def __init__(self):self.ph=[40,0,10**15];self.pending=[];self.latest_us=10_000_000;self.fast_base={}
    def begin_phase(self,d,t):self.ph=[d,t,10**15];self.latest_us=t
    def current_phase(self):return self.ph
    def push(self,s):out=self.pending;self.pending=[];return out
    def sensor_faults(self):return []
    def fast_checks(self):return []
    def quality(self):return []


def monitor(cls):
    m=cls(None,None);m.pipe=Pipe();m.ready=True;m.monitoring=True
    return m


class PhaseStateTests(unittest.TestCase):
    def test_confirmed_old_fault_not_relabelled_as_new_speed_fault(self):
        outcomes={}
        for cls in [OriginalMonitor,PhaseSafeMonitor]:
            m=monitor(cls);r=record();m.win_active=('overload',10_000_000,r)
            m.begin_phase(80,10_100_000,True)
            with patch.object(H,'fast_features',lambda p:{}):d=m.tick()
            outcomes[cls]=d['labels']
        self.assertIn('overload',outcomes[OriginalMonitor]);self.assertEqual(outcomes[PhaseSafeMonitor],[])
    def test_two_consecutive_windows_cannot_span_different_phases(self):
        for cls,expected in [(OriginalMonitor,True),(PhaseSafeMonitor,False)]:
            m=monitor(cls);m.pipe.pending=[record()];m.push({});m.begin_phase(80,11_000_000,True)
            m.pipe.pending=[record(80,14_000_000,24_000_000)];m.push({})
            self.assertEqual(m.win_active is not None,expected)
    def test_spectrum_window_does_not_cross_phase(self):
        for cls,leaks in [(OriginalMonitor,True),(PhaseSafeMonitor,False)]:
            m=monitor(cls);m.last_ai_window=(10_000_000,{'vib_centroid':99});m.begin_phase(80,10_100_000,True)
            self.assertEqual(m.last_ai_window is not None,leaks)
    def test_delayed_closed_phase_record_not_applied_to_current_phase(self):
        for cls,leaks in [(OriginalMonitor,True),(PhaseSafeMonitor,False)]:
            m=monitor(cls);m.begin_phase(80,11_000_000,True);m.pipe.pending=[record()];m.push({})
            self.assertEqual(m.win_prev is not None,leaks)
    def test_same_duty_restart_also_resets_window_evidence(self):
        m=monitor(PhaseSafeMonitor);m.win_prev='imbalance';m.begin_phase(40,20_000_000,True)
        self.assertIsNone(m.win_prev)
    def test_same_phase_confirmation_still_works(self):
        m=monitor(PhaseSafeMonitor)
        for start in [3_000_000,5_000_000]:m.pipe.pending=[record(start=start,end=start+10_000_000)];m.push({})
        self.assertIsNotNone(m.win_active)
    def test_environment_persistence_preserved(self):
        m=monitor(PhaseSafeMonitor);m.env_count=7;m.counts.update(sensor=9,thermal=9,overload=9)
        m.begin_phase(80,10_000_000,True)
        self.assertEqual(m.env_count,7);self.assertEqual(m.counts['sensor'],9);self.assertEqual(m.counts['thermal'],9)
        self.assertNotIn('overload',m.counts)
    def test_commissioning_still_accepts_completed_previous_phase_windows(self):
        m=monitor(PhaseSafeMonitor);m.begin_phase(80,11_000_000,False);m.pipe.pending=[record()];m.push({})
        self.assertEqual(len(m.comm_recs),1)

if __name__=='__main__':unittest.main()

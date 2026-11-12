import unittest
from App.AI.service.live import trial_metrics,explain_tr

class TrialTests(unittest.TestCase):
    def test_turkish_messages_distinguish_missing_data_and_no_detection(self):
        self.assertIn('DEĞERLENDİRİLEMEDİ',explain_tr(dict(anomaly_score=None)))
        self.assertIn('Anomali algılanmadı',explain_tr(dict(anomaly_score=20,review_required=False)))
        r=dict(anomaly_score=80,review_required=True,status='review',threshold=50,sensor_scores={'NTC':80},explanations=[dict(sensor='NTC',feature='temperature_above_ambient',value=10,expected=3)])
        self.assertIn('referanstan yüksek',explain_tr(r))

    def test_dynamic_low_acceleration_keeps_real_fault_guards(self):
        from App.PC.motor_reference import Guard
        from Tests.Application.test_motor_reference import sample
        g=Guard(.7,45);g.allow_low_acceleration=True
        g.ingest(sample(1,values=(-20,21,-7)),1000000,1)
        with self.assertRaises(RuntimeError):g.ingest(sample(1,values=(3000,0,0)),1000000,1)
        with self.assertRaises(RuntimeError):g.ingest(sample(1,status=-1),1000000,1)

    def test_transition_context_uses_applied_commands(self):
        from App.AI.service.context import transition_context
        self.assertEqual(transition_context([(0,0),(12000000,40)],10000000,15000000),'startup')
        self.assertEqual(transition_context([(0,40),(12000000,41)],10000000,15000000),'acceleration')
        self.assertEqual(transition_context([(0,50),(12000000,49)],10000000,15000000),'deceleration')
        self.assertEqual(transition_context([(0,40),(12000000,0)],10000000,15000000),'stop')
    def test_startup_cannot_borrow_steady_or_acceleration_reference(self):
        from App.AI.service.engine import residuals
        model={'reference':[dict(state='transition',pwm=40,transition_context='acceleration') for _ in range(30)]}
        self.assertIsNone(residuals(model,dict(state='transition',pwm=40,transition_context='startup')))

    def test_live_monitor_only_keeps_current_and_driver_stop(self):
        from App.PC.motor_reference import Guard
        from Tests.Application.test_motor_reference import sample
        g=Guard(.7,45);g.monitor_only_temperature_vibration=True
        g.ingest(sample(1,values=(3000,0,0)),1000000,1)
        g.ingest(sample(3,values=(50000,1000,4000)),1000000,1)
        with self.assertRaises(RuntimeError):g.ingest(sample(2,values=(800000,12000,1000)),1000000,1)
        with self.assertRaises(RuntimeError):g.ingest(sample(3,values=(50000,0,4000)),1000000,1)
        with self.assertRaises(RuntimeError):g.ingest(sample(1,status=-1),1000000,1)

    def test_guided_colors_and_order(self):
        from App.AI.service.live import GUIDE,colored
        from unittest.mock import patch
        self.assertEqual([x[0] for x in GUIDE],sorted(x[0] for x in GUIDE))
        self.assertLess(GUIDE[-1][0],480)
        with patch('sys.stdout.isatty',return_value=True):
            self.assertTrue(colored('yönerge','32').startswith('\033[32m'))
            self.assertTrue(colored('alarm','31').startswith('\033[31m'))

    def test_model_only_omits_rules_and_keeps_numeric_evidence(self):
        from App.AI.service.live import model_alarm
        self.assertIsNone(model_alarm(dict(anomaly_score=None,status='limit_exceeded')))
        self.assertIsNone(model_alarm(dict(anomaly_score=30,threshold=50)))
        r=dict(anomaly_score=70,threshold=50,review_required=False,sensor_scores={'NTC':70,'ENCODER':20},explanations=[dict(sensor='NTC',feature='temperature_above_ambient',value=10,expected=3,z=7)])
        out=model_alarm(r)
        self.assertEqual(out['evidence'],r['explanations']);self.assertNotIn('review_required',out)
        self.assertEqual(list(out['sensor_scores']),['NTC'])

    def window(self,start,score,alarm):return dict(start_us=start,end_us=start+5000000,anomaly_score=score,review_required=alarm)
    def test_event_detection_and_unmarked_reviews(self):
        windows=[self.window(0,10,False),self.window(5000000,80,True),self.window(10000000,70,True)]
        r=trial_metrics(windows,[dict(label='vibration',start_us=6000000,end_us=9000000)])
        self.assertTrue(r['interventions'][0]['detected']);self.assertEqual(r['normal_review_windows'],1)
    def test_unsupported_not_counted_as_missed_fault(self):
        r=trial_metrics([self.window(0,None,True)],[dict(label='temperature',start_us=0,end_us=5000000)])
        self.assertIsNone(r['interventions'][0]['detected']);self.assertEqual(r['normal_scored_windows'],0)
    def test_missed_marked_intervention(self):
        r=trial_metrics([self.window(0,10,False)],[dict(label='vibration',start_us=0,end_us=5000000)])
        self.assertFalse(r['interventions'][0]['detected']);self.assertFalse(r['measured_real_fault_accuracy'])
    def test_boundaries_do_not_leak_event_to_next_window(self):
        r=trial_metrics([self.window(5000000,80,True)],[dict(label='vibration',start_us=0,end_us=5000000)])
        self.assertEqual(r['normal_review_windows'],1)

if __name__=='__main__':unittest.main()

import unittest
from App.AI.service.decision import AlarmDecision

def row(i,scores,**kw):
    return dict(start_us=i*5000000,end_us=(i+1)*5000000,operating_state='steady',pwm_percent=40,transition_context=None,anomaly_score=max(scores.values()),sensor_scores=scores,threshold=50,review_required=max(scores.values())>=50,limit_violations=[],**kw)

class DecisionTests(unittest.TestCase):
    def test_isolated_candidate_retained_without_red_alarm(self):
        d=AlarmDecision();r=d.apply(row(0,{'ENCODER':75}))
        self.assertTrue(r['candidate_review_required']);self.assertFalse(r['review_required']);self.assertEqual(r['alarm_state'],'pending')
        self.assertEqual(d.apply(row(1,{'ENCODER':10}))['alarm_state'],'clear')
    def test_sustained_same_sensor(self):
        d=AlarmDecision()
        for i in range(2):self.assertFalse(d.apply(row(i,{'NTC':70}))['review_required'])
        self.assertTrue(d.apply(row(2,{'NTC':70}))['review_required'])
    def test_different_sensors_cannot_vote_as_one(self):
        d=AlarmDecision()
        for i,s in enumerate(['NTC','ADXL345','ENCODER']):self.assertFalse(d.apply(row(i,{s:70}))['review_required'])
    def test_extreme_immediate(self):self.assertTrue(AlarmDecision().apply(row(0,{'ADXL345':91}))['review_required'])
    def test_invalid_breaks_persistence(self):
        d=AlarmDecision();d.apply(row(0,{'NTC':70}));d.apply(row(1,{'NTC':70}))
        r=d.apply(dict(start_us=10000000,end_us=15000000,anomaly_score=None,review_required=True))
        self.assertEqual(r['alarm_state'],'unavailable');self.assertTrue(r['review_required'])
        self.assertFalse(d.apply(row(3,{'NTC':70}))['review_required'])
    def test_context_change_resets(self):
        d=AlarmDecision();d.apply(row(0,{'NTC':70}));d.apply(row(1,{'NTC':70}));r=row(2,{'NTC':70});r['pwm_percent']=50
        self.assertFalse(d.apply(r)['review_required'])
    def test_limits_immediate(self):
        r=row(0,{'NTC':60});r['limit_violations']=['temperature'];self.assertEqual(AlarmDecision().apply(r)['alarm_state'],'limit')
    def test_no_mutation(self):
        r=row(0,{'NTC':60});AlarmDecision().apply(r);self.assertNotIn('alarm_state',r)
if __name__=='__main__':unittest.main()

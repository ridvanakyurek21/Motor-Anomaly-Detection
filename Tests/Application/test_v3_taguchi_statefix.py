import unittest
from unittest.mock import patch
from App.AI.tools import v3_taguchi_statefix as T

class TrainingPolicyTests(unittest.TestCase):
    def meta(self,**kw):
        r=dict(status='valid',faults=[],source='taguchi-l9',setup={});r.update(kw);return r
    def record(self,sid,source,days):
        return dict(session=sid,source=source,day=days[0],days=days,members=[sid],training_ticks=60,
            run=dict(center={40:{'ntc':25}},s_comm={40:{'ntc':.1}},ticks=[(40,{'ntc':25.1})]*60))
    def test_faults_never_normal_training(self):
        self.assertFalse(T.eligible(self.meta(faults=['imbalance'])))
        self.assertFalse(T.eligible(self.meta(status='uncertain')))
        self.assertTrue(T.eligible(self.meta(status='valid_with_note')))
    def test_taguchi_encoder_mask(self):
        self.assertTrue(T.mask(self.meta()))
    def test_day_excludes_both_ends_of_pair(self):
        rows=[self.record('a','faz-c-v1',['day1','day2']),self.record('b','taguchi-l9',['day3'])]
        p=T.fit(rows,'combined_pairs',excluded_day='day2')
        self.assertEqual(p['training_members'],[['b']]);self.assertNotIn('day2',p['training_days'])
    def test_old_control_excludes_taguchi(self):
        rows=[self.record('a','faz-c-v1',['day1']),self.record('b','taguchi-l9',['day3'])]
        p=T.fit(rows,'old_halves');self.assertEqual(p['training_members'],[['a']])
    def test_final_combined_includes_both_sources(self):
        rows=[self.record('a','faz-c-v1',['day1']),self.record('b','taguchi-l9',['day3'])]
        p=T.fit(rows,'combined_halves');self.assertEqual(p['training_members'],[['a'],['b']]);self.assertFalse(p['synthetic_training'])
    def test_endpoint_exclusion(self):
        a=self.record('a','faz-c-v1',['day1']);a['members']=['ref','a']
        p=T.fit([a,self.record('b','taguchi-l9',['day3'])],'combined_pairs',excluded_sessions=['ref'])
        self.assertEqual(p['training_members'],[['b']])

if __name__=='__main__':unittest.main()

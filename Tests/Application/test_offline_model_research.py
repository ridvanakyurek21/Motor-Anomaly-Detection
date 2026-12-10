import unittest
from App.AI.tools.offline_model_research import window_truth,conformal_p,persistent,vector,FEATURES

class OfflineResearchTests(unittest.TestCase):
    def test_partial_load_windows_are_not_training_negatives(self):
        meta={'session_id':'tg-R5-b','faults':['overload','imbalance'],'metrics':[{'duty_percent':60,'start_us':0,'load_window_s':[5,30]}]}
        row={'pwm_percent':60,'start_us':6000000,'end_us':16000000}
        self.assertEqual(window_truth(meta,row),[1,1])
        row.update(start_us=25000000,end_us=35000000)
        self.assertEqual(window_truth(meta,row),[-1,1])
        row.update(start_us=60000000,end_us=70000000)
        self.assertEqual(window_truth(meta,row),[0,1])

    def test_conformal_resolution_uses_independent_records(self):
        self.assertEqual(conformal_p(999,[1,2,3,4]),.2)
        self.assertEqual(conformal_p(999,[]),1)
        self.assertEqual(conformal_p(0,[1,2]),1)

    def test_persistence_does_not_cross_speed_or_gap(self):
        rows=[{'session':'s','duty':60,'start_us':0},{'session':'s','duty':80,'start_us':2000000}]
        self.assertEqual(persistent(rows,[.9,.9]),set())
        rows[1]['duty']=60
        self.assertEqual(persistent(rows,[.9,.9]),{'s'})
        rows[1]['session']='other'
        self.assertEqual(persistent(rows,[.9,.9]),set())
        rows[1]['session']='s'
        rows[1]['start_us']=6000000
        self.assertEqual(persistent(rows,[.9,.9]),set())

    def test_metadata_and_rule_labels_are_not_features(self):
        r={'features':{},'residual':{},'extra':{},'session_id':'leak','truth':'imbalance','fired':['imbalance_order']}
        self.assertEqual(len(vector(r)),len(FEATURES))
        self.assertNotIn('leak',str(vector(r)))
        self.assertTrue(all('session' not in k and 'mass' not in k for k in FEATURES))

if __name__=='__main__':unittest.main()

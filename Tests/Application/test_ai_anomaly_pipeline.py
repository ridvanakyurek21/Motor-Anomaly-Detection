import copy,json,tempfile,unittest
from pathlib import Path
import numpy as np
from App.AI.anomaly_pipeline import fit,review,index100,save,load,validate,features


def fixture():
    rows=[]
    for load in (19,64,128):
        for label in (0,1):
            for i in range(3):
                x=np.zeros((16,18));x[:,:3]=-3+label*2+i*.002
                x[:,3:6]=2+label*2;x[:,6:9]=3+label*4;x[:,9:]=-8+label*4+i*.002
                rows.append(dict(record_id=f'{load}-{label}-{i}',group=i+1,label=label,load=load,
                                 low=x.tolist(),source_sha256='fixture',context={
                                     'current_a':{'median':.3+label*.1},'rpm':{'median':1000.},
                                     'bus_voltage_v':{'median':24.}}))
    return rows


class TestAnomalyPipeline(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.rows=fixture();cls.model=fit(cls.rows)
    def row(self):return copy.deepcopy(self.rows[1])
    def test_index_bounds_and_monotonicity(self):
        d=np.r_[0,np.logspace(-12,9,1000)];s=index100(d)
        self.assertTrue(np.all(np.diff(s)>=0));self.assertEqual(s[0],0);self.assertTrue(np.all(s<=100));self.assertEqual(index100(3),50)
    def test_index_rejects_invalid(self):
        for v in (-1,float('nan'),float('inf')):
            with self.subTest(v=v),self.assertRaises(ValueError):index100(v)
    def test_healthy_positive_evidence_can_filter(self):
        r=review(self.model,self.row(),0)
        self.assertTrue(r['stage1_visible']);self.assertEqual(r['verifier']['decision'],'healthy_supported');self.assertFalse(r['final_alert'])
    def test_known_fault_is_retained(self):
        r=review(self.model,self.rows[4]);self.assertTrue(r['final_alert']);self.assertEqual(r['verifier']['decision'],'anomaly_supported')
    def test_single_window_spike_not_diluted(self):
        r=self.row();r['low'][8][0]+=5
        a=review(self.model,r);self.assertGreater(a['anomaly_score'],90);self.assertTrue(a['final_alert']);self.assertLess(a['persistent_score'],a['peak_score'])
    def test_slow_drift_increases_persistent_deviation(self):
        r=self.row();a=np.asarray(r['low']);a[:,:3]+=np.linspace(0,1,len(a))[:,None];r['low']=a.tolist()
        self.assertGreater(review(self.model,r)['persistent_score'],review(self.model,self.row())['persistent_score'])
    def test_tiny_current_changes_are_monotonic(self):
        scores=[]
        for delta in [0,.00001,.0001,.001,.01,.1,1]:
            r=self.row();r['context']['current_a']['median']+=delta;scores.append(review(self.model,r)['sensor_scores']['current'])
        self.assertTrue(np.all(np.diff(scores)>0))
    def test_current_deviation_attribution(self):
        r=self.row();r['context']['current_a']['median']+=1;a=review(self.model,r)
        self.assertEqual(a['evidence'][0]['sensor'],'current');self.assertTrue(a['final_alert']);self.assertTrue(a['verifier']['strong_deviation_guard'])
    def test_speed_and_voltage_attribution(self):
        for key,sensor,delta in [('rpm','speed',1500),('bus_voltage_v','voltage',5)]:
            r=self.row();r['context'][key]['median']+=delta;a=review(self.model,r);self.assertEqual(a['evidence'][0]['sensor'],sensor)
    def test_multisensor_evidence_preserved(self):
        r=self.row();r['context']['current_a']['median']+=.4;r['low'][4][0]+=2;a=review(self.model,r)
        self.assertGreater(a['sensor_scores']['current'],80);self.assertGreater(a['sensor_scores']['vibration'],80)
    def test_threshold_changes_display_not_score_or_verifier(self):
        r=self.rows[4];a=review(self.model,r,0);b=review(self.model,r,100)
        self.assertEqual(a['anomaly_score'],b['anomaly_score']);self.assertEqual(a['verifier'],b['verifier']);self.assertTrue(a['final_alert']);self.assertFalse(b['final_alert'])
    def test_threshold_includes_equal_score(self):
        r=self.rows[4];s=review(self.model,r)['anomaly_score'];self.assertTrue(review(self.model,r,s)['stage1_visible'])
    def test_invalid_threshold(self):
        for v in (-1,101,float('nan'),float('inf'),'30'):
            with self.subTest(v=v),self.assertRaises(ValueError):review(self.model,self.row(),v)
    def test_missing_context_rejected(self):
        r=self.row();del r['context']
        with self.assertRaises(ValueError):review(self.model,r)
    def test_nonfinite_data_rejected(self):
        for v in (float('nan'),float('inf')):
            r=self.row();r['low'][0][0]=v
            with self.assertRaises(ValueError):review(self.model,r)
            r=self.row();r['context']['rpm']['median']=v
            with self.assertRaises(ValueError):review(self.model,r)
    def test_unsupported_condition_rejected(self):
        r=self.row();r['load']=96
        with self.assertRaises(ValueError):review(self.model,r)
    def test_one_window_no_invented_change(self):
        r=self.row();r['low']=r['low'][:1];self.assertEqual(review(self.model,r)['change_score'],0)
    def test_empty_and_wrong_dimension_rejected(self):
        for a in ([],[[1]*17]):
            r=self.row();r['low']=a
            with self.assertRaises(ValueError):review(self.model,r)
    def test_prediction_does_not_use_target_label(self):
        a=self.row();b=copy.deepcopy(a);b['label']=1
        self.assertEqual(review(self.model,a),review(self.model,b))
    def test_healthy_reference_not_trained_on_faults(self):
        a=copy.deepcopy(self.rows)
        for r in a:
            if r['label']:r['low']=(np.asarray(r['low'])+10).tolist()
        self.assertEqual(fit(a)['references'],self.model['references'])
    def test_insufficient_healthy_coverage_rejected(self):
        with self.assertRaises(ValueError):fit([r for r in self.rows if not(r['load']==19 and r['label']==0 and r['group']!=1)])
    def test_duplicate_training_rejected(self):
        with self.assertRaises(ValueError):fit(self.rows+[self.rows[0]])
    def test_model_roundtrip_and_tamper_rejection(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'model.json';save(self.model,p);self.assertEqual(review(load(p),self.row()),review(self.model,self.row()))
            e=json.loads(p.read_text());e['model']['policy']['strong_score_guard']=100;p.write_text(json.dumps(e))
            with self.assertRaises(ValueError):load(p)
    def test_invalid_reference_scale_rejected(self):
        m=copy.deepcopy(self.model);m['references']['19']['scale'][0]=0
        with self.assertRaises(ValueError):validate(m)
    def test_repeated_calls_do_not_adapt_reference(self):
        before=copy.deepcopy(self.model)
        for r in self.rows:review(self.model,r)
        self.assertEqual(before,self.model)
    def test_strict_json_and_no_probability_claim(self):
        r=review(self.model,self.row());json.dumps(r,allow_nan=False);self.assertFalse(r['score_is_probability']);self.assertFalse(r['deployment_approved'])
    def test_real_fold_separation_and_counts(self):
        p=Path('App/AI/work/two-stage-v1/results.json')
        if not p.exists():self.skipTest('Study not run')
        r=json.loads(p.read_text());self.assertEqual(len(r['records']),37)
        for a in r['audit']:
            self.assertFalse(set(a['train_ids'])&set(a['held_ids']))
            for ids in a['healthy_reference_ids'].values():self.assertTrue(set(ids)<=set(a['train_ids']))
        for m in r['comparison']:
            self.assertEqual(m['TP']+m['FN'],27);self.assertEqual(m['TN']+m['FP'],10)

if __name__=='__main__':unittest.main()

import copy,json,tempfile,unittest
from pathlib import Path
import numpy as np
from App.AI import monitor_model as mm
from Tests.Application.test_ai_anomaly_pipeline import fixture

class TestMonitorPackage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows=fixture();rng=np.random.default_rng(72)
        for r in cls.rows:
            a=np.asarray(r['low']);a+=rng.normal(0,.01,a.shape);r['low']=a.tolist()
            for k in r['context']:r['context'][k].update(p05=r['context'][k]['median']*.99,p95=r['context'][k]['median']*1.01)
        cls.head=mm.fit_head(cls.rows,('energy','knn3'))[0];cls.head.update(threshold=.5,width=.2)
        n=mm.fit_novelty(cls.rows);n.update(threshold=2.,width=1.)
        cls.model=dict(schema=mm.SCHEMA,deployment_approved=False,fault_head=cls.head,novelty_head=n)
    def test_portable_all_families_and_representations(self):
        for mode in mm.MODES:
            for kind in mm.KINDS:
                with self.subTest(mode=mode,kind=kind):
                    h,e,s=mm.fit_head(self.rows,(mode,kind));X=s.transform(np.asarray([mm.vector(r,mode)for r in self.rows]))
                    expected=e.decision_function(X)if hasattr(e,'decision_function')else e.predict_proba(X)[:,1]
                    np.testing.assert_allclose(mm.scores(h,self.rows),expected,atol=1e-6)
    def test_target_label_not_used(self):
        a=copy.deepcopy(self.rows[0]);b=copy.deepcopy(a);b['label']=1
        self.assertEqual(mm.predict(self.model,a),mm.predict(self.model,b))
    def test_index_monotonic_and_threshold_anchor(self):
        values=[mm.display_index(v,.5,.2)for v in np.linspace(-100,100,1000)]
        self.assertTrue(np.all(np.diff(values)>=0));self.assertEqual(mm.display_index(.5,.5,.2),50)
    def test_invalid_index_parameters(self):
        for args in [(0,0,0),(0,0,-1),(float('nan'),0,1),(0,float('inf'),1)]:
            with self.assertRaises(ValueError):mm.display_index(*args)
    def test_display_filter_does_not_retrain_or_change_alert(self):
        a=mm.predict(self.model,self.rows[4],0);b=mm.predict(self.model,self.rows[4],100)
        self.assertEqual(a['fault_index'],b['fault_index']);self.assertEqual(a['fault_alert'],b['fault_alert']);self.assertTrue(a['visible']);self.assertEqual(b['visible'],b['inspection_index']>=100)
    def test_invalid_display_threshold(self):
        for t in [-1,101,float('nan'),'50']:
            with self.assertRaises(ValueError):mm.predict(self.model,self.rows[0],t)
    def test_novelty_never_vetoes_fault(self):
        m=copy.deepcopy(self.model);m['novelty_head']['threshold']=1e8
        r=mm.predict(m,self.rows[4]);self.assertTrue(r['fault_alert']);self.assertFalse(r['novelty_alert']);self.assertEqual(r['decision'],'fault_pattern_detected')
    def test_novelty_review_survives_negative_fault_head(self):
        m=copy.deepcopy(self.model);m['fault_head']['threshold']=2;m['novelty_head']['threshold']=-1
        r=mm.predict(m,self.rows[0]);self.assertFalse(r['fault_alert']);self.assertTrue(r['novelty_alert']);self.assertEqual(r['decision'],'novel_deviation_review')
    def test_healthy_only_novelty_training(self):
        a=copy.deepcopy(self.rows)
        for r in a:
            if r['label']:r['low']=(np.asarray(r['low'])+100).tolist()
        self.assertEqual(mm.fit_novelty(a),mm.fit_novelty(self.rows))
    def test_axis_permutation_invariance(self):
        r=copy.deepcopy(self.rows[0]);x=np.asarray(r['low']);r['low']=x.reshape(len(x),6,3)[:,:,::-1].reshape(len(x),18).tolist()
        for mode in mm.MODES:np.testing.assert_allclose(mm.vector(r,mode),mm.vector(self.rows[0],mode),atol=1e-12)
    def test_energy_removes_crest_and_kurtosis(self):
        r=copy.deepcopy(self.rows[0]);x=np.asarray(r['low']);x[:,3:9]+=100;r['low']=x.tolist()
        np.testing.assert_array_equal(mm.vector(r,'energy'),mm.vector(self.rows[0],'energy'))
        self.assertFalse(np.array_equal(mm.vector(r,'legacy'),mm.vector(self.rows[0],'legacy')))
    def test_shape_band_fractions_gain_invariant(self):
        r=copy.deepcopy(self.rows[0]);x=np.asarray(r['low']);x[:,:3]+=2;x[:,9:]+=4;r['low']=x.tolist()
        np.testing.assert_allclose(mm.vector(r,'shape')[1:4],mm.vector(self.rows[0],'shape')[1:4],atol=1e-12)
    def test_invalid_data_rejected(self):
        for x in [[],[[0]*17],[[float('nan')]*18]]:
            r=copy.deepcopy(self.rows[0]);r['low']=x
            with self.assertRaises(ValueError):mm.predict(self.model,r)
    def test_context_identity_and_missing_rejected(self):
        r=copy.deepcopy(self.rows[0]);r['context']['record_id']='wrong'
        with self.assertRaises(ValueError):mm.vector(r,'energy_context')
        del r['context']
        with self.assertRaises(ValueError):mm.vector(r,'energy_context')
    def test_context_source_hash_rejected(self):
        r=copy.deepcopy(self.rows[0]);r['context']['source_sha256']='wrong'
        with self.assertRaises(ValueError):mm.vector(r,'energy_context')
    def test_wide_profile_and_dimensions(self):
        r=copy.deepcopy(self.rows[0]);r.update(load=38,rpm=1500)
        self.assertEqual(mm.vector(r,'wide_energy').shape,(10,));self.assertEqual(mm.vector(r,'wide_legacy').shape,(14,))
        r['load']=96
        with self.assertRaises(ValueError):mm.vector(r,'wide_energy')
    def test_unsupported_rpm_rejected(self):
        r=copy.deepcopy(self.rows[0]);r['rpm']=3000
        with self.assertRaises(ValueError):mm.vector(r,'wide_energy')
    def test_model_save_load_and_tamper(self):
        with tempfile.TemporaryDirectory()as tmp:
            p=Path(tmp)/'model.json';mm.save(self.model,p);self.assertEqual(mm.predict(mm.load(p),self.rows[0]),mm.predict(self.model,self.rows[0]))
            e=json.loads(p.read_text());e['model']['fault_head']['threshold']=.8;p.write_text(json.dumps(e))
            with self.assertRaises(ValueError):mm.load(p)
    def test_corrupt_scale_rejected(self):
        m=copy.deepcopy(self.model);m['fault_head']['scale'][0]=0
        with self.assertRaises(ValueError):mm.validate(m)
    def test_cyclic_tree_rejected(self):
        m=copy.deepcopy(self.model);h=mm.fit_head(self.rows,('energy','trees'))[0];h.update(threshold=.5,width=.2);m['fault_head']=h;h['trees'][0]['left'][0]=0
        with self.assertRaises(ValueError):mm.validate(m)
    def test_no_online_reference_mutation(self):
        before=copy.deepcopy(self.model)
        for r in self.rows:mm.predict(self.model,r)
        self.assertEqual(before,self.model)
    def test_json_and_no_probability_or_deployment_claim(self):
        r=mm.predict(self.model,self.rows[0]);json.dumps(r,allow_nan=False);self.assertFalse(r['score_is_probability']);self.assertFalse(r['deployment_approved'])
    def test_original_source_code_frozen(self):
        import hashlib
        contract=json.loads(Path('App/AI/experiments/openbldc-record-v1/execution_contract.json').read_text())
        for n,h in contract['code_sha256'].items():self.assertEqual(hashlib.sha256(Path(n).read_bytes()).hexdigest(),h)

if __name__=='__main__':unittest.main()

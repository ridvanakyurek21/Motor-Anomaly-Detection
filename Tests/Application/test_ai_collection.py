import copy,json,tempfile,unittest
from pathlib import Path
import numpy as np
from App.AI.tools import train_collection as t
from App.AI import collection_monitor as cm


class TestCollection(unittest.TestCase):
    def signal(self,fs=1000):
        time=np.arange(2*fs)/fs
        return np.column_stack([np.sin(2*np.pi*20*time)+.1*np.sin(2*np.pi*210*time),np.sin(2*np.pi*23*time),np.sin(2*np.pi*19*time)])

    def test_fixed_dimensions_finite(self):
        for f in t.both(self.signal(),1000):
            self.assertEqual(len(f),len(t.FEATURE_NAMES));self.assertTrue(np.isfinite(f).all())

    def test_shape_features_are_gain_invariant(self):
        x=self.signal()
        np.testing.assert_allclose(t.features(x,1000)[t.SHAPE],t.features(x*7,1000)[t.SHAPE],rtol=1e-9,atol=1e-9)

    def test_axis_permutation_invariance(self):
        x=self.signal();np.testing.assert_allclose(t.features(x,1000),t.features(x[:,[2,0,1]],1000),atol=1e-12)

    def test_nan_and_flat_rejected(self):
        for x in [np.zeros((2000,3)),np.full((2000,3),float('nan'))]:
            with self.assertRaises(ValueError):t.features(x,1000)

    def test_low_band_rejects_high_carrier(self):
        fs=1000;time=np.arange(2000)/fs
        a=np.sin(2*np.pi*10*time)[:,None];b=a+10*np.sin(2*np.pi*250*time)[:,None]
        self.assertGreater(t.both(b,fs)[0][0],t.both(a,fs)[0][0]+1)
        self.assertLess(abs(t.both(b,fs)[1][0]-t.both(a,fs)[1][0]),.05)

    def test_short_record_has_matching_feature_schema(self):
        x=self.signal()[:1300]
        for features in t.both(x,1000):
            self.assertEqual(len(features),len(t.FEATURE_NAMES));self.assertTrue(np.isfinite(features).all())

    def test_invalid_inference_features_fail_closed(self):
        for x in [np.empty((0,len(t.FEATURE_NAMES))),np.full((2,len(t.FEATURE_NAMES)),np.nan)]:
            with self.assertRaises(ValueError):cm.window_scores({},x)

    def test_export_parity_and_invalid_tree(self):
        rng=np.random.default_rng(42);rows=[]
        for i in range(12):rows.append(dict(id=str(i),source='a',domain='a',label=i%2,x=rng.normal(i%2,1,(5,len(t.FEATURE_NAMES)))))
        model=t.fit(rows,t.SHAPE)
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'model.json';t.export(model,t.SHAPE,.5,p,[r['id'] for r in rows],'low100');m=cm.load(p)
            x=np.concatenate([r['x'] for r in rows]);np.testing.assert_allclose(cm.window_scores(m,x),model.predict_proba(x[:,t.SHAPE])[:,1],atol=1e-12)
            m['trees'][0]['left'][0]=0;p.write_text(json.dumps(m))
            with self.assertRaises(ValueError):cm.load(p)

    def test_real_manifest_excludes_reserved_and_copies(self):
        path=t.OUT/'protocol.json'
        if not path.exists():self.skipTest('Manifest absent')
        jobs=json.loads(path.read_text())['jobs'];self.assertEqual(len({j['id'] for j in jobs}),len(jobs))
        self.assertTrue(all('96mA' not in j['id'] for j in jobs if j['source']=='openbldc'))
        self.assertTrue(all(j['path'].endswith('.mat') for j in jobs if j['source']=='ottawa'))
        self.assertTrue(all(j['domain']=='kaist' for j in jobs if j['source'].startswith('kaist')))

    def test_real_domain_test_has_no_source_family_overlap(self):
        path=t.OUT/'results.json'
        if not path.exists():self.skipTest('Training in progress')
        jobs={j['id']:j for j in json.loads((t.OUT/'protocol.json').read_text())['jobs']}
        for result in json.loads(path.read_text()).values():
            for a in result['audit']:
                self.assertFalse(set(a['test_ids'])&(set(a['training_ids'])|set(a['calibration_ids'])))
                self.assertTrue(all(jobs[i]['domain']!=a['domain'] for i in a['training_ids']))
                self.assertTrue(all(jobs[i]['domain']==a['domain'] for i in a['test_ids']))

    def test_real_band_pairs_and_finite_cache(self):
        caches=list(t.CACHE.glob('*.npz'))
        if not caches:self.skipTest('No extracted caches')
        for p in caches:
            with np.load(p,allow_pickle=False) as c:
                self.assertEqual(c['full'].shape,c['low100'].shape)
                self.assertEqual(c['full'].shape[1],len(t.FEATURE_NAMES))
                self.assertTrue(np.isfinite(c['full']).all());self.assertTrue(np.isfinite(c['low100']).all())

    def test_frozen_core_is_unchanged(self):
        contract=json.loads((t.ROOT/'App/AI/experiments/openbldc-record-v1/execution_contract.json').read_text())
        for name,digest in contract['code_sha256'].items():self.assertEqual(t.sha(t.ROOT/name),digest)


if __name__=='__main__':unittest.main()

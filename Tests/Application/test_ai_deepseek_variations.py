import copy
import json
import unittest
import numpy as np
from App.AI.tools.deepseek_variations import enrich, series, OUT, ARMS, digest, merge_attempts


class VariationTests(unittest.TestCase):
    def test_retry_cannot_resample_success_or_repeat(self):
        original=dict(arm='a',case_id='c',status='ok')
        with self.assertRaises(ValueError):merge_attempts([original],[original])
        failed=dict(original,status='error')
        self.assertEqual(merge_attempts([failed],[original])[('a','c')]['status'],'ok')
        self.assertEqual(merge_attempts([failed],[failed,original])[('a','c')]['status'],'ok')
        with self.assertRaises(ValueError):merge_attempts([failed],[failed,failed,original])
        with self.assertRaises(ValueError):merge_attempts([failed],[original,original])

    def test_band_fractions_and_amplitude_scaling(self):
        rng=np.random.default_rng(30);x=rng.normal(size=(10,30))
        row=dict(full=x.tolist());original=series(row)
        x[:,:3]+=np.log(4);x[:,9:]+=np.log(16)
        changed=series(dict(full=x.tolist()))
        np.testing.assert_allclose(changed['rms_g'],4*original['rms_g'])
        bands=[k for k in original if k.startswith('power_fraction_')]
        np.testing.assert_allclose(sum(original[k] for k in bands),np.ones(10))
        for k in bands:np.testing.assert_allclose(original[k],changed[k])

    def test_enrichment_does_not_use_target_label(self):
        rng=np.random.default_rng(12)
        rows=[dict(record_id=f'r{i}',label=i%2,load=64,full=rng.normal(size=(10,30)).tolist()) for i in range(5)]
        ctx={r['record_id']:{k:{'median':1} for k in ('rpm','current_a','bus_voltage_v')} for r in rows}
        a=enrich({},rows[0],rows[1:],ctx,True)
        target=dict(rows[0],label=1-rows[0]['label'])
        self.assertEqual(a,enrich({},target,rows[1:],ctx,True))

    def test_prepared_ablation_and_fold_isolation(self):
        if not (OUT/'protocol.json').exists():self.skipTest('Study not prepared')
        protocol=json.loads((OUT/'protocol.json').read_text());truth=json.loads((OUT/'truth.json').read_text())
        self.assertEqual(digest(truth),protocol['truth_sha256'])
        self.assertEqual(len(truth),37)
        for audit in protocol['audit']:self.assertNotIn(audit['held_group'],audit['training_groups'])
        for arm in ARMS:
            packets=json.loads((OUT/f'{arm}.json').read_text())
            self.assertEqual(len(packets),37)
            self.assertEqual(digest(packets),protocol['packets_sha256'][arm])
            for t in truth:self.assertNotIn(t['record_id'],json.dumps(packets))
            for packet in packets:
                self.assertNotIn('label',packet)
                self.assertNotIn('prediction',packet)
        a=json.loads((OUT/'labeled_examples.json').read_text())
        b=json.loads((OUT/'visual_reasoning.json').read_text())
        self.assertEqual(a,b)


if __name__=='__main__':unittest.main()

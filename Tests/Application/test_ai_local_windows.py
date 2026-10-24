import copy
import unittest
from App.AI.local_windows import LocalAdxlWindows
from App.AI.evidence_contract import validate_document,binding_context_hash
from App.AI.references import Binding


def sample(n, **overrides):
    s=dict(sensor=1,boot=1,record=n*2+1,sequence=n,timestamp_us=n*10000,
           valid=True,flags=1,time_estimated=True,values=dict(x_raw=n%2,y_raw=2,z_raw=3))
    s.update(overrides);return s


class LocalWindowTests(unittest.TestCase):
    def test_exact_window_features_and_coverage(self):
        b=LocalAdxlWindows(allow_estimated_time=True)
        outputs=[b.push('d',sample(n)) for n in range(401)]
        w=outputs[399]
        self.assertEqual(w['mean'],[.5,2,3]);self.assertEqual(w['rms_demeaned'],[.5,0,0])
        self.assertEqual(w['end_us']-w['start_us'],3990000)
        self.assertFalse(w['pilot_model_compatible'])
        self.assertEqual(b.summary()['pending_tail_samples'],1)

    def test_strict_time_rejects_all(self):
        b=LocalAdxlWindows()
        for n in range(400):self.assertIsNone(b.push('d',sample(n)))
        self.assertEqual(b.summary()['rejected_samples'],400)

    def test_gap_invalid_warning_unknown_reset(self):
        for overrides in (dict(flags=3),dict(valid=False),dict(flags=5),dict(flags=9)):
            b=LocalAdxlWindows(allow_estimated_time=True)
            for n in range(399):b.push('d',sample(n))
            self.assertIsNone(b.push('d',sample(399,**overrides)))
            self.assertEqual(b.summary()['discarded_partial_samples'],399)
            self.assertIsNone(b.push('d',sample(400)))

    def test_time_and_sequence_break_no_bridge(self):
        for overrides in (dict(timestamp_us=4000001),dict(sequence=800),dict(record=1)):
            b=LocalAdxlWindows(allow_estimated_time=True)
            for n in range(399):b.push('d',sample(n))
            self.assertIsNone(b.push('d',sample(399,**overrides)))
            self.assertEqual(b.summary()['continuity_breaks'],1)
            self.assertEqual(b.summary()['pending_tail_samples'],1)

    def test_identity_and_provenance_reset(self):
        b=LocalAdxlWindows(allow_estimated_time=True)
        for n in range(399):b.push('d',sample(n))
        self.assertIsNone(b.push('other',sample(399)))
        self.assertEqual(b.summary()['discarded_partial_samples'],399)
        self.assertIsNone(b.push('other',sample(400,flags=0,time_estimated=False)))
        self.assertEqual(b.summary()['reasons']['time_provenance_change'],1)

    def test_sequence_wrap_accepted(self):
        b=LocalAdxlWindows(allow_estimated_time=True)
        for n in range(400):w=b.push('d',sample(n,sequence=(0xFFFFFF00+n)%(1<<32)))
        self.assertIsNotNone(w)
        self.assertEqual(b.summary()['continuity_breaks'],0)


class EvidenceContractTests(unittest.TestCase):
    def setUp(self):
        self.binding=Binding('i','m','DC','mount1','acq1','cal1','a'*64,'output','counts')
        self.item=dict(session_id='s',device='d',boot=1,installation='i',first_record=1,last_record=50,
                       measurement_summary=dict(segment_sha256='b'*64))
        self.doc=dict(schema='local-evidence-v1',kind='health',binding_context_sha256=binding_context_hash(self.binding),
                      scope={k:self.item[k] for k in ('device','boot','installation','first_record','last_record')},
                      session_id='s',segment_sha256='b'*64,author='test author',recorded_at='2026-10-19T10:00:00+03:00',
                      method='synthetic declaration',limitations='not physical proof',health='healthy')

    def test_consistency_is_not_approval(self):
        r=validate_document(self.doc,'health',self.item,self.binding)
        self.assertTrue(r['scope_consistent']);self.assertFalse(r['automatic_reference_approval'])

    def test_wrong_scope_segment_revision_session_rejected(self):
        for field,value in (('scope',{}),('segment_sha256','c'*64),('binding_context_sha256','c'*64),('session_id','other')):
            doc=copy.deepcopy(self.doc);doc[field]=value
            with self.assertRaises(ValueError):validate_document(doc,'health',self.item,self.binding)

    def test_attribution_and_timezone_required(self):
        for field,value in (('author',''),('recorded_at','2026-10-19'),('health','maybe')):
            doc=dict(self.doc);doc[field]=value
            with self.assertRaises(ValueError):validate_document(doc,'health',self.item,self.binding)

    def test_calibration_channel_and_revision_contract(self):
        doc=dict(self.doc,kind='calibration',calibration_revision='cal1',channels=[dict(name='x',unit='g',method='fixture',reference_instrument='test reference',uncertainty='not evaluated')])
        validate_document(doc,'calibration',self.item,self.binding)
        doc['channels']*=2
        with self.assertRaises(ValueError):validate_document(doc,'calibration',self.item,self.binding)

    def test_bound_calibration_file_no_hash_cycle_and_tamper(self):
        import tempfile,json
        from pathlib import Path
        from dataclasses import replace
        from App.AI.session_packages import digest
        from App.AI.evidence_contract import verify_bound_documents
        doc=dict(self.doc,kind='calibration',calibration_revision='cal1',channels=[dict(name='x',unit='g',method='fixture',reference_instrument='test reference',uncertainty='not evaluated')])
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'cal.json'
            path.write_text(json.dumps(doc))
            sha=digest(path)
            binding=replace(self.binding,calibration_evidence_sha256=sha)
            item=dict(self.item,evidence={'calibration':dict(path='cal.json',sha256=sha)})
            result=verify_bound_documents(folder,item,binding)
            self.assertTrue(result['calibration']['scope_consistent'])
            self.assertEqual(result['health']['status'],'missing')
            with self.assertRaises(ValueError):verify_bound_documents(folder,item,self.binding)
            path.write_text('{}')
            with self.assertRaises(ValueError):verify_bound_documents(folder,item,binding)

    def test_acquisition_boolean_and_hashes(self):
        doc=dict(self.doc,kind='acquisition',independent_session=True,acquisition_id='a',separation_reason='test only',firmware_sha256='c'*64,configuration_sha256='d'*64)
        validate_document(doc,'acquisition',self.item,self.binding)
        doc['independent_session']='true'
        with self.assertRaises(ValueError):validate_document(doc,'acquisition',self.item,self.binding)

if __name__=='__main__':unittest.main()

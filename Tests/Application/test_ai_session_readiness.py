import json,tempfile,unittest
from dataclasses import asdict
from pathlib import Path
from App.AI.references import Binding
from App.AI.session_packages import digest
from App.AI.session_readiness import REQUIRED,check_readiness


class ReadinessTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
        binding=Binding('i','m','DC','m1','a1','c1','a'*64,'output','raw')
        self.manifest=dict(schema='session-readiness-v1',scope=dict(device='d',installation='i',session_id='s',boot=1,first_record=1,last_record=50),segment_sha256='b'*64,binding=asdict(binding),evidence={})
        self.docs={}
        for kind in REQUIRED:
            d=dict(schema='session-readiness-evidence-v1',kind=kind,scope=self.manifest['scope'],segment_sha256='b'*64,binding_sha256=binding.fingerprint)
            d.update(revision=1,settings={'adxl_hz':100},sensor_ids=[1,2,3,4,5],start_device_us=0,first_sample_us=1,last_sample_us=2,stop_device_us=3,start_ack_ok=True,stop_ack_ok=True,committed_record=50,review='synthetic',health='healthy',review_status='accepted',reviewer='fixture',method='synthetic only')
            self.docs[kind]=d
        self.save()

    def save(self):
        for kind,d in self.docs.items():
            p=self.root/(kind+'.json');p.write_text(json.dumps(d))
            self.manifest['evidence'][kind]=dict(path=p.name,sha256=digest(p))

    def test_complete_declarations_never_activate(self):
        r=check_readiness(self.root,self.manifest)
        self.assertEqual(r['status'],'DECLARATIONS_COMPLETE_REVIEW_REQUIRED')
        self.assertFalse(r['training_reference_eligible'])
        self.assertFalse(r['raw_wire_and_db_binding_verified'])

    def test_missing_and_malformed_input_block(self):
        r=check_readiness(self.root,{})
        self.assertEqual(r['status'],'BLOCKED')
        self.assertIn('physical_binding_missing_or_invalid',r['blockers'])

    def test_config_change_and_short_commit(self):
        self.docs['configuration_after']['revision']=2;self.docs['commit']['committed_record']=49;self.save()
        r=check_readiness(self.root,self.manifest)
        self.assertIn('configuration_changed',r['blockers']);self.assertIn('commit:incomplete',r['blockers'])

    def test_boundary_order_and_boolean_strings(self):
        self.docs['boundaries']['stop_device_us']=0;self.docs['boundaries']['start_ack_ok']='true';self.save()
        r=check_readiness(self.root,self.manifest)
        self.assertIn('boundaries:time_order_invalid',r['blockers']);self.assertIn('boundaries:ack_missing',r['blockers'])

    def test_tamper_path_escape_scope_and_descriptors(self):
        (self.root/'health.json').write_text('{}')
        self.manifest['evidence']['timing']['path']='../elsewhere'
        r=check_readiness(self.root,self.manifest)
        self.assertIn('health:file_or_hash_invalid',r['blockers']);self.assertIn('timing:file_or_hash_invalid',r['blockers'])
        self.docs['descriptors']['sensor_ids']=[1,'2'];self.docs['calibration']['segment_sha256']='c'*64;self.save()
        r=check_readiness(self.root,self.manifest)
        self.assertIn('descriptors:five_sensor_inventory_required',r['blockers']);self.assertIn('calibration:scope_or_schema_mismatch',r['blockers'])

if __name__=='__main__':unittest.main()

import copy
import unittest
from dataclasses import replace
from App.AI.adapters_v2 import record_from_manifest,BL_VERSION
from App.AI.splits_v2 import validate_assignment,make_lock,verify_lock


def fixture():
    records=[];assignment={}
    for i,role in enumerate(['train','development','calibration','test','test']):
        r=record_from_manifest(dict(source='OpenBLDCData',source_version=BL_VERSION,
            record_id=f'r{i}',file_paths=[f'{i}.csv'],sha256=str(i)*64,
            physical_motor_id=None,session_id=None,conservative_asset_group='unknown',
            equivalence_group=f'e{i}',shared_defect_group='bearing-1' if i==4 else None,
            annotation=dict(health='anomalous' if i==4 else 'healthy',quality='clean',
                            speed_setpoint_rpm=1000,brake_setting_ma=64,supply='mait',label_evidence='fixture')))
        records.append(r);assignment[r.record_id]=role
    return records,assignment


class SplitTests(unittest.TestCase):
    def validate(self,r,a,**kw):
        return validate_assignment(r,a,claim=kw.pop('claim','record_holdout_known_setup'),**kw)

    def test_record_holdout_does_not_claim_motor_independence(self):
        r,a=fixture();result=self.validate(r,a)
        self.assertFalse(result['physical_motor_generalization_allowed'])
        with self.assertRaisesRegex(ValueError,'identity is unknown'):self.validate(r,a,claim='unseen_physical_motor')

    def test_duplicate_payload_across_roles_rejected(self):
        r,a=fixture();r[3]=replace(r[3],files=r[0].files)
        with self.assertRaisesRegex(ValueError,'Equivalent content'):self.validate(r,a)

    def test_semantic_duplicate_across_roles_rejected(self):
        r,a=fixture();r[3]=replace(r[3],equivalence_group=r[0].equivalence_group)
        with self.assertRaisesRegex(ValueError,'Equivalent content'):self.validate(r,a)

    def test_seen_test_and_bad_fit_labels_rejected(self):
        r,a=fixture();r[3]=replace(r[3],seen_in_pilot=True)
        with self.assertRaisesRegex(ValueError,'Previously seen'):self.validate(r,a)
        r,a=fixture();r[0]=replace(r[0],health='unknown')
        with self.assertRaisesRegex(ValueError,'normal-only'):self.validate(r,a)

    def test_quality_and_condition_mismatch_rejected(self):
        r,a=fixture();r[4]=replace(r[4],acquisition_quality='SF')
        with self.assertRaisesRegex(ValueError,'Quality'):self.validate(r,a)
        r,a=fixture()
        with self.assertRaisesRegex(ValueError,'condition mismatch'):
            self.validate(r,a,conditions={'speed_setpoint_rpm':500})

    def test_seen_defect_blocks_novel_defect_claim(self):
        r,a=fixture();old=replace(r[4],record_id='old',files=(replace(r[4].files[0],sha256='f'*64),),
                                  equivalence_group='old',seen_in_pilot=True)
        r.append(old);a['old']='deferred'
        with self.assertRaisesRegex(ValueError,'defect instance already seen'):
            self.validate(r,a,claim='unseen_defect_instance')
        self.validate(r,a)

    def test_shared_motor_blocked_when_claiming_unseen_motor(self):
        r,a=fixture();r=[replace(x,physical_motor_id='one') for x in r]
        with self.assertRaisesRegex(ValueError,'motor crosses'):self.validate(r,a,claim='unseen_physical_motor')

    def test_lock_survives_json_but_detects_mutation(self):
        import json
        r,a=fixture();lock=make_lock(r,a,claim='record_holdout_known_setup',conditions={'speed_setpoint_rpm':1000},protocol={'id':'test'})
        verify_lock(json.loads(json.dumps(lock)),r)
        changed=copy.deepcopy(lock);changed['payload']['assignment']['r0']='test'
        with self.assertRaisesRegex(ValueError,'digest mismatch'):verify_lock(changed,r)
        changed_records=[replace(r[0],session_id='changed'),*r[1:]]
        with self.assertRaisesRegex(ValueError,'catalog changed'):verify_lock(lock,changed_records)

    def test_unresolved_units_are_blocked(self):
        r,a=fixture();r=[replace(x,channels=tuple(replace(c,unit=None) for c in x.channels)) for x in r]
        with self.assertRaisesRegex(ValueError,'units unresolved'):self.validate(r,a)

    def test_shared_component_cannot_cross_roles(self):
        r,a=fixture();r[0]=replace(r[0],shared_defect_group='bearing-1')
        with self.assertRaisesRegex(ValueError,'Shared defect crosses'):self.validate(r,a)

    def test_missing_or_unknown_role_rejected(self):
        r,a=fixture();a.pop('r0')
        with self.assertRaisesRegex(ValueError,'exactly every'):self.validate(r,a)
        r,a=fixture();a['r0']='automatic'
        with self.assertRaisesRegex(ValueError,'Unknown role'):self.validate(r,a)

if __name__=='__main__':unittest.main()

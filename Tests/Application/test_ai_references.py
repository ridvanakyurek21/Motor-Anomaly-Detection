"""Synthetic lifecycle fixtures only: these hashes do not represent real health evidence."""
from dataclasses import replace
import unittest
from App.AI.references import Binding,ConditionCell,ReferencePolicy,SessionEvidence,ValidationEvidence,InstallationReference

H='a'*64
NOW='2026-10-19T07:00:00Z'

def binding():return Binding('fixture-install','fixture-motor','DC','mount1','config1','cal1',H,'gearbox_output','features1')

def draft():return InstallationReference('fixture-ref',binding(),[ConditionCell('low',90,110,1,'no_load')],ReferencePolicy('fixture-policy',1,600,.95,0))

def session(role,index,ref):
    return SessionEvidence('s'+str(index),'e'+str(index),str(index)*64,ref.binding.fingerprint,role,'low','healthy',H,H,True)

def pending():
    r=draft();r.begin(at=NOW);r.add_session(session('reference',1,r));r.add_session(session('calibration',2,r));r.freeze('b'*64,at=NOW)
    r.add_session(session('validation',3,r));return r

def result(r,**kw):
    return ValidationEvidence(r.candidate_sha256,r.policy.fingerprint,('s3',),'low',kw.get('observed_s',600),kw.get('decided_s',600),kw.get('false_alarm_events',0),H)

def active():
    r=pending();r.add_validation(result(r));r.activate(at=NOW);return r


class ReferenceTests(unittest.TestCase):
    def test_missing_identity_or_calibration_rejected(self):
        with self.assertRaises(ValueError):replace(binding(),motor_id='unknown')
        with self.assertRaises(ValueError):replace(binding(),calibration_evidence_sha256='')

    def test_no_activation_without_independent_validation(self):
        r=draft()
        with self.assertRaises(ValueError):r.activate(at=NOW)
        r.begin(at=NOW);r.add_session(session('reference',1,r))
        with self.assertRaises(ValueError):r.freeze('b'*64,at=NOW)
        r.add_session(session('calibration',2,r));r.freeze('b'*64,at=NOW)
        with self.assertRaises(ValueError):r.activate(at=NOW)

    def test_same_session_different_role_rejected(self):
        r=draft();r.begin(at=NOW);s=session('reference',1,r);r.add_session(s)
        with self.assertRaises(ValueError):r.add_session(replace(s,role='calibration',segment_sha256='c'*64,equivalence_group='new'))

    def test_renamed_segment_rejected(self):
        r=draft();r.begin(at=NOW);s=session('reference',1,r);r.add_session(s)
        with self.assertRaises(ValueError):r.add_session(replace(s,session_id='other',role='calibration'))

    def test_unknown_health_and_bad_quality_rejected(self):
        r=draft();r.begin(at=NOW)
        for s in [replace(session('reference',1,r),health='unknown'),replace(session('reference',1,r),quality_approved=False)]:
            with self.assertRaises(ValueError):r.add_session(s)

    def test_boolean_string_is_not_quality_approval(self):
        with self.assertRaises(ValueError):replace(session('reference',1,draft()),quality_approved='false')

    def test_sessions_from_other_binding_rejected(self):
        r=draft();r.begin(at=NOW)
        with self.assertRaises(ValueError):r.add_session(replace(session('reference',1,r),binding_sha256='c'*64))

    def test_model_freeze_prevents_new_fit_sessions(self):
        r=pending()
        with self.assertRaises(ValueError):r.add_session(session('reference',4,r))
        with self.assertRaises(ValueError):r.freeze('c'*64,at=NOW)

    def test_validation_bound_to_candidate_and_policy(self):
        r=pending()
        with self.assertRaises(ValueError):r.add_validation(replace(result(r),candidate_sha256='c'*64))
        with self.assertRaises(ValueError):r.add_validation(replace(result(r),policy_sha256='c'*64))

    def test_failed_metrics_keep_pending(self):
        for kw in [dict(observed_s=500,decided_s=500),dict(decided_s=500),dict(false_alarm_events=1)]:
            r=pending();r.add_validation(result(r,**kw))
            with self.assertRaises(ValueError):r.activate(at=NOW)
            self.assertEqual(r.state,'validation_pending')

    def test_failed_result_cannot_be_overwritten(self):
        r=pending();r.add_validation(result(r,false_alarm_events=1))
        with self.assertRaises(ValueError):r.add_validation(result(r))

    def test_change_of_mount_makes_reference_stale(self):
        r=active();r.invalidate(replace(binding(),mounting_revision='mount2'),reason='sensor moved',at=NOW)
        self.assertEqual(r.state,'stale')
        with self.assertRaises(ValueError):r.activate(at=NOW)

    def test_applicability_checks_binding_conditions_quality_freshness(self):
        r=active();kw=dict(rpm=100,direction=1,load_state='no_load',regime='steady',quality_ok=True,fresh=True)
        self.assertEqual(r.applicability(binding(),'b'*64,**kw),'reference_applicable_not_product_approval')
        for change,expected in [(dict(rpm=200),'unsupported_condition'),(dict(direction=-1),'unsupported_condition'),
                                (dict(quality_ok=False),'measurement_unreliable'),(dict(fresh=False),'stale_measurement')]:
            self.assertEqual(r.applicability(binding(),'b'*64,**{**kw,**change}),expected)
        self.assertEqual(r.applicability(binding(),'c'*64,**kw),'model_mismatch')
        self.assertEqual(r.applicability(replace(binding(),motor_id='other'),'b'*64,**kw),'binding_mismatch')
        self.assertFalse(r.snapshot()['product_release_approved'])

    def test_no_automatic_resume_after_suspend_or_retire(self):
        r=active();r.suspend(reason='drift investigation',at=NOW)
        with self.assertRaises(ValueError):r.activate(at=NOW)
        r.retire(reason='new reference',at=NOW)
        with self.assertRaises(ValueError):r.begin(at=NOW)

    def test_ambiguous_cells_and_incomplete_policy_rejected(self):
        with self.assertRaises(ValueError):InstallationReference('x',binding(),[ConditionCell('a',90,110,1,'n'),ConditionCell('b',100,120,1,'n')],draft().policy)
        with self.assertRaises(ValueError):ReferencePolicy('x',0,600,.95,0)
        with self.assertRaises(ValueError):ConditionCell('x',90,float('nan'),1,'n')

if __name__=='__main__':unittest.main()

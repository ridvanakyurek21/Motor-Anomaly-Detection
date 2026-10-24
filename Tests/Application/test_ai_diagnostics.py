import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from App.AI.exposure_gate import validate_fresh_test,load_exposures
from App.AI.schema_v2 import SampleV2
from App.AI.tools.diagnose_healthy_v1 import PGSpeed,long_span_rpm


def record(rid='new',digest='b'*64,group='new'):
    return SimpleNamespace(record_id=rid,equivalence_group=group,files=[SimpleNamespace(sha256=digest)],
                           source='source',shared_defect_group='bearing',seen_in_pilot=False)


def exposures():
    return [dict(experiment_id='old',record=dict(record_id='old',equivalence_group='old',
            files=[{'sha256':'a'*64}],source='source',shared_defect_group='bearing'))]


class ExposureTests(unittest.TestCase):
    def test_renamed_file_is_still_seen_by_hash(self):
        r=record(digest='a'*64)
        with self.assertRaisesRegex(ValueError,'evaluated_file_hash'):
            validate_fresh_test([r],{'new':'test'},exposures(),claim='record_holdout_known_setup')

    def test_equivalent_other_format_is_blocked(self):
        r=record(group='old')
        with self.assertRaisesRegex(ValueError,'evaluated_equivalence_group'):
            validate_fresh_test([r],{'new':'test'},exposures(),claim='record_holdout_known_setup')

    def test_record_id_is_blocked_even_if_content_changed(self):
        r=record(rid='old')
        with self.assertRaisesRegex(ValueError,'evaluated_record_id'):
            validate_fresh_test([r],{'old':'test'},exposures(),claim='record_holdout_known_setup')

    def test_known_defect_is_not_new_defect(self):
        r=record()
        validate_fresh_test([r],{'new':'test'},exposures(),claim='record_holdout_known_setup')
        with self.assertRaisesRegex(ValueError,'evaluated_defect_instance'):
            validate_fresh_test([r],{'new':'test'},exposures(),claim='unseen_defect_instance')

    def test_missing_ledger_fails_closed(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(FileNotFoundError):load_exposures(Path(d))


class SpeedTests(unittest.TestCase):
    def test_long_span_uses_intervals_not_edge_count(self):
        samples=[]
        for i in range(4000):
            v=(0.,)*9+(float(i%10<5),)
            samples.append(SampleV2(i,i*1000,i,v,v,((),)*10))
        self.assertEqual(long_span_rpm(samples),1000.)

    def test_six_pulse_intervals_give_one_revolution_and_gap_resets(self):
        pg=PGSpeed();out=[]
        for i in range(160):
            v=(0.,)*9+(float(i%10<5),)
            s=SampleV2(i,i*1000,i,v,v,((),)*10,('gap',) if i==75 else ())
            rpm=pg.push(s)
            if rpm is not None:out.append((i,rpm))
        self.assertEqual(out[0],(70,1000.))
        self.assertEqual(next(i for i,r in out if i>75),140)
        self.assertTrue(all(r==1000 for i,r in out))

if __name__=='__main__':unittest.main()

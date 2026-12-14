import unittest
from pathlib import Path
from unittest.mock import patch
from App.AI import live_recording as R

class RecordingReferenceTests(unittest.TestCase):
    def test_metadata_database_is_used(self):
        self.assertEqual(R.source_database({'args':{'db':'record.sqlite'}},'bench.sqlite'),Path('record.sqlite'))
    def test_explicit_override_has_priority(self):
        self.assertEqual(R.source_database({'args':{'db':'record.sqlite'}},'bench.sqlite','override.sqlite'),Path('override.sqlite'))
    def test_legacy_database_fallback(self):
        self.assertEqual(R.source_database({},'bench.sqlite'),Path('bench.sqlite'))
    def test_final_calibration_never_used_before_recorded_training(self):
        self.assertIsNone(R.initial_state({'commissioning':{'future':True}},[(40,0,30,False),(40,30,60,True)]))
    def test_missing_past_calibration_is_not_guessed(self):
        with self.assertRaises(ValueError):R.initial_state({},[(40,0,30,True)])
    def test_saved_past_reference_is_validated_and_loaded(self):
        state={'past':True}
        with patch.object(R.calibration_store,'validate',return_value={'state':state}) as validate:
            self.assertIs(R.initial_state({'commissioning':state},[(40,0,30,True)]),state)
            validate.assert_called_once_with({'state':state})

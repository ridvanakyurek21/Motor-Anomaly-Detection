import json
from contextlib import closing
import sqlite3
import struct
import tempfile
import unittest
from pathlib import Path
from dataclasses import replace
from App.PC.gateway import Store
from App.AI.acquisition_model import Closure
from App.AI.closure_codec import encode_closure
from App.AI.closure_store import ClosureStore, verify_range


class ClosureStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name)
        self.store = Store(str(self.path/'measurements.sqlite'), 'd', 'i', 'm', 'p')
        for record in range(1, 4):
            self.store.commit_sample(b'\x01\x82\x01\x00' + struct.pack('<IIQIiiii', 1, record, record*10000, record, 0, 1, 2, 3))
        self.c = Closure(1, 1, 1, 0, 3, 3, 1, 3)

    def tearDown(self):
        self.store.db.close()
        self.tmp.cleanup()

    def check(self, c=None, device='d'):
        return verify_range(self.store.db, device, c or self.c)

    def test_restart_duplicate_and_conflict(self):
        p = self.path/'ledger.sqlite'
        b = encode_closure('d', self.c)
        ledger = ClosureStore(p)
        self.assertFalse(ledger.accept(b, expected_device='d', expected_boot=1)['duplicate'])
        ledger.close()
        ledger = ClosureStore(p)
        try:
            spaced = json.dumps(json.loads(b), indent=2).encode()
            self.assertTrue(ledger.accept(spaced, expected_device='d', expected_boot=1)['duplicate'])
            changed = replace(self.c, config_revision=2)
            with self.assertRaises(ValueError):
                ledger.accept(encode_closure('d', changed), expected_device='d', expected_boot=1)
            self.assertEqual(ledger.get('d', 1, 1), self.c)
        finally:
            ledger.close()

    def test_complete_and_read_only_connection(self):
        with closing(sqlite3.connect((self.path/'measurements.sqlite').as_uri()+'?mode=ro', uri=True)) as db:
            result = verify_range(db, 'd', self.c)
        self.assertEqual(result['status'], 'STORED_RANGE_CONSISTENT_ONLY')
        self.assertEqual(result['stored_count'], 3)
        self.assertFalse(result['drain_proven'])
        self.assertFalse(result['training_reference_eligible'])

    def test_missing_record_despite_commit(self):
        with self.store.db:
            self.store.db.execute('DELETE FROM samples WHERE record=2')
        r = self.check()
        self.assertIn('noncontiguous_record_keys', r['errors'])
        self.assertIn('record_count_mismatch', r['errors'])
        self.assertIsNone(r['raw_sha256'])

    def test_wrong_device_or_boot(self):
        self.assertEqual(self.check(device='other')['status'], 'BLOCKED')
        self.assertEqual(self.check(replace(self.c, boot=2))['status'], 'BLOCKED')

    def test_commit_behind(self):
        with self.store.db:
            self.store.db.execute('UPDATE streams SET committed=2')
        self.assertIn('commit_does_not_cover_interval', self.check()['errors'])

    def test_raw_column_mismatch(self):
        with self.store.db:
            self.store.db.execute('UPDATE samples SET v0=99 WHERE record=2')
        self.assertIn('raw_columns_mismatch', self.check()['errors'])

    def test_invalid_raw(self):
        with self.store.db:
            self.store.db.execute("UPDATE samples SET raw=X'00' WHERE record=2")
        self.assertIn('invalid_raw_payload', self.check()['errors'])

    def test_empty_and_subset_do_not_include_other_acquisitions(self):
        empty = Closure(1, 2, 1, 3, 3, 0, None, None)
        self.assertEqual(self.check(empty)['stored_count'], 0)
        self.assertEqual(self.check(empty)['errors'], [])
        subset = Closure(1, 2, 1, 1, 2, 1, 2, 2)
        self.assertEqual(self.check(subset)['stored_count'], 1)
        self.assertEqual(self.check(subset)['errors'], [])

    def test_pending_transaction_not_rolled_back(self):
        self.store.db.execute('UPDATE samples SET v0=88 WHERE record=1')
        with self.assertRaises(ValueError):
            self.check()
        self.assertTrue(self.store.db.in_transaction)
        self.store.db.rollback()

    def test_second_connection_observes_first_and_rejects_conflict(self):
        a = ClosureStore(self.path/'ledger.sqlite')
        b = ClosureStore(self.path/'ledger.sqlite')
        try:
            a.accept(encode_closure('d', self.c), expected_device='d', expected_boot=1)
            with self.assertRaises(ValueError):
                b.accept(encode_closure('d', replace(self.c, config_revision=2)), expected_device='d', expected_boot=1)
            self.assertEqual(b.get('d', 1, 1), self.c)
        finally:
            a.close()
            b.close()

if __name__ == '__main__':
    unittest.main()

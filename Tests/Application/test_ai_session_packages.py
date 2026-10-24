import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from App.AI.session_packages import digest, snapshot, readonly, segment, validate_ranges, verify_evidence, verify_package
from App.AI.tools.prepare_local_sessions import prepare


class SessionPackageTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.src=self.root/'source.sqlite'
        self.db=sqlite3.connect(self.src)
        self.addCleanup(self.db.close)
        self.db.execute('PRAGMA journal_mode=WAL')
        self.db.execute('CREATE TABLE samples(device TEXT,boot INTEGER,record INTEGER,installation TEXT,sensor INTEGER,flags INTEGER,timestamp_us INTEGER,sensor_sequence INTEGER,status INTEGER,v0 INTEGER,v1 INTEGER,v2 INTEGER,raw BLOB,received_utc_ns INTEGER,PRIMARY KEY(device,boot,record))')
        self.db.executemany('INSERT INTO samples VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)', [('d',1,n,'i',1,0,n*10000,n,0,1,2,3,b'raw',n) for n in (1,2,4)])
        self.db.commit()
        self.item=dict(session_id='s',device='d',boot=1,installation='i',first_record=1,last_record=4,role='unassigned')

    def test_backup_includes_committed_wal_and_preserves_source(self):
        before=digest(self.src)
        target=self.root/'copy.sqlite'
        snapshot(self.src,target)
        with sqlite3.connect(target) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM samples').fetchone()[0],3)
        self.assertEqual(before,digest(self.src))
        with self.assertRaises(FileExistsError): snapshot(self.src,target)

    def test_uncommitted_rows_excluded(self):
        self.db.execute('DELETE FROM samples WHERE record=2')
        target=self.root/'copy.sqlite'
        snapshot(self.src,target)
        with sqlite3.connect(target) as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM samples').fetchone()[0],3)
        self.db.rollback()

    def test_overlap_rename_and_cross_role_rejected(self):
        other=dict(self.item,session_id='renamed',installation='fake',role='validation',first_record=4,last_record=6)
        with self.assertRaises(ValueError): validate_ranges([self.item,other])
        other.update(first_record=5)
        validate_ranges([self.item,other])
        with self.assertRaises(ValueError): validate_ranges([dict(self.item,boot=True)])

    def test_hash_covers_payload_and_reports_gap(self):
        a=segment(self.db,self.item)
        self.assertEqual(a['missing_record_keys'],1)
        self.assertFalse(a['quality_approved'])
        self.db.execute("UPDATE samples SET raw=X'00' WHERE record=2")
        self.assertNotEqual(a['segment_sha256'],segment(self.db,self.item)['segment_sha256'])

    def test_missing_endpoint_and_wrong_installation(self):
        with self.assertRaises(ValueError): segment(self.db,dict(self.item,last_record=5))
        with self.assertRaises(ValueError): segment(self.db,dict(self.item,installation='other'))

    def test_evidence_tamper_and_missing(self):
        evidence=self.root/'health.json'; evidence.write_text('{"claim":"healthy"}')
        refs={'health':{'path':'health.json','sha256':digest(evidence)}}
        result=verify_evidence(self.root,refs)
        self.assertEqual(result['quality'],'missing')
        self.assertEqual(result['health'],'content_verified_claim_not_validated')
        evidence.write_text('changed')
        with self.assertRaises(ValueError):verify_evidence(self.root,refs)

    def test_evidence_escape(self):
        for path in ('../outside','/tmp/outside'):
            with self.assertRaises(ValueError):verify_evidence(self.root,{'health':dict(path=path,sha256='a'*64)})
        (self.root/'link').symlink_to('/etc/hosts')
        with self.assertRaises(ValueError):verify_evidence(self.root,{'health':dict(path='link',sha256='a'*64)})

    def test_real_pipeline_remains_unapproved_and_detects_tampering(self):
        out=self.root/'package'
        result=prepare(self.src,out)
        self.assertFalse(result['active_reference_created'])
        self.assertFalse(result['sessions'][0]['reference_eligible'])
        manifest=json.loads((out/'manifest.json').read_text())
        self.assertEqual(manifest['sessions'][0]['health'],'unknown')
        manifest['sessions'][0]['measurement_summary']['samples']=99
        (out/'manifest.json').write_text(json.dumps(manifest))
        with self.assertRaises(ValueError): verify_package(out)
        with self.assertRaises(FileExistsError): prepare(self.src,out)

    def test_snapshot_tamper(self):
        out=self.root/'package'; prepare(self.src,out)
        with sqlite3.connect(out/'measurements.sqlite') as db:
            db.execute('UPDATE samples SET v0=999')
        with self.assertRaises(ValueError):verify_package(out)

if __name__=='__main__':unittest.main()

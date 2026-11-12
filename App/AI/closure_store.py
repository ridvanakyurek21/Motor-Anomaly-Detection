"""Offline closure ledger and snapshot range check; no acquisition approval."""
import hashlib
import sqlite3
import struct
from .closure_codec import decode_closure, encode_closure


class ClosureStore:
    """Separate SQLite file; never adds tables to the measurement database."""
    def __init__(self, path):
        self.db = sqlite3.connect(path)
        self.db.execute('PRAGMA synchronous=FULL')
        self.db.execute('CREATE TABLE IF NOT EXISTS closures ('
                        'device TEXT NOT NULL, boot INTEGER NOT NULL, acquisition INTEGER NOT NULL,'
                        'payload BLOB NOT NULL, PRIMARY KEY(device,boot,acquisition))')
        self.db.commit()

    def close(self):
        self.db.close()

    def accept(self, payload, *, expected_device, expected_boot):
        c = decode_closure(payload, expected_device=expected_device, expected_boot=expected_boot)
        canonical = encode_closure(expected_device, c)
        key = (expected_device, c.boot, c.acquisition_id)
        # Serialize read/compare/insert across independent ledger connections.
        self.db.execute('BEGIN IMMEDIATE')
        try:
            row = self.db.execute('SELECT payload FROM closures WHERE device=? AND boot=? AND acquisition=?', key).fetchone()
            if row is not None and bytes(row[0]) != canonical:
                raise ValueError('Sealed acquisition changed')
            if row is None:
                self.db.execute('INSERT INTO closures VALUES(?,?,?,?)', (*key, canonical))
            self.db.commit()
        except BaseException:
            self.db.rollback()
            raise
        return dict(duplicate=row is not None, training_reference_eligible=False)

    def get(self, device, boot, acquisition):
        row = self.db.execute('SELECT payload FROM closures WHERE device=? AND boot=? AND acquisition=?',
                              (device, boot, acquisition)).fetchone()
        if row is None:
            raise KeyError((device, boot, acquisition))
        c = decode_closure(bytes(row[0]), expected_device=device, expected_boot=boot)
        if c.acquisition_id != acquisition:
            raise ValueError('Ledger identity mismatch')
        return c


def verify_range(db, device, closure):
    """Read-only queries in one transaction; caller supplies stable trusted snapshot.

    A stored declaration is not evidence that firmware actually sealed acquisition.
    Payload equality checks storage consistency, not calibration or sampling quality.
    """
    encode_closure(device, closure)  # validate direct callers too
    if db.in_transaction:
        raise ValueError('Dedicated snapshot connection required')
    c = closure
    errors = set()
    count = 0
    expected = c.start_cursor + 1
    digest = hashlib.sha256()
    db.execute('BEGIN')
    try:
        committed = db.execute('SELECT committed FROM streams WHERE device=? AND boot=?', (device, c.boot)).fetchone()
        if committed is None or type(committed[0]) is not int or committed[0] < c.end_cursor:
            errors.add('commit_does_not_cover_interval')
        rows = db.execute('SELECT record,sensor,flags,timestamp_us,sensor_sequence,status,v0,v1,v2,raw '
                          'FROM samples WHERE device=? AND boot=? AND record>? AND record<=? ORDER BY record',
                          (device, c.boot, c.start_cursor, c.end_cursor))
        for record, sensor, flags, stamp, sequence, status, v0, v1, v2, raw in rows:
            count += 1
            if type(record) is not int or record != expected:
                errors.add('noncontiguous_record_keys')
            expected = record + 1
            if not isinstance(raw, bytes) or len(raw) != 40 or raw[:2] != b'\x01\x82' or raw[2] not in range(1, 6):
                errors.add('invalid_raw_payload')
                continue
            values = struct.unpack_from('<IIQIiiii', raw, 4)
            if values != (c.boot, record, stamp, sequence, status, v0, v1, v2) or (raw[2], raw[3]) != (sensor, flags):
                errors.add('raw_columns_mismatch')
            digest.update(raw)
        if count != c.count:
            errors.add('record_count_mismatch')
        if count and expected != c.end_cursor + 1:
            errors.add('end_record_mismatch')
    finally:
        db.rollback()  # End only our read transaction, including error paths.
    return dict(status='BLOCKED' if errors else 'STORED_RANGE_CONSISTENT_ONLY',
                errors=sorted(errors), stored_count=count, expected_count=c.count,
                committed_record=committed[0] if committed else None,
                raw_sha256=digest.hexdigest() if not errors else None,
                drain_proven=False, training_reference_eligible=False)

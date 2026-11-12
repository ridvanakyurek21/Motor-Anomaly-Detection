"""Read-only local measurement packaging. Integrity is not health approval."""
import hashlib
import json
import sqlite3
from contextlib import closing
from pathlib import Path

COLUMNS = ('device','boot','record','installation','sensor','flags','timestamp_us',
           'sensor_sequence','status','v0','v1','v2','raw','received_utc_ns')


def digest(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda: f.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()


def readonly(path):
    db = sqlite3.connect(Path(path).resolve().as_uri() + '?mode=ro', uri=True)
    db.execute('PRAGMA query_only=ON')
    return db


def snapshot(source, target):
    """SQLite backup includes committed WAL. Never overwrite an existing artifact."""
    source, target = Path(source).resolve(), Path(target).resolve()
    if source == target:
        raise ValueError('Source and snapshot must differ')
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open('xb'):
        pass
    try:
        with closing(readonly(source)) as src, closing(sqlite3.connect(target)) as dst:
            src.backup(dst, pages=512)
            if dst.execute('PRAGMA integrity_check').fetchall() != [('ok',)]:
                raise ValueError('Snapshot integrity failure')
        return digest(target)
    except BaseException:
        target.unlink(missing_ok=True)
        raise


def validate_ranges(items):
    """All declared intervals, including deferred ones, must be distinct."""
    ids = set()
    for i, a in enumerate(items):
        if not isinstance(a['session_id'], str) or not a['session_id'] or a['session_id'] in ids:
            raise ValueError('Unique session IDs required')
        ids.add(a['session_id'])
        if not isinstance(a['device'], str) or not a['device'] or not isinstance(a['installation'], str) or not a['installation']:
            raise ValueError('Device and installation required')
        if any(type(a[k]) is not int or a[k] < 0 for k in ('boot','first_record','last_record')):
            raise ValueError('Nonnegative integer keys required')
        if a['last_record'] < a['first_record']:
            raise ValueError('Reversed interval')
        if a['role'] not in ('unassigned','reference','calibration','validation','deferred'):
            raise ValueError('Invalid role')
        for b in items[:i]:
            if (a['device'], a['boot']) == (b['device'], b['boot']) and max(a['first_record'], b['first_record']) <= min(a['last_record'], b['last_record']):
                raise ValueError('Overlapping measurements, even under renamed installation/session')


def segment(db, item):
    """Hash every stored field in key order; report gaps without inventing rows."""
    h = hashlib.sha256(canonical({'schema':'sqlite-sample-segment-v1','columns':COLUMNS}) + b'\n')
    count = 0
    first = last = None
    sensors = {}
    query = 'SELECT ' + ','.join(COLUMNS) + ' FROM samples WHERE device=? AND boot=? AND record BETWEEN ? AND ? ORDER BY record'
    for row in db.execute(query, (item['device'], item['boot'], item['first_record'], item['last_record'])):
        if row[3] != item['installation']:
            raise ValueError('Interval contains another installation')
        values = list(row)
        values[12] = {'hex': bytes(row[12]).hex()}
        h.update(canonical(values) + b'\n')
        count += 1
        if first is None:
            first = row[2]
        last = row[2]
        sensor = sensors.setdefault(str(row[4]), {'samples':0, 'status_nonzero':0})
        sensor['samples'] += 1
        sensor['status_nonzero'] += int(row[8] != 0)
    if first != item['first_record'] or last != item['last_record']:
        raise ValueError('Empty interval or missing interval endpoint')
    return dict(segment_sha256=h.hexdigest(), samples=count,
                missing_record_keys=item['last_record']-item['first_record']+1-count,
                sensors=sensors, quality_approved=False)


def verify_evidence(root, refs):
    """Content/path verification only; does not certify the author's statements."""
    root = Path(root).resolve()
    result = {}
    for kind in ('health','calibration','quality','acquisition'):
        ref = refs.get(kind)
        if ref is None:
            result[kind] = 'missing'
            continue
        path = Path(ref['path'])
        if path.is_absolute() or '..' in path.parts:
            raise ValueError('Evidence path must remain inside package')
        path = (root / path).resolve()
        if not path.is_relative_to(root) or not path.is_file():
            raise ValueError('Evidence file missing or outside package')
        if digest(path) != ref['sha256']:
            raise ValueError('Evidence content hash mismatch')
        result[kind] = 'content_verified_claim_not_validated'
    return result


def verify_package(root):
    root = Path(root)
    manifest = json.loads((root / 'manifest.json').read_text())
    if manifest['schema'] != 'local-session-package-v1':
        raise ValueError('Unsupported schema')
    snap = root / 'measurements.sqlite'
    if digest(snap) != manifest['snapshot_sha256']:
        raise ValueError('Snapshot changed')
    validate_ranges(manifest['sessions'])
    reports = []
    with closing(readonly(snap)) as db:
        db.execute('BEGIN')
        for item in manifest['sessions']:
            actual = segment(db, item)
            if actual != item['measurement_summary']:
                raise ValueError('Measurement summary changed')
            evidence = verify_evidence(root, item['evidence'])
            reports.append(dict(session_id=item['session_id'], integrity_verified=True, evidence=evidence,
                                reference_eligible=False, reason='Preparation only: physical identity, independent acquisition, health and quality require audited approval'))
    return dict(sessions=reports, product_release_approved=False, active_reference_created=False)

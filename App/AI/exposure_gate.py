"""Fresh-test gate for NEW experiments; frozen historical runners stay unchanged."""
import json
from pathlib import Path
from .splits_v2 import canonical_hash,make_lock


def load_exposures(root):
    root=Path(root)
    entries=json.loads((root/'App/AI/work/test_exposure.json').read_text())
    exposed=[]
    for entry in entries:
        name=entry['experiment_id']
        if not name or any(c not in 'abcdefghijklmnopqrstuvwxyz0123456789-_' for c in name):
            raise ValueError('Invalid experiment ID')
        lock=json.loads((root/'App/AI/work/splits'/name/'split_lock.json').read_text())
        if canonical_hash(lock['payload'])!=lock['sha256'] or lock['sha256']!=entry['split_sha256']:
            raise ValueError('Historical split evidence mismatch')
        access=json.loads((root/'App/AI/experiments'/name/'test_access.json').read_text())
        if access['model_sha256']!=entry['model_sha256'] or access['split_sha256']!=entry['split_sha256']:
            raise ValueError('Historical test access mismatch')
        by_id={r['record_id']:r for r in lock['payload']['active_records']}
        for rid in entry['evaluated_test_record_ids']:
            if rid not in by_id or lock['payload']['assignment'][rid]!='test':
                raise ValueError('Exposure not backed by test snapshot')
            exposed.append(dict(experiment_id=name,record=by_id[rid]))
    return exposed


def validate_fresh_test(records,assignment,exposures,*,claim):
    ids=set();equivalent=set();hashes=set();defects=set()
    for entry in exposures:
        r=entry['record'];ids.add(r['record_id']);equivalent.add(r['equivalence_group'])
        hashes.update(f['sha256'] for f in r['files'])
        if r.get('shared_defect_group'):defects.add((r['source'],r['shared_defect_group']))
    rejected=[]
    for r in records:
        if assignment.get(r.record_id)!='test':continue
        reasons=[]
        if r.record_id in ids:reasons.append('evaluated_record_id')
        if r.equivalence_group in equivalent:reasons.append('evaluated_equivalence_group')
        if any(f.sha256 in hashes for f in r.files):reasons.append('evaluated_file_hash')
        if r.seen_in_pilot:reasons.append('seen_in_pilot')
        if claim=='unseen_defect_instance' and (r.source,r.shared_defect_group) in defects:
            reasons.append('evaluated_defect_instance')
        if reasons:rejected.append(dict(record_id=r.record_id,reasons=reasons))
    if rejected:raise ValueError('Fresh test rejected: '+json.dumps(rejected,sort_keys=True))
    return dict(exposure_snapshot_sha256=canonical_hash(exposures),fresh_test_passed=True)


def make_new_lock(root,records,assignment,*,claim,conditions,protocol):
    """Mandatory entry point for future experiments; missing ledger fails closed."""
    exposures=load_exposures(root)
    fresh=validate_fresh_test(records,assignment,exposures,claim=claim)
    lock=make_lock(records,assignment,claim=claim,conditions=conditions,protocol=protocol)
    lock['payload']['exposure_gate']=fresh
    lock['sha256']=canonical_hash(lock['payload'])
    return lock

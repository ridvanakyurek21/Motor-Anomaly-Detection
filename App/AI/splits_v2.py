"""Claim-aware whole-record split gates. No automatic window splitting."""
import hashlib
import json
from collections import Counter

ROLES={'train','development','calibration','test','deferred'}
CLAIMS={'record_holdout_known_setup','unseen_physical_motor','unseen_defect_instance'}
ACTIVE=ROLES-{'deferred'}


def canonical_hash(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=False,
                                     allow_nan=False).encode()).hexdigest()


def validate_assignment(records, assignment, *, claim, conditions=None):
    if claim not in CLAIMS:raise ValueError('Unsupported claim')
    by_id={r.record_id:r for r in records}
    if len(by_id)!=len(records):raise ValueError('Duplicate record identity')
    if set(assignment)!=set(by_id):raise ValueError('Assignment must cover exactly every record')
    if set(assignment.values())-ROLES:raise ValueError('Unknown role')
    active=[r for r in records if assignment[r.record_id] in ACTIVE]
    counts=Counter(assignment[r.record_id] for r in active)
    if any(counts[role]==0 for role in ('train','development','calibration','test')):
        raise ValueError('All four experimental roles required')
    if len({(r.source,r.source_version) for r in active})!=1:
        raise ValueError('This protocol requires a single pinned source version')
    if any(c.unit is None for r in active for c in r.channels):
        raise ValueError('Physical units unresolved in this protocol')
    signatures={canonical_hash([vars(c) for c in r.channels]) for r in active}
    if len(signatures)!=1:raise ValueError('Channel semantics differ across roles')
    if len({(r.motor_family,r.time_origin,r.nominal_grid_hz) for r in active})!=1:
        raise ValueError('Acquisition semantics differ across roles')
    # Equivalence and hashes include deferred records: known aliases cannot escape
    # checking by leaving one copy deferred and treating the other as a fresh test.
    groups={}
    for r in records:
        keys=[('equivalence',r.equivalence_group)]+[('sha256',f.sha256) for f in r.files]
        for key in keys:groups.setdefault(key,[]).append(r)
    for members in groups.values():
        member_roles={assignment[r.record_id] for r in members}
        if len(member_roles)>1 and member_roles & ACTIVE:raise ValueError('Equivalent content crosses roles')
        if 'test' in member_roles and any(r.seen_in_pilot for r in members):
            raise ValueError('Previously seen pilot content cannot be a fresh test')
    defects={};assets={}
    for r in active:
        role=assignment[r.record_id]
        if r.health=='not_applicable' or r.acquisition_quality in {'SF','ENV','source_background'}:
            raise ValueError('Quality/background cohort cannot enter this clean baseline')
        if role in {'train','development','calibration'} and r.health!='healthy':
            raise ValueError('This normal-only protocol requires healthy fitting/development/calibration')
        if role=='test' and r.health not in {'healthy','anomalous'}:
            raise ValueError('Test health annotation required')
        if conditions is not None and any(r.conditions.get(k)!=v for k,v in conditions.items()):
            raise ValueError('Operating condition mismatch')
        if r.shared_defect_group:defects.setdefault((r.source,r.shared_defect_group),set()).add(role)
        if r.physical_motor_id:assets.setdefault((r.source,r.physical_motor_id),set()).add(role)
        if claim=='unseen_physical_motor' and not r.physical_motor_id:
            raise ValueError('Physical motor identity is unknown')
        if claim=='unseen_defect_instance' and r.health=='anomalous' and not r.shared_defect_group:
            raise ValueError('Defect identity is unknown')
    if any(len(v)>1 for v in defects.values()):raise ValueError('Shared defect crosses active roles')
    if claim=='unseen_physical_motor' and any(len(v)>1 for v in assets.values()):
        raise ValueError('Physical motor crosses roles')
    if claim=='unseen_defect_instance':
        seen_defects={(r.source,r.shared_defect_group) for r in records if r.seen_in_pilot and r.shared_defect_group}
        if any((r.source,r.shared_defect_group) in seen_defects for r in active if assignment[r.record_id]=='test'):
            raise ValueError('Test defect instance already seen in pilot')
    if not any(r.health=='healthy' and assignment[r.record_id]=='test' for r in active):
        raise ValueError('Healthy test exposure required')
    return dict(claim=claim,role_counts=dict(counts),deferred_count=len(records)-len(active),
                physical_motor_generalization_allowed=claim=='unseen_physical_motor',
                novel_defect_generalization_allowed=claim=='unseen_defect_instance',
                limitation='Whole-file split only; unverified sessions/assets are not independent experimental units')


def make_lock(records,assignment,*,claim,conditions,protocol):
    validation=validate_assignment(records,assignment,claim=claim,conditions=conditions)
    payload=dict(lock_schema=1,claim=claim,conditions=conditions,protocol=protocol,
                 assignment=assignment,record_catalog_sha256=canonical_hash([r.dictionary() for r in records]),
                 active_records=[r.dictionary() for r in records if assignment[r.record_id] in ACTIVE],
                 validation=validation)
    return dict(payload=payload,sha256=canonical_hash(payload))


def verify_lock(lock,records):
    p=lock['payload']
    if canonical_hash(p)!=lock['sha256']:raise ValueError('Lock digest mismatch')
    if canonical_hash([r.dictionary() for r in records])!=p['record_catalog_sha256']:
        raise ValueError('Record catalog changed')
    result=validate_assignment(records,p['assignment'],claim=p['claim'],conditions=p['conditions'])
    if result!=p['validation']:raise ValueError('Validation evidence changed')
    expected=[r.dictionary() for r in records if p['assignment'][r.record_id] in ACTIVE]
    if canonical_hash(expected)!=canonical_hash(p['active_records']):raise ValueError('Active record snapshot mismatch')
    return result

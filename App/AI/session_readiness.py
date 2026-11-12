"""Offline evidence checklist, not model release or a live collection command."""
import json
from pathlib import Path
from .references import Binding,require_hash
from .session_packages import digest

REQUIRED=('configuration_before','configuration_after','descriptors','boundaries','commit','diagnostics','health','calibration','timing')


def check_readiness(root,manifest):
    root=Path(root).resolve(); blockers=[];verified=[]
    def block(code):blockers.append(code)
    if manifest.get('schema')!='session-readiness-v1':block('schema_missing_or_wrong')
    scope=manifest.get('scope')
    scope_ok=(isinstance(scope,dict) and all(isinstance(scope.get(k),str) and scope[k].strip() for k in ('device','installation','session_id'))
        and all(type(scope.get(k)) is int and scope[k]>=0 for k in ('boot','first_record','last_record'))
        and scope.get('first_record',0)<=scope.get('last_record',-1))
    if not scope_ok:block('measurement_scope_missing_or_invalid')
    binding=None
    try:
        binding=Binding(**manifest['binding'])
        if scope_ok and binding.installation_id!=scope['installation']:block('binding_installation_mismatch')
    except (KeyError,TypeError,ValueError):block('physical_binding_missing_or_invalid')
    try:require_hash(manifest.get('segment_sha256'))
    except ValueError:block('segment_hash_missing_or_invalid')
    refs=manifest.get('evidence',{})
    if not isinstance(refs,dict):refs={};block('evidence_mapping_invalid')
    docs={}
    for kind in REQUIRED:
        ref=refs.get(kind)
        if not isinstance(ref,dict):block(kind+':missing');continue
        try:
            rel=Path(ref['path']);require_hash(ref['sha256'])
            path=(root/rel).resolve()
            if rel.is_absolute() or '..' in rel.parts or not path.is_relative_to(root):raise ValueError()
            if digest(path)!=ref['sha256']:raise ValueError()
            doc=json.loads(path.read_text())
            if not isinstance(doc,dict):raise ValueError()
        except (KeyError,TypeError,ValueError,OSError):block(kind+':file_or_hash_invalid');continue
        verified.append(kind)
        if (not scope_ok or doc.get('schema')!='session-readiness-evidence-v1' or doc.get('kind')!=kind
            or doc.get('scope')!=scope or doc.get('segment_sha256')!=manifest.get('segment_sha256')):
            block(kind+':scope_or_schema_mismatch');continue
        if binding is None or doc.get('binding_sha256')!=binding.fingerprint:
            block(kind+':binding_mismatch');continue
        docs[kind]=doc
    before=docs.get('configuration_before',{});after=docs.get('configuration_after',{})
    for kind in ('configuration_before','configuration_after'):
        d=docs.get(kind)
        if d is not None and (type(d.get('revision')) is not int or d['revision']<1 or not isinstance(d.get('settings'),dict) or not d['settings']):block(kind+':invalid_configuration')
    if before and after and (before.get('revision')!=after.get('revision') or before.get('settings')!=after.get('settings')):block('configuration_changed')
    d=docs.get('descriptors')
    if d is not None and (not isinstance(d.get('sensor_ids'),list) or any(type(x) is not int for x in d['sensor_ids']) or sorted(d['sensor_ids'])!=[1,2,3,4,5]):block('descriptors:five_sensor_inventory_required')
    d=docs.get('boundaries')
    if d is not None:
        times=[d.get(k) for k in ('start_device_us','first_sample_us','last_sample_us','stop_device_us')]
        if not all(type(x) is int and x>=0 for x in times) or times!=sorted(times):block('boundaries:time_order_invalid')
        if d.get('start_ack_ok') is not True or d.get('stop_ack_ok') is not True:block('boundaries:ack_missing')
    d=docs.get('commit')
    if d is not None and (type(d.get('committed_record')) is not int or not scope_ok or d['committed_record']<scope['last_record']):block('commit:incomplete')
    d=docs.get('diagnostics')
    if d is not None and (not isinstance(d.get('review'),str) or not d['review'].strip()):block('diagnostics:review_missing')
    for kind,key,value in (('health','health','healthy'),('calibration','review_status','accepted'),('timing','review_status','accepted')):
        d=docs.get(kind)
        if d is not None and (d.get(key)!=value or not isinstance(d.get('reviewer'),str) or not d['reviewer'].strip() or not isinstance(d.get('method'),str) or not d['method'].strip()):block(kind+':review_incomplete')
    return dict(status='BLOCKED' if blockers else 'DECLARATIONS_COMPLETE_REVIEW_REQUIRED',blockers=blockers,
                content_verified=verified,raw_wire_and_db_binding_verified=False,
                training_reference_eligible=False,active_reference_created=False,
                limitation='Envelope consistency only; event acknowledgments, settings, scope, commit and physical reviews still need verification against raw SDK/DB evidence')

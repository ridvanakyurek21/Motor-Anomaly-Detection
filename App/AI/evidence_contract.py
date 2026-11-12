"""Evidence binding checks. Consistent declarations are not physical proof."""
import json
from pathlib import Path
from .session_packages import verify_evidence
from .references import Binding
from dataclasses import asdict
from .splits_v2 import canonical_hash


KINDS=('health','calibration','acquisition')


def binding_context_hash(binding):
    # Exclude the calibration document hash to avoid a self-referential hash cycle.
    context=asdict(binding)
    context.pop('calibration_evidence_sha256')
    return canonical_hash(context)


def validate_document(doc, kind, item, binding):
    if kind not in KINDS or doc.get('schema')!='local-evidence-v1' or doc.get('kind')!=kind:
        raise ValueError('Evidence schema/kind mismatch')
    if not isinstance(binding,Binding): raise ValueError('Verified binding structure required')
    if binding.installation_id!=item['installation']:raise ValueError('Installation mismatch')
    if doc.get('binding_context_sha256')!=binding_context_hash(binding):raise ValueError('Wrong binding revision')
    expected={k:item[k] for k in ('device','boot','installation','first_record','last_record')}
    scope=doc.get('scope')
    if (scope!=expected or not isinstance(scope,dict) or
        any(type(scope.get(k)) is not int for k in ('boot','first_record','last_record'))):
        raise ValueError('Evidence must target exact selected interval')
    if doc.get('segment_sha256')!=item['measurement_summary']['segment_sha256']:
        raise ValueError('Evidence targets another measurement segment')
    if doc.get('session_id')!=item['session_id']:raise ValueError('Wrong session')
    for field in ('author','recorded_at','method','limitations'):
        if not isinstance(doc.get(field),str) or not doc[field].strip():raise ValueError('Evidence attribution and method required')
    from datetime import datetime
    try: at=datetime.fromisoformat(doc['recorded_at'])
    except ValueError:raise ValueError('ISO timestamp required') from None
    if at.tzinfo is None:raise ValueError('Timezone required')
    if kind=='health' and doc.get('health') not in ('healthy','unknown','anomalous'):
        raise ValueError('Explicit health declaration required')
    if kind=='calibration':
        if doc.get('calibration_revision')!=binding.calibration_revision:
            raise ValueError('Wrong calibration revision')
        if not isinstance(doc.get('channels'),list) or not doc['channels']:
            raise ValueError('Calibration channel declarations required')
        names=set()
        for channel in doc['channels']:
            for k in ('name','unit','method','reference_instrument','uncertainty'):
                if not isinstance(channel.get(k),str) or not channel[k].strip():raise ValueError('Incomplete calibration declaration')
            if channel['name'] in names:raise ValueError('Duplicate calibration channel')
            names.add(channel['name'])
    if kind=='acquisition':
        if type(doc.get('independent_session')) is not bool:raise ValueError('Explicit acquisition independence required')
        for k in ('acquisition_id','separation_reason','firmware_sha256','configuration_sha256'):
            if not isinstance(doc.get(k),str) or not doc[k].strip():raise ValueError('Acquisition provenance required')
        from .references import require_hash
        require_hash(doc['firmware_sha256']);require_hash(doc['configuration_sha256'])
    return dict(kind=kind,scope_consistent=True,physical_claim_verified=False,
                automatic_reference_approval=False)


def verify_bound_documents(root,item,binding):
    # Existing path/content checks execute before reading the declared documents.
    results=verify_evidence(root,item['evidence'])
    output={}
    for kind in KINDS:
        if results[kind]=='missing':
            output[kind]=dict(status='missing',automatic_reference_approval=False)
        else:
            ref=item['evidence'][kind]
            if kind=='calibration' and ref['sha256']!=binding.calibration_evidence_sha256:
                raise ValueError('Binding calibration evidence hash mismatch')
            doc=json.loads((Path(root)/ref['path']).read_text())
            output[kind]=validate_document(doc,kind,item,binding)
    return output

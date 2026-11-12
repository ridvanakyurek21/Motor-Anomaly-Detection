"""Immutable offline checkpoints. Loading never resumes commands or acquisition."""
import json,os,tempfile
from pathlib import Path
from .session_packages import canonical
import hashlib


def validate(state):
    if not isinstance(state,dict) or state.get('schema')!='client-observer-checkpoint-v1':raise ValueError('Unknown checkpoint schema')
    for key in ('session_id','device','state'):
        if not isinstance(state.get(key),str) or not state[key].strip():raise ValueError('Checkpoint identity missing')
    if state['state'] not in ('preparing','collecting','draining','evidence_observed','uncertain','cancelled'):raise ValueError('Unknown observer state')
    for key in ('boot','initial_cursor','last_record','observed_samples'):
        if type(state.get(key)) is not int or state[key]<0:raise ValueError('Invalid checkpoint cursor')
    if state['boot']==0 or state['last_record']<state['initial_cursor']:raise ValueError('Invalid boot/cursor ordering')
    if state.get('resumable') is not False or state.get('drain_proven') is not False or state.get('training_reference_eligible') is not False:
        raise ValueError('Checkpoint cannot grant resume, drain or training approval')


def save_checkpoint(path,state):
    validate(state)
    payload=dict(schema='immutable-observer-envelope-v1',state=state,
                 content_sha256=hashlib.sha256(canonical(state)).hexdigest())
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    temp=None
    try:
        with tempfile.NamedTemporaryFile(mode='w',dir=path.parent,prefix='.checkpoint-',delete=False) as f:
            temp=Path(f.name);json.dump(payload,f,indent=2,allow_nan=False);f.write('\n');f.flush();os.fsync(f.fileno())
        os.link(temp,path)  # Publish a complete file, fail if destination already exists.
        fd=os.open(path.parent,os.O_RDONLY)
        try:os.fsync(fd)
        finally:os.close(fd)
    finally:
        if temp is not None:temp.unlink(missing_ok=True)


def load_for_review(path,*,expected_device,expected_boot):
    envelope=json.loads(Path(path).read_text())
    if envelope.get('schema')!='immutable-observer-envelope-v1':raise ValueError('Unknown envelope')
    state=envelope['state'];validate(state)
    if hashlib.sha256(canonical(state)).hexdigest()!=envelope.get('content_sha256'):raise ValueError('Checkpoint content changed')
    if state['device']!=expected_device or state['boot']!=expected_boot:raise ValueError('Checkpoint device/boot mismatch')
    return dict(state=state,action='REVIEW_ONLY_RECONCILE_WITH_DEVICE_AND_DATABASE',
                automatic_resume=False,commands_sent=0,db_cursor_verified=False)

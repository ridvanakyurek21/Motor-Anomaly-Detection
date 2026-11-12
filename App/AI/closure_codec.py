"""Strict offline closure envelope. Not an implemented UART extension."""
import json
from dataclasses import asdict
from .acquisition_model import Closure
from .session_packages import canonical

SCHEMA='acquisition-closure-offline-v1'
FIELDS={'schema','state','device','closure'}
CLOSURE_FIELDS=set(Closure.__dataclass_fields__)


def validate(device,c):
    if not isinstance(device,str) or not device.strip() or len(device)>128:raise ValueError('Device identity required')
    if not isinstance(c,dict) or set(c)!=CLOSURE_FIELDS:raise ValueError('Exact closure fields required')
    for k in ('boot','acquisition_id','config_revision'):
        if type(c[k]) is not int or not 1<=c[k]<=0xFFFFFFFF:raise ValueError('Invalid u32 identity')
    for k in ('start_cursor','end_cursor','count'):
        if type(c[k]) is not int or not 0<=c[k]<=0xFFFFFFFE:raise ValueError('Invalid record cursor/count')
    if c['end_cursor']-c['start_cursor']!=c['count']:raise ValueError('Count/cursor mismatch')
    if c['count']==0:
        if c['first_record'] is not None or c['last_record'] is not None:raise ValueError('Empty closure needs null bounds')
    else:
        if any(type(c[k]) is not int for k in ('first_record','last_record')):raise ValueError('Integer bounds required')
        if c['first_record']!=c['start_cursor']+1 or c['last_record']!=c['end_cursor']:raise ValueError('Record boundary mismatch')


def encode_closure(device,closure):
    c=asdict(closure);validate(device,c)
    return canonical(dict(schema=SCHEMA,state='SEALED',device=device,closure=c))


def _unique(pairs):
    d={}
    for k,v in pairs:
        if k in d:raise ValueError('Duplicate JSON field')
        d[k]=v
    return d


def decode_closure(payload,*,expected_device,expected_boot):
    if not isinstance(payload,bytes) or len(payload)>4096:raise ValueError('Bounded byte envelope required')
    def bad_constant(value):raise ValueError('Nonfinite JSON value')
    try:d=json.loads(payload.decode('utf-8'),object_pairs_hook=_unique,parse_constant=bad_constant)
    except (UnicodeError,RecursionError) as e:raise ValueError('Invalid envelope encoding') from e
    if not isinstance(d,dict) or set(d)!=FIELDS or d['schema']!=SCHEMA or d['state']!='SEALED':raise ValueError('Unsupported envelope')
    validate(d['device'],d['closure'])
    if type(expected_boot) is not int or d['device']!=expected_device or d['closure']['boot']!=expected_boot:raise ValueError('Wrong device/boot')
    return Closure(**d['closure'])


class ClosureRegistry:
    """In-memory replay/conflict gate, scoped by device/boot/acquisition."""
    def __init__(self):self.entries={}
    def accept(self,payload,*,expected_device,expected_boot):
        c=decode_closure(payload,expected_device=expected_device,expected_boot=expected_boot)
        key=(expected_device,c.boot,c.acquisition_id)
        if key in self.entries and self.entries[key]!=c:raise ValueError('Sealed acquisition changed')
        duplicate=key in self.entries;self.entries[key]=c
        return dict(duplicate=duplicate,closure=c,training_reference_eligible=False)


def legacy_peer_policy():
    return dict(mode='LEGACY_OBSERVATION_ONLY',closure_extension_implemented=False,
                send_new_opcode=False,drain_proven=False,training_reference_eligible=False)

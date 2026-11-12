"""Installation-reference lifecycle gates. No training, UART access or auto adaptation.

Evidence objects are declarations from a future audited collection/evaluation
pipeline, not proof of physical health by themselves. Active != product release.
"""
from dataclasses import asdict,dataclass
import math
import re
from .splits_v2 import canonical_hash


def require_hash(value):
    if not isinstance(value,str) or not re.fullmatch('[0-9a-f]{64}',value):
        raise ValueError('SHA-256 evidence reference required')


@dataclass(frozen=True)
class Binding:
    installation_id: str
    motor_id: str
    motor_family: str
    mounting_revision: str
    acquisition_revision: str
    calibration_revision: str
    calibration_evidence_sha256: str
    speed_location: str
    feature_schema: str

    def __post_init__(self):
        if any(not isinstance(v,str) or not v.strip() or v in {'unknown','unverified'} for v in asdict(self).values()):
            raise ValueError('Known installation, motor, mounting and calibration required')
        require_hash(self.calibration_evidence_sha256)

    @property
    def fingerprint(self):return canonical_hash(asdict(self))


@dataclass(frozen=True)
class ConditionCell:
    cell_id: str
    rpm_min: float
    rpm_max: float
    direction: int
    load_state: str
    regime: str='steady'

    def __post_init__(self):
        if (not self.cell_id or not self.load_state or self.load_state=='unknown' or self.regime!='steady'
                or self.direction not in {-1,1} or not math.isfinite(self.rpm_min)
                or not math.isfinite(self.rpm_max) or self.rpm_min<0 or self.rpm_max<=self.rpm_min):
            raise ValueError('Explicit finite steady condition cell required')

    def contains(self,rpm,direction,load_state,regime):
        return (math.isfinite(rpm) and self.rpm_min<=rpm<=self.rpm_max and direction==self.direction
                and load_state==self.load_state and regime==self.regime)


@dataclass(frozen=True)
class ReferencePolicy:
    policy_id: str
    min_sessions_per_role_per_cell: int
    min_validation_observed_s_per_cell: float
    min_coverage: float
    max_observed_false_alarm_events_per_hour: float

    def __post_init__(self):
        if (not self.policy_id or type(self.min_sessions_per_role_per_cell) is not int
                or self.min_sessions_per_role_per_cell<1):raise ValueError('Explicit session requirement needed')
        vals=(self.min_validation_observed_s_per_cell,self.min_coverage,self.max_observed_false_alarm_events_per_hour)
        if not all(math.isfinite(v) for v in vals):raise ValueError('Finite policy required; no TBD activation')
        if vals[0]<=0 or not 0<vals[1]<=1 or vals[2]<0:raise ValueError('Invalid policy')

    @property
    def fingerprint(self):return canonical_hash(asdict(self))


@dataclass(frozen=True)
class SessionEvidence:
    session_id: str
    equivalence_group: str
    segment_sha256: str
    binding_sha256: str
    role: str
    cell_id: str
    health: str
    health_approval_sha256: str
    quality_report_sha256: str
    quality_approved: bool

    def __post_init__(self):
        if not self.session_id or not self.equivalence_group or not self.cell_id:
            raise ValueError('Session and acquisition-segment identity required')
        if self.role not in {'reference','calibration','validation'}:raise ValueError('Invalid session role')
        if self.health not in {'healthy','anomalous','unknown'} or type(self.quality_approved) is not bool:
            raise ValueError('Explicit health and boolean quality required')
        for x in (self.segment_sha256,self.binding_sha256,self.health_approval_sha256,self.quality_report_sha256):require_hash(x)


@dataclass(frozen=True)
class ValidationEvidence:
    candidate_sha256: str
    policy_sha256: str
    session_ids: tuple[str,...]
    cell_id: str
    observed_s: float
    decided_s: float
    false_alarm_events: int
    evaluation_report_sha256: str

    def __post_init__(self):
        for x in (self.candidate_sha256,self.policy_sha256,self.evaluation_report_sha256):require_hash(x)
        if not self.session_ids or len(set(self.session_ids))!=len(self.session_ids):raise ValueError('Unique validation sessions required')
        if (not all(math.isfinite(v) for v in (self.observed_s,self.decided_s))
                or not 0<self.decided_s<=self.observed_s or type(self.false_alarm_events) is not int
                or self.false_alarm_events<0):raise ValueError('Invalid validation metrics')


class InstallationReference:
    def __init__(self,reference_id,binding,cells,policy):
        if not reference_id or not cells or len({c.cell_id for c in cells})!=len(cells):
            raise ValueError('Reference ID and unique cells required')
        for i,a in enumerate(cells):
            for b in cells[i+1:]:
                if (a.direction,a.load_state,a.regime)==(b.direction,b.load_state,b.regime) and max(a.rpm_min,b.rpm_min)<=min(a.rpm_max,b.rpm_max):
                    raise ValueError('Ambiguous overlapping condition cells')
        self.reference_id=reference_id;self.binding=binding;self.cells=tuple(cells);self.policy=policy
        self.state='draft';self.sessions=[];self.validations={};self.model_sha256=None;self.candidate_sha256=None
        self.events=[]

    def _event(self,new_state,reason,at):
        if not reason or not at:raise ValueError('Transition reason and timestamp required')
        self.events.append(dict(before=self.state,after=new_state,reason=reason,at=at));self.state=new_state

    def begin(self,*,at):
        if self.state!='draft':raise ValueError('Only draft can start collecting')
        self._event('collecting_reference','binding and explicit policy present; physical evidence must be audited externally',at)

    def add_session(self,s):
        if self.state not in {'collecting_reference','validation_pending'}:raise ValueError('Collection closed')
        if self.state=='validation_pending' and s.role!='validation':raise ValueError('Candidate fitting data frozen')
        if self.state=='collecting_reference' and s.role=='validation':raise ValueError('Freeze candidate before validation')
        if s.binding_sha256!=self.binding.fingerprint:raise ValueError('Session binding mismatch')
        if s.cell_id not in {c.cell_id for c in self.cells}:raise ValueError('Unsupported cell')
        if s.health!='healthy' or not s.quality_approved:raise ValueError('Healthy approval and valid quality required')
        for old in self.sessions:
            if s==old:return
            if s.session_id==old.session_id:
                raise ValueError('A session cannot be relabeled or reused; one cell/session in v1')
            if s.equivalence_group==old.equivalence_group or s.segment_sha256==old.segment_sha256:
                raise ValueError('Equivalent acquisition segment reused')
        self.sessions.append(s)

    def freeze(self,model_sha256,*,at):
        if self.state!='collecting_reference':raise ValueError('Wrong freeze state')
        require_hash(model_sha256)
        for c in self.cells:
            for role in ('reference','calibration'):
                if sum(s.role==role and s.cell_id==c.cell_id for s in self.sessions)<self.policy.min_sessions_per_role_per_cell:
                    raise ValueError('Insufficient separate fitting sessions in cell')
        self.model_sha256=model_sha256
        self.candidate_sha256=canonical_hash(dict(reference_id=self.reference_id,binding=asdict(self.binding),
            cells=[asdict(c) for c in self.cells],policy=asdict(self.policy),model_sha256=model_sha256,
            sessions=[asdict(s) for s in self.sessions]))
        self._event('validation_pending','model and fitting evidence frozen',at)

    def add_validation(self,v):
        if self.state!='validation_pending':raise ValueError('Wrong validation state')
        if v.candidate_sha256!=self.candidate_sha256 or v.policy_sha256!=self.policy.fingerprint:
            raise ValueError('Validation targets wrong model/reference/policy')
        eligible={s.session_id for s in self.sessions if s.role=='validation' and s.cell_id==v.cell_id}
        if set(v.session_ids)!=eligible or len(eligible)<self.policy.min_sessions_per_role_per_cell:
            raise ValueError('Validation must cover all separate declared validation sessions')
        if v.cell_id in self.validations and self.validations[v.cell_id]!=v:
            raise ValueError('Validation result immutable; new candidate required')
        self.validations[v.cell_id]=v

    def activate(self,*,at):
        if self.state!='validation_pending':raise ValueError('Wrong activation state')
        for c in self.cells:
            v=self.validations.get(c.cell_id)
            if v is None:raise ValueError('Every cell needs validation')
            expected={s.session_id for s in self.sessions if s.role=='validation' and s.cell_id==c.cell_id}
            if set(v.session_ids)!=expected:raise ValueError('Validation sessions changed')
            if v.observed_s<self.policy.min_validation_observed_s_per_cell:raise ValueError('Insufficient validation exposure')
            if v.decided_s/v.observed_s<self.policy.min_coverage:raise ValueError('Coverage requirement failed')
            if v.false_alarm_events/(v.decided_s/3600)>self.policy.max_observed_false_alarm_events_per_hour:
                raise ValueError('Observed false alarm requirement failed')
        self._event('active','all declared normal-reference gates passed; product release separate',at)

    def invalidate(self,new_binding,*,reason,at):
        if self.state=='retired':raise ValueError('Reference retired')
        if new_binding.fingerprint!=self.binding.fingerprint:
            self._event('stale',reason,at)

    def suspend(self,*,reason,at):
        if self.state!='active':raise ValueError('Only active reference can be suspended')
        self._event('suspended',reason,at)

    def retire(self,*,reason,at):
        if self.state=='retired':raise ValueError('Already retired')
        self._event('retired',reason,at)

    def applicability(self,binding,model_sha256,*,rpm,direction,load_state,regime,quality_ok,fresh):
        if self.state!='active':return 'reference_not_active'
        if binding.fingerprint!=self.binding.fingerprint:return 'binding_mismatch'
        if model_sha256!=self.model_sha256:return 'model_mismatch'
        if not quality_ok:return 'measurement_unreliable'
        if not fresh:return 'stale_measurement'
        if not any(c.contains(rpm,direction,load_state,regime) for c in self.cells):return 'unsupported_condition'
        return 'reference_applicable_not_product_approval'

    def snapshot(self):
        return dict(reference_id=self.reference_id,state=self.state,binding=asdict(self.binding),
                    cells=[asdict(c) for c in self.cells],policy=asdict(self.policy),
                    sessions=[asdict(s) for s in self.sessions],validations={k:asdict(v) for k,v in self.validations.items()},
                    model_sha256=self.model_sha256,candidate_sha256=self.candidate_sha256,
                    events=self.events,product_release_approved=False)

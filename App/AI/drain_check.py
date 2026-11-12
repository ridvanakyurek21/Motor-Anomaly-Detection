"""API v1 drain observations; current counters do not expose an atomic final record."""
from App.PC.api_v1 import decode_result


def assess_drain(status_raw,diag_raw,*,boot,db_committed,db_last_record):
    status=decode_result(status_raw);diag=decode_result(diag_raw)
    if any(d['boot']!=boot or d['result']!=0 for d in (status,diag)):
        raise ValueError('Successful same-boot replies required')
    if status['op']!=17 or 'status' not in status or diag['op']!=14 or diag.get('selector')!=0 or 'diagnostics' not in diag:
        raise ValueError('Extended status and global diagnostics required')
    if any(type(x) is not int or x<0 for x in (db_committed,db_last_record)):
        raise ValueError('Valid database counters required')
    s=status['status'];d=diag['diagnostics'];reasons=[]
    if status['device_ms']>diag['device_ms']:reasons.append('time_order_or_wrap_unsupported')
    if s['acquiring']!=0:reasons.append('acquisition_active')
    if d['sensor_idle_mask']!=3:reasons.append('producers_not_idle')
    for key in ('queued_samples','spool_count'):
        if d[key]!=0:reasons.append(key+'_nonzero')
    if d['committed_record']!=db_committed or db_committed!=db_last_record:reasons.append('commit_and_last_record_disagree')
    return dict(status='NOT_DRAINED_OR_INCONSISTENT' if reasons else 'EMPTY_OBSERVED_NOT_PROVEN',
        reasons=reasons,device_committed_record=d['committed_record'],db_committed_record=db_committed,
        db_last_record=db_last_record,status_device_ms=status['device_ms'],diag_device_ms=diag['device_ms'],
        drain_proven=False,training_reference_eligible=False,
        proof_blockers=['spool_count is asynchronously published','queue counts and spool counters are not an atomic snapshot',
                        'stream_busy and immutable acquisition final_record are absent from v1 diagnostics',
                        'acquisition could restart without a complete command journal'])

"""Conservative offline raw session consistency check; never physical approval."""
from App.PC.api_v1 import decode_result
from .session_packages import segment


def verify_raw_session(db,item,event_rows):
    """Caller must open a verified, stable snapshot. Row IDs refer to messages."""
    errors=[];events={}
    expected={'config_before':12,'start':9,'stop':10,'config_after':12}
    required=list(expected)+['descriptor_'+str(i) for i in range(1,6)]
    ids=[]
    for name in required:
        rowid=event_rows.get(name)
        if type(rowid) is not int or rowid<=0:
            errors.append(name+':missing_row');continue
        ids.append(rowid)
        row=db.execute('SELECT device,boot,kind,raw FROM messages WHERE rowid=?',(rowid,)).fetchone()
        if row is None:errors.append(name+':row_not_found');continue
        device,boot,kind,raw=row
        try:
            if device!=item['device'] or boot!=item['boot']:raise ValueError('wrong_device_or_boot')
            if kind not in (129,133) or len(raw)<2 or raw[1]!=kind:raise ValueError('wrong_kind')
            d=decode_result(bytes(raw))
            op=15 if name.startswith('descriptor_') else expected[name]
            if d['boot']!=boot or d['op']!=op or d['result']!=0:raise ValueError('wrong_or_failed_reply')
            if name.startswith('descriptor_') and d.get('sensor',{}).get('id')!=int(name.rsplit('_',1)[1]):raise ValueError('wrong_sensor')
            if name.startswith('config_') and 'configuration' not in d:raise ValueError('missing_configuration')
            events[name]=d
        except (ValueError,TypeError) as e:errors.append(name+':'+str(e))
    if len(ids)!=len(set(ids)):errors.append('reused_message_row')
    if len({d['id'] for d in events.values()})!=len(events):errors.append('reused_request_identity')
    summary=None
    try:
        summary=segment(db,item)
        if summary!=item['measurement_summary']:errors.append('segment_summary_mismatch')
        if summary['missing_record_keys']:errors.append('missing_record_keys')
    except ValueError as e:errors.append('segment:'+str(e))
    committed=db.execute('SELECT committed FROM streams WHERE device=? AND boot=?',(item['device'],item['boot'])).fetchone()
    if committed is None or committed[0]<item['last_record']:errors.append('commit_does_not_cover_interval')
    bounds=db.execute('SELECT MIN(timestamp_us),MAX(timestamp_us),COUNT(*) FROM samples WHERE device=? AND boot=? AND record BETWEEN ? AND ?',
                     (item['device'],item['boot'],item['first_record'],item['last_record'])).fetchone()
    if all(n in events for n in required):
        before,start,stop,after=(events[n] for n in ('config_before','start','stop','config_after'))
        # Restrict to one unwrapped u32 device-ms era; ambiguous wraps fail closed.
        if bounds[0] is None or bounds[1]>=2**32*1000:errors.append('timestamp_era_unsupported')
        elif not before['device_ms']<=start['device_ms']<=stop['device_ms']<=after['device_ms']:errors.append('event_time_order')
        elif not start['device_ms']*1000<=bounds[0]<=bounds[1]<=stop['device_ms']*1000:errors.append('sample_outside_ack_bounds')
        if before['revision']!=after['revision'] or before['configuration']!=after['configuration']:errors.append('configuration_changed')
        config=before['configuration']
        rate_keys={1:'adxl_hz',2:'ina_hz',3:'ntc_hz',4:'bme_hz',5:'encoder_hz'}
        units={1:[1,1,1],2:[2,3,4],3:[5,6,7],4:[5,8,9],5:[10,11,12]}
        divisors={1:[1,1,1],2:[1000000,1000,1000],3:[1000,1,1],4:[1000,1,1000],5:[1000,1,1]}
        for i in range(1,6):
            d=events['descriptor_'+str(i)];s=d['sensor']
            if not before['device_ms']<=d['device_ms']<=start['device_ms']:errors.append('descriptor_time:'+str(i))
            if (s['rate_hz']!=config[rate_keys[i]] or s['enabled']!=bool(config['sensor_mask']&(1<<(i-1)))
                or s['wire_value_count']!=3 or s['unit_codes']!=units[i] or s['divisors']!=divisors[i]):errors.append('descriptor_config_or_units:'+str(i))
        # Detect recorded configuration mutations between bracket observations.
        for raw, in db.execute('SELECT raw FROM messages WHERE device=? AND boot=? AND kind=133',(item['device'],item['boot'])):
            try:d=decode_result(bytes(raw))
            except ValueError:errors.append('malformed_extended_message');continue
            if before['device_ms']<=d['device_ms']<=after['device_ms'] and d['result']==0 and 'configuration' in d:
                if d['configuration']!=config or d['revision']!=before['revision']:errors.append('recorded_intermediate_config_change')
    return dict(status='BLOCKED' if errors else 'RAW_CONSISTENCY_ONLY',errors=sorted(set(errors)),
        verified_reply_count=len(events),stored_samples=bounds[2],committed_record=committed[0] if committed else None,
        training_reference_eligible=False,physical_calibration_verified=False,
        limits=['Snapshot identity and stability must be verified by caller','Recorded messages do not prove a complete command journal',
                'ACK boundaries are conservative; queued samples and wrap require separate treatment',
                'Health, calibration, true sampling times and independent sessions not verified'])

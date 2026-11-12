"""Pinned OpenBLDC and smartphone adapters, using audited intake manifests."""
import csv
import hashlib
import json
import math
from pathlib import Path

from .schema_v2 import ChannelV2, FileRef, RecordV2, SampleV2

BL_VERSION='1ce35456f83be8f36aec183ab19d6e6e46603023'
BL_COLUMNS='t_us ax ay az ax1 ay1 az1 shunt_raw bus_raw curr_raw pg_rpm seq dt'.split()
PHONE_COLUMNS=['gX','gY','gZ','gUserX','gUserY','gUserZ']


def record_from_manifest(item):
    """Explicit migration from records-v1 intake (not automatic schema-1 conversion)."""
    a=item['annotation']
    if item['source']=='OpenBLDCData':
        if item['source_version']!=BL_VERSION:raise ValueError('Unsupported OpenBLDC version')
        channels=tuple(ChannelV2(n,'acceleration','g','pinned README: typical 128000 LSB/g',
                                'front_bearing_ring' if i<3 else 'rear_bearing_ring',
                                'source_typical_scale_not_independent_calibration')
                       for i,n in enumerate(BL_COLUMNS[1:7])) + (
            ChannelV2('shunt_raw','shunt_register','count','source raw register; no conversion applied','before_BLDC_driver','unconverted'),
            ChannelV2('bus_voltage','dc_bus_voltage','V','source conversion 0.00125 V/LSB','before_BLDC_driver','source_scale'),
            ChannelV2('current','dc_driver_input_current','A','source 10/32768 A/LSB','before_BLDC_driver','source_scale'),
            ChannelV2('pg','tachometer_logic','logic','source PG 6 pulses/revolution','driver_PG','source_description'))
        files=tuple(FileRef(p,item['sha256'],'csv') for p in item['file_paths'])
        family='BLDC_57BYA54-24-01';time_origin='source_timestamp';nominal=1000.;measured=1000.
        quality=a['quality'];evidence=a.get('label_evidence','pinned README: motor-off background')
    elif item['source']=='rs4vz8n3t5':
        if str(item['source_version'])!='1':raise ValueError('Unsupported phone version')
        channels=tuple(ChannelV2(n,'acceleration' if i<3 else 'gravity_compensated_acceleration',None,
                                 'unit_unverified; g suggested by column names','phone_on_motor_housing',
                                 'unverified') for i,n in enumerate(PHONE_COLUMNS))
        files=tuple(FileRef(p,item['file_hashes'][p],Path(p).suffix[1:]) for p in item['file_paths'])
        family='AC_induction';time_origin='source_nominal_synthetic';nominal=100.;measured=None
        quality='not_independently_audited';evidence=a['evidence']
    else:raise ValueError('Unsupported source')
    return RecordV2(record_id=item['record_id'],source=item['source'],source_version=str(item['source_version']),
                    files=files,channels=channels,motor_family=family,physical_motor_id=item['physical_motor_id'],
                    session_id=item['session_id'],conservative_asset_group=item['conservative_asset_group'],
                    equivalence_group=item['equivalence_group'],health=a['health'],acquisition_quality=quality,
                    annotation_evidence=evidence,conditions=dict(a),time_origin=time_origin,
                    nominal_grid_hz=nominal,audited_median_hz=measured,
                    shared_defect_group=item.get('shared_defect_group'),
                    seen_in_pilot='previously_seen_pilot_not_new_test' in item.get('blocking_notes',[]))


def load_records(manifest):
    records=[record_from_manifest(x) for x in json.loads(Path(manifest).read_text())]
    if len({r.record_id for r in records})!=len(records):raise ValueError('Duplicate record ID')
    return records


def read_verified(root, record):
    """Verify the selected CSV on the same open handle before yielding samples."""
    ref=next((f for f in record.files if f.representation=='csv'),None)
    if ref is None:raise ValueError('CSV representation required')
    root=Path(root).resolve();path=(root/ref.path).resolve()
    if not path.is_relative_to(root):raise ValueError('Source path outside project')
    with path.open('rb') as stream:
        h=hashlib.sha256()
        for block in iter(lambda:stream.read(1024*1024),b''):h.update(block)
        if h.hexdigest()!=ref.sha256:raise ValueError('Source hash mismatch')
        stream.seek(0)
        lines=(line.decode('utf-8') for line in stream)
        if record.source=='OpenBLDCData':yield from openbldc_samples(lines)
        elif record.source=='rs4vz8n3t5':yield from phone_samples(lines)
        else:raise ValueError('Unsupported source')


def openbldc_samples(lines):
    reader=csv.reader(lines)
    if next(reader,None)!=BL_COLUMNS:raise ValueError('OpenBLDC columns mismatch')
    previous_t=previous_seq=None
    for i,row in enumerate(reader):
        if len(row)!=13:raise ValueError(f'Wrong field count at row {i+2}')
        try:
            v=tuple(int(x) for x in row[:12]);dt=float(row[12]) if row[12] else None
        except ValueError as exc:raise ValueError(f'Invalid numeric row {i+2}') from exc
        t,seq=v[0],v[11];raw=v[1:11]
        values=tuple(x/128000 for x in raw[:6])+(float(raw[6]),raw[7]*0.00125,raw[8]*(10/32768),float(raw[9]))
        issues=[[] for _ in raw];time=[]
        for j,x in enumerate(raw[:6]):
            if x<=-524288 or x>=524287:issues[j].append('sensor_rail_or_out_of_range')
        if not -32768<=raw[6]<=32767:issues[6].append('register_out_of_range')
        if not 0<=raw[7]<=65535:issues[7].append('register_out_of_range')
        if not -32768<=raw[8]<=32767:issues[8].append('register_out_of_range')
        if raw[9] not in (0,1):issues[9].append('not_binary')
        if t<0:time.append('negative_timestamp')
        if not 0<=seq<65536:time.append('invalid_sequence')
        if previous_t is not None:
            delta=t-previous_t
            if delta<=0:time.append('nonincreasing_timestamp')
            elif delta>1500:time.append('gap_over_source_threshold')
            if dt is None or not math.isfinite(dt) or abs(dt-delta/1e6)>1e-8:time.append('dt_mismatch')
            if (seq-previous_seq)%65536!=1:time.append('sequence_discontinuity')
        elif dt is not None and not math.isfinite(dt):time.append('nonfinite_dt')
        yield SampleV2(i,t,seq,raw,values,tuple(tuple(x) for x in issues),tuple(time))
        previous_t,previous_seq=t,seq


def phone_samples(lines):
    reader=csv.reader(lines,delimiter=';')
    if next(reader,None)!=PHONE_COLUMNS:raise ValueError('Phone columns mismatch')
    for i,row in enumerate(reader):
        if len(row)!=6:raise ValueError(f'Wrong phone field count at row {i+2}')
        try:values=tuple(float(x) for x in row)
        except ValueError as exc:raise ValueError(f'Invalid phone row {i+2}') from exc
        issues=tuple(() if math.isfinite(x) else ('nonfinite',) for x in values)
        # Unit conversion intentionally absent until explicit unit evidence exists.
        yield SampleV2(i,i*10000,i,values,values,issues,time_estimated=True)

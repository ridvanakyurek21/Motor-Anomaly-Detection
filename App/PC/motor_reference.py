#!/usr/bin/env python3
"""Supervised, single-UART-owner reference acquisition. Default is plan only."""
import argparse
from contextlib import closing
import csv
import hashlib
import json
from pathlib import Path
import signal
import sqlite3
import statistics
import time
from datetime import datetime, timezone

if not __package__:
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from App.PC.device_client import DeviceClient
from App.PC.hardware_test import restore_history, history_candidates
from App.PC.api_v1 import decode_sample

ROOT = Path(__file__).resolve().parents[2]
STALE = {1: 1.0, 2: 1.0, 3: 2.0, 4: 4.0, 5: 1.0}


def save(path, value):
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + '\n')
    tmp.replace(path)


def plan(max_pwm=70, hold_seconds=60, warm_seconds=180, cooling_seconds=120):
    if not 40 <= max_pwm <= 100:
        raise ValueError('Maximum PWM must be 40..100')
    if any(type(value) is not int or not 15 <= value <= 3600
           for value in (hold_seconds, warm_seconds, cooling_seconds)):
        raise ValueError('Hold, warm, and cooling durations must each be 15..3600 seconds')
    levels = sorted(set([40, (40 + max_pwm) // 2, max_pwm]))
    phases = [dict(name='off_initial', pwm=0, seconds=60, role='reference')]
    for block, order, role in [('up', levels, 'reference'),
                              ('down', levels[::-1], 'reference'),
                              ('repeat', levels[1:] + levels[:1], 'validation')]:
        phases.append(dict(name=block+'_rest', pwm=0, seconds=20, role=role))
        for level in order:
            phases.append(dict(name=f'{block}_{level}', pwm=level, seconds=hold_seconds, role=role))
    for i in range(3):
        phases += [dict(name=f'restart_{i}_off', pwm=0, seconds=20, role='validation'),
                   dict(name=f'restart_{i}_on', pwm=levels[1] if len(levels)>1 else levels[0], seconds=30, role='validation')]
    phases += [dict(name='warm_hold', pwm=levels[1] if len(levels)>1 else levels[0], seconds=warm_seconds, role='thermal'),
               dict(name='cooling', pwm=0, seconds=cooling_seconds, role='thermal')]
    return phases


def extended_plan(max_pwm=100):
    if not 70 <= max_pwm <= 100:
        raise ValueError('Extended profile maximum PWM must be 70..100')
    phases=[]
    def add(name,pwm,seconds,role='reference'):
        phases.append(dict(name=name,pwm=pwm,seconds=seconds,role=role))
    add('extended_off_initial',0,120)
    levels=sorted(set([x for x in range(40,101,10) if x<=max_pwm]+[max_pwm]))
    for x in levels:add(f'extended_up_{x}',x,30 if x>90 else 60)
    for x in levels[-2::-1]:add(f'extended_down_{x}',x,45)
    for i,x in enumerate([60,65,70,65,60,55]):add(f'fine_{i}_{x}',x,30,'validation')
    for i,x in enumerate([40,70,min(90,max_pwm)]):
        add(f'extended_restart_{i}_off',0,30,'validation')
        add(f'extended_restart_{i}_on',x,30,'validation')
    add('extended_warm_hold',60,300,'thermal')
    for i,x in enumerate([40,70,min(90,max_pwm)]):add(f'warm_repeat_{i}_{x}',x,45,'validation')
    add('extended_cooling',0,300,'thermal')
    return phases


def quick_pwm_plan(max_pwm=100,block='reference'):
    if not 40<=max_pwm<=100 or block not in ('reference','calibration','validation'):
        raise ValueError('Invalid quick PWM block or maximum')
    levels=sorted(set(range(40,max_pwm+1,10))|{max_pwm})
    phases=[dict(name=f'quick_{block}_off_initial',pwm=0,seconds=60,role=block)]
    phases += [dict(name=f'quick_{block}_{pwm}',pwm=pwm,seconds=55,role=block) for pwm in levels]
    phases.append(dict(name=f'quick_{block}_off_final',pwm=0,seconds=60,role=block))
    return phases


def full_pwm_plan(max_pwm=100):
    if not 40<=max_pwm<=100:raise ValueError('Maximum PWM must be 40..100')
    phases=[]
    def add(name,pwm,seconds,role='reference',**extra):
        phases.append(dict(name=name,pwm=pwm,seconds=seconds,role=role,**extra))
    add('full_off_initial',0,180)
    levels=sorted(set(range(40,max_pwm+1,5))|{max_pwm})
    for block,order,role in [('cold_up',levels,'reference'),('warm_down',levels[::-1],'calibration'),('repeat_up',levels,'validation')]:
        add(block+'_off',0,60,role)
        for pwm in order:add(f'{block}_{pwm}',pwm,75,role)
    add('warm_hold',min(60,max_pwm),600,'reference')
    for i,pwm in enumerate([40,min(60,max_pwm),min(80,max_pwm),max_pwm]):
        add(f'restart_{i}_off',0,30,'validation')
        add(f'restart_{i}_on',pwm,45,'validation')
    add('low_probe_entry',40,60,'capability')
    for pwm in [35,30,25,20,15,10,5,1]:
        for role in ('reference','calibration','validation'):
            add(f'low_probe_{pwm}_{role}',pwm,75,role,capability_probe=True)
    add('full_cooling',0,300,'reference')
    return phases


def ramp_steps(current,target,step,minimum=40):
    if not (current==0 or minimum<=current<=100) or not (target==0 or minimum<=target<=100) or not 1<=step<=5:
        raise ValueError('Ramp requires 0 or 40..100 PWM and 1..5 point steps')
    if target==0 and current<40:return []
    if current==0 and target==0:return []
    result=[]
    if current==0:
        result.append(40);current=40  # Previously observed successful starting PWM.
    destination=target or 40
    while current!=destination:
        current+=min(step,abs(destination-current))*(1 if destination>current else -1)
        result.append(current)
    return result


def timing(phases,extended=False,full=False):
    step,seconds=(1,2) if extended else (5,1)
    previous=0;ramps=0
    for phase in phases:
        ramps+=len(ramp_steps(previous,phase['pwm'],step,1 if full else 40))*seconds
        previous=phase['pwm']
    hold=sum(p['seconds'] for p in phases)
    return dict(hold_seconds=hold,ramp_seconds=ramps,scheduled_seconds=hold+ramps,
                ramp_step_percent=step,ramp_step_seconds=seconds)


def baseline_uncalibrated_sensors(descriptors):
    # Current firmware unconditionally marks NTC and encoder uncalibrated.
    # INA uses the same bit for runtime warnings: never exempt INA.
    return {d['id'] for d in descriptors
            if d['id'] in (3, 5) and d.get('baseline_flags', 0) & 4}


def unexpected_warning(sample, baseline_sensors):
    return sample['uncalibrated_or_range_warning'] and sample['sensor'] not in baseline_sensors


class Guard:
    def __init__(self, current_a, temperature_c):
        if not 0 < current_a <= .75 or not 0 < temperature_c <= 60:
            raise ValueError('Limits: 0 < current <= 0.75 A; 0 < NTC temperature <= 60 C')
        self.current_a, self.temperature_c = current_a, temperature_c
        self.latest = {}
        self.allow_low_acceleration = False
        self.monitor_only_temperature_vibration = False
        self.baseline_uncalibrated = set()
        self.voltage_reference = None
        self.pwm = 0
        self.motion_since = None
        self.zero_rpm_since = None

    def ingest(self, s, device_now_us, host_now):
        age = (device_now_us - s['timestamp_us']) / 1e6
        if age < -.25 or age > STALE[s['sensor']]:
            return  # Buffered historical samples cannot refresh the guard.
        if not s['valid'] or unexpected_warning(s, self.baseline_uncalibrated):
            raise RuntimeError(f"Sensor {s['sensor']} error/range warning")
        v = s['values']
        if s['sensor'] == 1 and not self.monitor_only_temperature_vibration and not (0 if self.allow_low_acceleration else 32) <= sum(x*x for x in s['raw_values'])**.5 <= 2048:
            raise RuntimeError('ADXL signal outside existing commissioning bounds')
        if s['sensor'] == 4 and not (-40 <= v['temperature_c'] <= 85 and 30000 <= v['pressure_pa'] <= 110000 and 0 <= v['humidity_percent'] <= 100):
            raise RuntimeError('Invalid environmental sensor values')
        if s['sensor'] == 2:
            if abs(v['current_a']) >= self.current_a:
                raise RuntimeError(f"INA226 current {v['current_a']:.6f} A exceeds experiment limit {self.current_a:.3f} A; STOP")
            if not 1 <= v['voltage_v'] <= 36:
                raise RuntimeError(f"INA226 bus voltage {v['voltage_v']:.3f} V outside 1..36 V (current {v['current_a']:.6f} A); check motor supply and voltage sensing; STOP")
            if self.voltage_reference and abs(v['voltage_v']/self.voltage_reference-1) > .3:
                raise RuntimeError('Supply changed more than 30%; STOP')
        if s['sensor'] == 3 and ((not self.monitor_only_temperature_vibration and v['temperature_c'] >= self.temperature_c) or not 0 < v['adc_code'] < 4095):
            raise RuntimeError('NTC temperature limit or invalid ADC; STOP')
        old = self.latest.get(s['sensor'])
        if old and (s['sequence'] == old[1]['sequence'] or s['timestamp_us'] <= old[1]['timestamp_us']):
            raise RuntimeError('Frozen or nonmonotonic sensor stream')
        self.latest[s['sensor']] = (host_now, s)

    def check(self, now):
        for sensor, age in STALE.items():
            if sensor not in self.latest or now-self.latest[sensor][0] > age:
                raise RuntimeError(f'Sensor {sensor} missing/stale; STOP')
        if self.pwm and self.motion_since is not None and now-self.motion_since > 3 and abs(self.latest[5][1]['values']['rpm']) < 1:
            if self.zero_rpm_since is None:self.zero_rpm_since=now
            if now-self.zero_rpm_since>=1:
                raise RuntimeError('No measured rotation continuously for 1s at commanded PWM; STOP')
        else:
            self.zero_rpm_since=None


class ReferenceClient(DeviceClient):
    def __init__(self, *args, guard, **kwargs):
        self.guard = guard
        self.watching = False
        self.enforcing = False
        self.cursor = 0
        self.expected_boot = None
        self.deadline = None
        super().__init__(*args, **kwargs)

    def poll(self, seconds=0):
        super().poll(seconds)
        if not self.watching:
            return
        now = time.monotonic()
        if self.boot != self.expected_boot:
            self.owns_arm = False
            raise RuntimeError('Device reset: session aborted')
        if self.deadline and now >= self.deadline:
            self.owns_arm = False
            raise RuntimeError('Acquisition wall-clock deadline reached')
        g = self.gateway
        device_now = (g.device_ms + max(0, self.now_ms() - g.clock_host_ms)) * 1000
        rows = self.samples_after(self.cursor, limit=1024)
        for s in rows:
            self.cursor = s['record']
            self.guard.ingest(s, device_now, now)
        if len(rows) == 1024:
            raise RuntimeError('Acquisition backlog exceeds guard capacity')
        if self.enforcing:
            self.guard.check(now)


def wait(client, seconds, expected_pwm=None):
    end = time.monotonic() + seconds
    next_status = 0
    next_progress = time.monotonic()+15
    while time.monotonic() < end:
        client.poll(.02)
        if time.monotonic() >= next_status:
            reply = client.status()
            if reply['faults'] or (expected_pwm is not None and reply['duty'] != expected_pwm*100):
                raise RuntimeError('Fault or applied PWM differs from requested PWM')
            next_status = time.monotonic() + 1
        if seconds>=15 and time.monotonic()>=next_progress:
            latest=client.guard.latest
            rpm=latest.get(5,(None,{'values':{}}))[1]['values'].get('rpm')
            amps=latest.get(2,(None,{'values':{}}))[1]['values'].get('current_a')
            temp=latest.get(3,(None,{'values':{}}))[1]['values'].get('temperature_c')
            print(f'  HOLD PWM={expected_pwm}% remaining={max(0,end-time.monotonic()):.0f}s RPM={rpm} I={amps}A NTC={temp}C',flush=True)
            next_progress=time.monotonic()+15


def check_stationary(client):
    end = time.monotonic()+10
    stable_since = None
    while time.monotonic() < end:
        wait(client, .1, 0)
        sample = client.guard.latest[5][1]
        if abs(sample['values']['rpm']) <= 1:
            stable_since = stable_since or time.monotonic()
            if time.monotonic()-stable_since >= 1:
                return
        else:
            stable_since = None
    raise RuntimeError('Encoder did not confirm stationary motor after STOP')


def describe(values):
    values = sorted(values)
    n = len(values)
    def quantile(p):
        k=(n-1)*p;lo=int(k);hi=min(lo+1,n-1)
        return values[lo]+(values[hi]-values[lo])*(k-lo)
    return dict(n=n, mean=statistics.fmean(values), std=statistics.pstdev(values),
                min=values[0], p05=quantile(.05), median=quantile(.5), p95=quantile(.95), max=values[-1])


def summarize(out):
    meta=json.loads((out/'session.json').read_text())
    events=[json.loads(line) for line in (out/'events.jsonl').read_text().splitlines()]
    starts=[e for e in events if e['kind']=='phase_start']
    ends={e['name']:e for e in events if e['kind']=='phase_end'}
    result=[]
    baseline_sensors=baseline_uncalibrated_sensors(meta.get('descriptors',[]))
    with closing(sqlite3.connect('file:'+str((out/'session.sqlite').resolve())+'?mode=ro',uri=True)) as db:
        integrity=db.execute('PRAGMA integrity_check').fetchone()[0]
        for phase in starts:
            if phase['name'] not in ends:
                continue
            end=ends[phase['name']]['device_ms']*1000
            start=(phase['device_ms']+10000)*1000  # separate settling/coast from steady values
            sensors={}
            for sensor in range(1,6):
                rows=[decode_sample(r[0]) for r in db.execute('SELECT raw FROM samples WHERE boot=? AND sensor=? AND timestamp_us>=? AND timestamp_us<? ORDER BY record',(meta['boot'],sensor,start,end))]
                good=[s for s in rows if s['valid'] and not unexpected_warning(s,baseline_sensors)]
                seq_breaks=sum(((b['sequence']-a['sequence']) & 0xffffffff)!=1 for a,b in zip(rows,rows[1:]))
                dt=[(b['timestamp_us']-a['timestamp_us'])/1e6 for a,b in zip(rows,rows[1:])]
                fields={k:describe([s['values'][k] for s in good]) for k in good[0]['values']} if good else {}
                rate_keys={1:'adxl_hz',2:'ina_hz',3:'ntc_hz',4:'bme_hz',5:'encoder_hz'}
                configured_hz=meta['configuration_before']['configuration'].get(rate_keys[sensor],1 if sensor==4 else None)
                expected_samples=max(0,(end-start)/1e6)*configured_hz if configured_hz else None
                coverage=len(rows)/expected_samples if expected_samples else None
                sensors[str(sensor)]=dict(calibration_warning_samples=sum(s['uncalibrated_or_range_warning'] for s in rows),baseline_uncalibrated=sensor in baseline_sensors,configured_hz=configured_hz,coverage_fraction=coverage,quality_candidate=bool(coverage is not None and .9<=coverage<=1.1 and len(good)==len(rows) and not seq_breaks and not any(s['gap'] for s in rows) and all(d>0 for d in dt)),samples=len(rows),valid=len(good),gap_flags=sum(s['gap'] for s in rows),sequence_breaks=seq_breaks,
                    timestamp_nonmonotonic=sum(d<=0 for d in dt),observed_hz=1/statistics.median(dt) if dt and min(dt)>0 else None,fields=fields)
            result.append(dict(phase=phase['name'],pwm=phase['pwm'],role=phase['role'],sensors=sensors))
    save(out/'summary.json',dict(sqlite_integrity=integrity,phases=result,healthy_reference_approved=False,
        note='Descriptive ranges only; p05/p95 are not alarm limits. Same-session validation is not independent motor validation.'))
    text=['# Motor referans oturumu','',f"Durum: {meta['status']}. Sağlıklı referans onayı: YOK.",'','| Aşama | PWM | RPM ort. | Akım ort. A | NTC ort. °C | ADXL X/Y/Z std (ham) |','|---|---:|---:|---:|---:|---|']
    for p in result:
        def avg(sensor,key):
            return p['sensors'][str(sensor)]['fields'].get(key,{}).get('mean',float('nan'))
        xyz=[p['sensors']['1']['fields'].get(k,{}).get('std',float('nan')) for k in ('x_raw','y_raw','z_raw')]
        text.append(f"| {p['phase']} | {p['pwm']} | {avg(5,'rpm'):.2f} | {avg(2,'current_a'):.4f} | {avg(3,'temperature_c'):.2f} | "+' / '.join(f'{v:.2f}' for v in xyz)+' |')
    text+=['','Tam sensör alanları, örnekleme hızları, boşluklar ve dağılımlar summary.json dosyasında.', 'Bu kayıt arıza tespit başarısını ölçmez. Geçişler events.jsonl ile ayrılır. İnsan incelemesi için review.json doldurulur; otomatik model güncellemesi yapılmaz.']
    (out/'REPORT_TR.md').write_text('\n'.join(text)+'\n')
    return result


def export_session(client,out,first_record):
    source=client.gateway.store.db
    meta=json.loads((out/'session.json').read_text())
    events=[json.loads(line) for line in (out/'events.jsonl').read_text().splitlines()]
    with closing(sqlite3.connect(out/'session.sqlite')) as dest:
        dest.execute('CREATE TABLE samples (device TEXT, boot INTEGER, record INTEGER, sensor INTEGER, timestamp_us INTEGER, raw BLOB, received_utc_ns INTEGER, PRIMARY KEY(device,boot,record))')
        query='SELECT device,boot,record,sensor,timestamp_us,raw,received_utc_ns FROM samples WHERE device=? AND boot=? AND record>? ORDER BY record'
        cursor=source.execute(query,(client.gateway.store.device_id,client.expected_boot,first_record))
        while rows:=cursor.fetchmany(1024):
            dest.executemany('INSERT INTO samples VALUES (?,?,?,?,?,?,?)',rows)
        dest.commit()
        with (out/'samples.csv').open('w',newline='') as f:
            writer=csv.writer(f)
            writer.writerow([
                'device','boot','record','sensor','sensor_name','timestamp_us','received_utc_ns',
                'sequence','status','flags','time_estimated','gap',
                'calibration_or_range_warning','phase_name','phase_role','phase_state',
                'phase_target_pwm_percent','commanded_pwm_percent','motor_id','load_label',
                'mounting_label','environment_label','raw0','raw1','raw2',
                'values_json','units_json',
            ])
            event_index=0
            labels=dict(
                phase_name='preflight', phase_role='setup', phase_state='preflight',
                phase_target_pwm_percent=None, commanded_pwm_percent=0,
            )
            for uid,boot,record,sensor,stamp,raw,host in dest.execute('SELECT * FROM samples ORDER BY timestamp_us,record'):
                s=decode_sample(raw)
                event_index,labels=advance_labels(events,stamp//1000,event_index,labels)
                units={
                    1:{'x_raw':'count','y_raw':'count','z_raw':'count'},
                    2:{'current_a':'A','voltage_v':'V','power_w':'W'},
                    3:{'temperature_c':'degC','adc_code':'count','resistance_ohm':'ohm'},
                    4:{'temperature_c':'degC','pressure_pa':'Pa','humidity_percent':'percent_RH'},
                    5:{'rpm':'RPM','position_counts':'count'},
                }[sensor]
                writer.writerow([
                    uid,boot,record,sensor,s['sensor_name'],stamp,host,s['sequence'],s['status'],
                    s['flags'],s['time_estimated'],s['gap'],
                    s['uncalibrated_or_range_warning'],labels['phase_name'],labels['phase_role'],
                    labels['phase_state'],labels['phase_target_pwm_percent'],
                    labels['commanded_pwm_percent'],meta['motor_id'],meta['load_label'],
                    meta['mounting_label'],meta['environment_label'],*s['raw_values'],
                    json.dumps(s['values'],ensure_ascii=False),
                    json.dumps(units,ensure_ascii=False),
                ])


def advance_labels(events,timestamp_ms,event_index,labels):
    while event_index<len(events):
        item=events[event_index]
        event_ms=item.get('device_ms')
        if event_ms is None:
            event_index+=1
            continue
        if event_ms>timestamp_ms:
            break
        kind=item['kind']
        if kind=='phase_prepare':
            labels=dict(
                phase_name=item['name'],phase_role=item['role'],phase_state='transition',
                phase_target_pwm_percent=item['pwm'],
                commanded_pwm_percent=labels['commanded_pwm_percent'],steady_at_ms=None,
            )
        elif kind=='duty':
            labels['commanded_pwm_percent']=item['pwm']
            labels['phase_state']='settling'
        elif kind in ('stop','final_stop'):
            labels['commanded_pwm_percent']=0
            labels['phase_state']='stopped' if kind=='stop' else 'final_stop'
        elif kind=='phase_start':
            labels['phase_state']='settling'
            labels['steady_at_ms']=event_ms+10000
        elif kind=='phase_end':
            labels['phase_state']='complete'
        event_index+=1
    if labels.get('phase_state')=='settling' and labels.get('steady_at_ms') is not None and timestamp_ms>=labels['steady_at_ms']:
        labels['phase_state']='steady'
    return event_index,labels


def acquire(args, phases):
    guard=Guard(args.max_current_a,args.max_temp_c)
    full=getattr(args,'profile','standard') in ('full-pwm','quick-pwm')
    extended=getattr(args,'profile','standard') in ('extended','full-pwm','quick-pwm')
    schedule=timing(phases,extended,full)
    step_size=schedule['ramp_step_percent'];step_seconds=schedule['ramp_step_seconds']
    session_id=datetime.now(timezone.utc).strftime('motor-reference-%Y%m%dT%H%M%S-%fZ')
    out=ROOT/'App/Data/motor-reference'/session_id
    out.mkdir(parents=True,exist_ok=False)
    save(out/'plan.json',phases)
    meta=dict(session_id=session_id,motor_id=args.motor_id,load_label=args.load_label,mounting_label=args.mounting_label,
              environment_label=args.environment_label,
              profile=getattr(args,'profile','standard'),timing=schedule,
              status='preparing',healthy_reference_approved=False,model_updated=False,limits=dict(current_a=args.max_current_a,ntc_c=args.max_temp_c,max_pwm=args.max_pwm),
              source_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest())
    save(out/'session.json',meta)
    events=(out/'events.jsonl').open('a',buffering=1)
    client=None;first_record=None;error=None
    def event(kind,reply=None,**fields):
        events.write(json.dumps(dict(kind=kind,utc_ns=time.time_ns(),monotonic_ns=time.monotonic_ns(),device_ms=(reply or {}).get('device_ms'),reply=reply,**fields))+'\n')
    try:
        # Shared canonical history maintains contiguous durable acknowledgements.
        database=ROOT/'App/Data/bench-history.sqlite'
        client=ReferenceClient(args.port,str(database),'bench-'+args.uid,'motor','bench:v2',guard=guard)
        if client.gateway.store.device_id!=args.uid:
            raise RuntimeError('Unexpected device UID')
        client.request('stop');client.request('stopacq')
        restore_history(client.gateway.store,[p for p in history_candidates(ROOT/'App/Validation'/session_id,args.seed_db) if p.resolve()!=database.resolve()])
        if full:
            # The same physical boot may have been ACKed by the Edge owner.
            # Copy only its durable current-boot records, retaining every original
            # installation label and all raw identity collision checks.
            edge_history=ROOT/'Backend/.local/motor-1-edge/raw.sqlite'
            if edge_history.exists() and edge_history.resolve()!=database.resolve():
                restore_history(client.gateway.store,[edge_history],preserve_installations=True,boot=client.boot)
        wait(client,2)
        if client.status()['faults']:
            raise RuntimeError('Existing fault: inspect it in console; automatic CLEAR is disabled')
        meta['boot']=client.boot;meta['uid']=args.uid
        meta['capabilities']=client.capabilities()
        meta['configuration_before']=client.configuration()
        meta['descriptors']=[client.sensor_descriptor(i) for i in range(1,6)]
        guard.baseline_uncalibrated=baseline_uncalibrated_sensors(meta['descriptors'])
        meta['baseline_uncalibrated_sensors']=sorted(guard.baseline_uncalibrated)
        if guard.baseline_uncalibrated:
            print('Calibration unverified (baseline flag retained): NTC/encoder; runtime fault checks remain active',flush=True)
        config=meta['configuration_before']['configuration']
        if config['sensor_mask']!=31 or config['ina_shunt_uohm']!=100000:
            raise RuntimeError('All five sensors and verified R100 configuration are required')
        if any(config[k]<v for k,v in {'adxl_hz':100,'ina_hz':10,'ntc_hz':5,'encoder_hz':20}.items()):
            raise RuntimeError('Expected rates: ADXL100 / INA10 / NTC5 / BME1 / encoder20 Hz; configure separately')
        first_record=client.gateway.store.db.execute('SELECT COALESCE(MAX(record),0) FROM samples WHERE device=? AND boot=?',(args.uid,client.boot)).fetchone()[0]
        meta['first_record_exclusive']=first_record
        meta['canonical_database']=str(database)
        save(out/'session.json',meta)
        client.cursor=first_record;client.expected_boot=client.boot
        client.deadline=time.monotonic()+schedule['scheduled_seconds']+600
        event('acquisition_start',client.request('start'))
        client.watching=True
        if full:
            deadline=time.monotonic()+30;stable=None;last_problem=None
            while time.monotonic()<deadline:
                wait(client,.2,0)
                try:guard.check(time.monotonic())
                except RuntimeError as exc:
                    if 'missing/stale' not in str(exc):raise
                    if str(exc)!=last_problem:
                        print('ÖN KONTROL: '+str(exc)+'; ARM gönderilmedi.',flush=True);last_problem=str(exc)
                    stable=None;continue
                stable=stable or time.monotonic()
                if time.monotonic()-stable>=2:break
            else:raise RuntimeError('Five fresh sensor streams were not established; motor not armed')
        else:
            wait(client,8,0);guard.check(time.monotonic())
        client.enforcing=True
        guard.voltage_reference=guard.latest[2][1]['values']['voltage_v']
        check_stationary(client)
        meta['status']='collecting';save(out/'session.json',meta)
        skip_low=False
        for index,phase in enumerate(phases):
            if phase.get('capability_probe') and skip_low:
                event('phase_skipped',client.status(),**phase,reason='Lower duty not attempted after rotation stopped');continue
            target=phase['pwm']
            print(f"[{index+1}/{len(phases)}] {phase['name']}: PWM {target}% / {phase['seconds']}s",flush=True)
            event('phase_prepare',client.status(),**phase)
            try:
                if target and not guard.pwm:
                    event('arm',client.request('arm'))
                    guard.motion_since=time.monotonic()
                for step in ramp_steps(guard.pwm,target,step_size,1 if full else 40):
                    guard.pwm=step
                    reply=client.request('duty',step*100)
                    if reply['duty']!=step*100 or reply['faults']:
                        raise RuntimeError('PWM command mismatch or fault')
                    event('duty',reply,pwm=step,phase_name=phase['name'])
                    if extended and (step%5==0 or step==target):
                        print(f'  RAMP {step}% -> target {target}%',flush=True)
                    wait(client,step_seconds,step)
                if target==0:
                    guard.pwm=0;guard.motion_since=None
                    event('stop',client.request('stop'),phase_name=phase['name'])
                    check_stationary(client)
                event('phase_start',client.status(),**phase)
                wait(client,phase['seconds'],target)
            except RuntimeError as exc:
                if not phase.get('capability_probe') or not str(exc).startswith('No measured rotation continuously'):raise
                # Only the expected low-duty rotation cutoff may become a capability result.
                # All current/temperature/sensor/firmware faults still abort the session.
                guard.pwm=0;guard.motion_since=None;guard.zero_rpm_since=None
                client.enforcing=False
                reply=client.request('stop')
                if reply['duty']!=0 or reply['faults']:raise RuntimeError('Low PWM probe STOP not confirmed')
                check_stationary(client);client.enforcing=True
                event('capability_unsupported',reply,**phase,reason=str(exc))
                meta.setdefault('unsupported_low_pwm',[]).append(target);skip_low=True
                print(f'PWM %{target}: dönüş sürdürülemedi; STOP. Daha düşük seviyeler zorlanmayacak.',flush=True)
                continue
            event('phase_end',client.status(),**phase)
        meta['configuration_after']=client.configuration()
        if meta['configuration_after']['configuration']!=config or meta['configuration_after']['revision']!=meta['configuration_before']['revision']:
            raise RuntimeError('Configuration changed during acquisition')
        meta['status']='completed_candidate'
    except (Exception,KeyboardInterrupt) as exc:
        error=str(exc) or 'Interrupted'
        meta.update(status='aborted',error=error)
        print('ABORT: '+error,flush=True)
    finally:
        if client:
            client.watching=False;client.enforcing=False
            client.owns_arm=False
            try:
                stopped=client.request('stop',timeout=1)
                if stopped['duty']!=0 or stopped['state'] not in (0,3):
                    raise RuntimeError('STOP result did not confirm zero PWM/disarmed state')
                event('final_stop',stopped)
                client.owns_arm=False
                event('acquisition_stop',client.request('stopacq',timeout=1))
                # Drain committed records, bounded; never restart motion or clear faults.
                previous=-1;stable=0;deadline=time.monotonic()+10
                while time.monotonic()<deadline:
                    client.poll(.05)
                    count=client.gateway.store.db.execute('SELECT COUNT(*) FROM samples WHERE device=? AND boot=?',(args.uid,client.expected_boot)).fetchone()[0]
                    stable=stable+1 if count==previous else 0;previous=count
                    if stable>=20:break
                meta['drain_host_quiet']=stable>=20
                meta['firmware_queue_empty_verified']=False
            except Exception as exc:
                client.owns_arm=False
                meta['cleanup_error']=str(exc);meta['status']='aborted';error=error or str(exc)
            try:
                if first_record is not None:export_session(client,out,first_record)
            except Exception as exc:
                meta['export_error']=str(exc);meta['status']='aborted';error=error or str(exc)
            finally:
                try:client.close()
                except Exception as exc:
                    meta['close_error']=str(exc);meta['status']='aborted';error=error or str(exc)
        events.close();save(out/'session.json',meta)
        save(out/'review.json',dict(health_label='unreviewed',operator='',motor_known_healthy=None,abnormal_noise=None,abnormal_heating=None,loose_mounting=None,load_changed=None,notes='',training_approved=False))
        if (out/'session.sqlite').exists():
            try:summarize(out)
            except Exception as exc:
                meta['summary_error']=str(exc);meta['status']='aborted';error=error or str(exc)
                save(out/'session.json',meta)
        checksums(out)
        print('SESSION: '+str(out),flush=True)
    if not error and getattr(args,'train_after',False):
        from App.AI.service.train_collected import train_session
        try:train_session(out.name)
        except (ValueError,KeyError) as exc:
            print('Veri kaydedildi; eğitim adayı oluşturulamadı: '+str(exc),flush=True);return 2
    return 1 if error else 0


def checksums(out):
    save(out/'SHA256.json',{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in out.iterdir() if p.is_file() and p.name!='SHA256.json'})


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--train-after',action='store_true',help='Train an offline candidate only after a completed full-pwm session; never auto-deploy')
    parser.add_argument('--run',action='store_true',help='Start supervised physical motor acquisition')
    parser.add_argument('--port',default='/dev/ttyUSB0')
    parser.add_argument('--uid',default='004100173235510c36363436')
    parser.add_argument('--profile',choices=['standard','extended','full-pwm','quick-pwm'],default='standard')
    parser.add_argument('--block',choices=['reference','calibration','validation'],default='reference')
    parser.add_argument('--max-pwm',type=int,default=None)
    parser.add_argument('--hold-seconds',type=int,default=60)
    parser.add_argument('--warm-seconds',type=int,default=180)
    parser.add_argument('--cooling-seconds',type=int,default=120)
    parser.add_argument('--max-current-a',type=float,default=.7)
    parser.add_argument('--max-temp-c',type=float,default=45)
    parser.add_argument('--motor-id',default='local-motor-1')
    parser.add_argument('--load-label',default='existing-fixed-setup-unverified')
    parser.add_argument('--mounting-label',default='existing-mount-unverified')
    parser.add_argument('--environment-label',default='ambient-unrecorded')
    parser.add_argument('--seed-db',type=Path,default=ROOT/'motor-bench.sqlite')
    parser.add_argument('--summarize',type=Path)
    args=parser.parse_args()
    if args.summarize:
        summarize(args.summarize);checksums(args.summarize);return 0
    if args.max_pwm is None:args.max_pwm=100 if args.profile in ('extended','full-pwm','quick-pwm') else 70
    if args.profile=='quick-pwm' and args.train_after:parser.error('Quick blocks must be collected separately before combined training; omit --train-after.')
    try:
        phases=quick_pwm_plan(args.max_pwm,args.block) if args.profile=='quick-pwm' else full_pwm_plan(args.max_pwm) if args.profile=='full-pwm' else extended_plan(args.max_pwm) if args.profile=='extended' else plan(args.max_pwm,args.hold_seconds,args.warm_seconds,args.cooling_seconds)
        Guard(args.max_current_a,args.max_temp_c)
    except ValueError as exc:parser.error(str(exc))
    print(json.dumps(dict(phases=phases,hold_minutes=sum(p['seconds'] for p in phases)/60,timing=timing(phases,args.profile in ('extended','full-pwm','quick-pwm'),args.profile in ('full-pwm','quick-pwm')),extra='Ramp, sensor preflight and stop checks add time',mode='MOTION' if args.run else 'PLAN ONLY'),indent=2))
    if not args.run:return 0
    print('Close other UART owners. Stay with motor; Ctrl+C requests STOP. No automatic CLEAR or reverse. Limits are experiment cutoffs, not certified motor ratings.',flush=True)
    def terminate(*_):raise KeyboardInterrupt('SIGTERM')
    signal.signal(signal.SIGTERM,terminate)
    lock=None
    if args.profile in ('full-pwm','quick-pwm'):
        import fcntl
        directory=ROOT/'Backend/.local/motor-1-edge';directory.mkdir(parents=True,exist_ok=True)
        lock=(directory/'agent.lock').open('a')
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            lock.close();print('Önce Edge agent terminalinde Ctrl+C yapın. Test UART açmadı.',flush=True);return 1
    try:return acquire(args,phases)
    finally:
        if lock:lock.close()


if __name__=='__main__':
    raise SystemExit(main())

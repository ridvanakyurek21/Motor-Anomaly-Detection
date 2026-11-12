"""Supervised UART anomaly trial; starts stopped. Operator labels interventions."""
import argparse,json,selectors,sys,time
from contextlib import redirect_stdout
from datetime import datetime,timezone
from pathlib import Path
from App.AI.service.server import load_model,DEFAULT
from App.AI.service.stream import StreamMonitor
from App.PC.motor_reference import ReferenceClient,Guard,ROOT
from App.PC.hardware_test import restore_history,history_candidates


def trial_metrics(windows,markers):
    events=[]
    for m in markers:
        end=m.get('end_us')
        if end is None:continue
        overlap=[w for w in windows if w['start_us']<end and w['end_us']>m['start_us']]
        scored=[w for w in overlap if w.get('anomaly_score') is not None]
        hits=[w for w in scored if w['review_required']]
        events.append(dict(label=m['label'],start_us=m['start_us'],end_us=end,scored_windows=len(scored),detected=bool(hits) if scored else None,first_detection_window_end_us=min(w['end_us'] for w in hits) if hits else None))
    normal=[w for w in windows if w.get('anomaly_score') is not None and not any(w['start_us']<m.get('end_us',float('inf')) and w['end_us']>m['start_us'] for m in markers)]
    return dict(interventions=events,normal_scored_windows=len(normal),normal_review_windows=sum(w['review_required'] for w in normal),
                measured_real_fault_accuracy=False,note='Operator-marked perturbations, not verified motor faults. Unmarked windows are only presumed normal.')


FEATURE_TR={'vibration_x_std':'X ekseni titreşimi','vibration_y_std':'Y ekseni titreşimi','vibration_z_std':'Z ekseni titreşimi',
 'current_mean':'ortalama akım','current_std':'akım değişkenliği','voltage_mean':'besleme gerilimi',
 'rpm_mean':'motor devri','rpm_std':'devir değişkenliği','temperature_above_ambient':'NTC ile ortam arasındaki sıcaklık farkı','ambient_temperature':'ortam sıcaklığı'}

def explain_tr(result):
    if result.get('status')=='limit_exceeded':
        return 'SINIR AŞIMI: profil deney limiti aşıldı; titreşim/sıcaklık yalnız izleniyor. Isı kaynağını kaldır, gerekirse Ctrl+C ile durdur.'
    if result.get('anomaly_score') is None and result.get('status')=='outside_reference_coverage' and result.get('operating_state')=='transition':
        return 'GEÇİŞ DEĞERLENDİRİLEMEDİ: bu kalkış/hız değişimi için yeterli benzer referans yok; anomali veya sağlıklı kararı verilmedi.'
    if result.get('anomaly_score') is None:
        return 'DEĞERLENDİRİLEMEDİ: veri veya referans kapsamı yetersiz. '+result.get('reason','')
    score=result['anomaly_score']
    if result.get('alarm_state')=='pending':
        return f'SAPMA İZLENİYOR | Puan: {score:.1f}/100 | Henüz kalıcı alarm koşulu oluşmadı.'
    if not result['review_required']:
        return f'Anomali algılanmadı | Sapma puanı: {score:.1f}/100'
    details=[]
    for item in result.get('explanations',[]):
        if result.get('alarm_state')=='alarm' and item['sensor'] not in result.get('alarm_sensors',[]):continue
        if item['sensor'] not in result.get('sensor_scores',{}) or result['sensor_scores'][item['sensor']]<result['threshold']:continue
        direction='yüksek' if item['value']>item['expected'] else 'düşük'
        details.append(f"{FEATURE_TR.get(item['feature'],item['feature'])} referanstan {direction} (ölçülen {item['value']:.3f}, beklenen {item['expected']:.3f})")
    prefix='SINIR AŞIMI' if result['status']=='limit_exceeded' else 'ANOMALİ ŞÜPHESİ'
    if result.get('operating_state')=='transition':details.append('kalkış/hız geçişi penceresi; arıza olduğu doğrulanmadı')
    return f'{prefix} | Sapma puanı: {score:.1f}/100 | '+ '; '.join(details)


GUIDE=[
 (0,'60 saniye düzeneğe dokunma. Başlangıç verisi toplanıyor.'),
 (60,'Motor otomatik başlayacak. Dönen şafta dokunma; 60 saniye müdahale etme.'),
 (120,'20 saniye: sabit düzeneğe hafif titreşim uygula. Sensörü sökme, şaftı tutma.'),
 (140,'Titreşimi bırak. 40 saniye hiçbir şeye dokunma.'),
 (180,'30 saniye: NTC probuna yalnız elinle temas et. Çakmak/alev ve sıcak metal kullanma.'),
 (210,'NTC temasını bırak. 60 saniye doğal dönüşü izle. Alarm oluşmayabilir; küçük değişim normaldir.'),
 (270,'İkinci titreşim denemesi: 20 saniye hafif titreşim; dönen parçalara temas etme.'),
 (290,'Titreşimi bırak; 40 saniye dokunma.'),
 (330,'İkinci sıcaklık denemesi: 30 saniye yalnız el teması.'),
 (360,'Teması bırak. Yeni müdahale yapma; geri dönüş kaydediliyor.'),
 (420,'Yönergeler tamamlandı. Kalan sürede müdahale yapma. Süre sonunda test kapanır; Ctrl+C ile erken bitirebilirsin.')]

def colored(text,color):
    return ('\033['+color+'m'+text+'\033[0m') if sys.stdout.isatty() else text


def model_alarm(result):
    score=result.get('anomaly_score');threshold=result.get('threshold',50)
    if score is None or score<threshold:return None
    sensors={k:v for k,v in result.get('sensor_scores',{}).items() if v>=threshold}
    return dict(model_profile=result.get('profile_id'),window_start_us=result.get('start_us'),window_end_us=result.get('end_us'),
                anomaly_score=score,score_is_probability=False,pwm_percent=result.get('pwm_percent'),
                sensor_scores=sensors,evidence=[x for x in result.get('explanations',[]) if x['sensor'] in sensors])


def main():
    p=argparse.ArgumentParser();p.add_argument('--port',default='/dev/ttyUSB0');p.add_argument('--model',type=Path,default=DEFAULT);p.add_argument('--minutes',type=float,default=15);p.add_argument('--auto-pwm',type=int,choices=range(40,71),metavar='40..70',help='Ön kontrolden sonra otomatik çalışma');p.add_argument('--guided',action='store_true',help='Yeşil zamanlı yönergeler ve kırmızı alarm');p.add_argument('--model-only',action='store_true',help='Yalnız ham model sapmasını ve sayısal dayanaklarını kırmızı göster');a=p.parse_args()
    if a.guided and (not a.auto_pwm or a.minutes<8):p.error('--guided requires --auto-pwm and at least 8 minutes')
    if not 1<=a.minutes<=30:p.error('--minutes must be 1..30')
    a.console=sys.stdout
    if a.model_only:
        if a.guided:p.error('--model-only ile --guided birlikte kullanılamaz')
        folder=ROOT/'App/Data/motor-live';folder.mkdir(parents=True,exist_ok=True)
        with (folder/('console-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S-%fZ')+'.log')).open('w',buffering=1) as logs:
            with redirect_stdout(logs):return run(a)
    return run(a)


def run(a):
    model=load_model(a.model);contract=model['contract'];monitor=StreamMonitor(model)
    out=ROOT/'App/Data/motor-live'/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S-%fZ');out.mkdir(parents=True)
    markers=[];windows=[];active=None;client=None;error=None;cursor=0;current=0;ramp=None;next_step=0
    log=(out/'events.jsonl').open('w',buffering=1);raw=(out/'samples.jsonl').open('w',buffering=1)
    def emit(kind,**kw):log.write(json.dumps(dict(kind=kind,host_utc_ns=time.time_ns(),**kw))+'\n')
    def device_us():
        g=client.gateway
        return int((g.device_ms+max(0,client.now_ms()-g.clock_host_ms))*1000)
    def command(op,arg=0):
        reply=client.request(op,arg);monitor.command(reply);emit('command',reply=reply);return reply
    selector=selectors.DefaultSelector();selector.register(sys.stdin,selectors.EVENT_READ)
    try:
        guard=Guard(.7,45)
        guard.monitor_only_temperature_vibration=True
        guard.allow_low_acceleration=True  # A dynamic low acceleration norm is not a driver fault.
        client=ReferenceClient(a.port,str(ROOT/'App/Data/bench-history.sqlite'),'bench-'+contract['device_uid'],'motor','bench:v2',guard=guard)
        if client.gateway.store.device_id!=contract['device_uid']:raise ValueError('Wrong device')
        command('stop');command('stopacq')
        restore_history(client.gateway.store,[x for x in history_candidates(ROOT/'App/Validation/live',ROOT/'motor-bench.sqlite') if x.resolve()!=(ROOT/'App/Data/bench-history.sqlite').resolve()])
        if client.status()['faults']:raise ValueError('Existing fault; automatic CLEAR disabled')
        if client.configuration()['configuration']!=contract['configuration']:raise ValueError('Model configuration mismatch')
        guard.baseline_uncalibrated=set(contract['baseline_uncalibrated_sensors'])
        boot=client.boot;client.expected_boot=boot
        cursor=client.gateway.store.db.execute('select coalesce(max(record),0) from samples where device=? and boot=?',(contract['device_uid'],boot)).fetchone()[0]
        client.cursor=cursor;client.deadline=time.monotonic()+a.minutes*60+15
        command('start');client.watching=True
        until=time.monotonic()+8
        while time.monotonic()<until:client.poll(.02)
        guard.check(time.monotonic());client.enforcing=True
        print('READY. Motor stopped. Commands: begin vibration | begin temperature | end | run 40..70 | stop | quit',flush=True)
        print('First collect 60s untouched. Mark BEFORE intervention; keep it 15-20s, end, then wait 30s. No flame or shaft contact.',flush=True)
        auto_at=time.monotonic()+(60 if a.guided else 15) if a.auto_pwm else None
        if a.auto_pwm:print(f'OTOMATİK TEST: {60 if a.guided else 15} saniye sonra %{a.auto_pwm} PWM hedefi. Akım STOP: 0,70 A; NTC 45°C ve titreşim yalnız ALARM (otomatik STOP yok). Durdurmak için Ctrl+C.',flush=True)
        trial_start=time.monotonic();guide_index=0
        end=trial_start+a.minutes*60;next_status=0
        while time.monotonic()<end:
            if a.guided:
                while guide_index<len(GUIDE) and time.monotonic()-trial_start>=GUIDE[guide_index][0]:
                    text=GUIDE[guide_index][1]
                    print(colored('TEST YÖNERGESİ: '+text,'32'),flush=True)
                    emit('scheduled_instruction',elapsed_seconds=GUIDE[guide_index][0],text=text,device_us=device_us(),operator_action_confirmed=False)
                    guide_index+=1
            client.poll(.02)
            if client.boot!=boot:raise ValueError('Device reset')
            rows=client.samples_after(cursor,limit=1024)
            for sample in rows:
                cursor=sample['record'];raw.write(json.dumps(sample)+'\n')
                # Do not replay stale records from initial drain as live measurements.
                for result in monitor.sample(sample):
                    windows.append(result);emit('evaluation',result=result)
                    if a.model_only:
                        alarm=model_alarm(result)
                        if alarm is not None:
                            text=json.dumps(alarm,ensure_ascii=False,indent=2)
                            if a.console.isatty():text='\033[31m'+text+'\033[0m'
                            print(text,file=a.console,flush=True)
                    print(colored(explain_tr(result),'31' if result.get('anomaly_score') is not None and result['review_required'] or result['status']=='limit_exceeded' else '33' if result.get('anomaly_score') is None or result.get('alarm_state')=='pending' else '0'),flush=True)
                    latest=guard.latest
                    if all(i in latest for i in (2,3,5)):
                        print(f"  PWM=%{current} | RPM={latest[5][1]['values']['rpm']:.1f} | Akım={latest[2][1]['values']['current_a']:.4f} A | NTC={latest[3][1]['values']['temperature_c']:.2f} °C",flush=True)
            if auto_at is not None and time.monotonic()>=auto_at:
                ramp=a.auto_pwm;next_step=time.monotonic();auto_at=None
            if time.monotonic()>=next_status:
                reply=client.status()
                if reply['faults'] or reply['duty']!=current*100:raise ValueError('Device fault or unexpected PWM')
                next_status=time.monotonic()+1
            if ramp is not None and time.monotonic()>=next_step:
                target=ramp
                if current==0:
                    command('arm');guard.motion_since=time.monotonic();step=40
                else:step=current+(1 if target>current else -1)
                if target==0 and current<=40:
                    command('stop');current=0;guard.pwm=0;guard.motion_since=None;ramp=None
                elif current==target:ramp=None
                else:
                    guard.pwm=step;command('duty',step*100);current=step;next_step=time.monotonic()+2
            for _,_ in selector.select(0):
                line=sys.stdin.readline()
                if not line:return
                words=line.strip().split()
                if not words:continue
                if words[0]=='quit':return
                if words[0]=='stop':
                    auto_at=None
                    command('stop');current=0;ramp=None;guard.pwm=0;guard.motion_since=None
                elif words[0]=='run' and len(words)==2:
                    try:target=int(words[1])
                    except ValueError:print('run 40..70',flush=True);continue
                    if not 40<=target<=70:print('This trial allows 40..70 PWM only',flush=True);continue
                    if active is not None:print('End intervention before changing PWM',flush=True);continue
                    ramp=target;next_step=time.monotonic()
                elif words[0]=='begin' and len(words)==2 and words[1] in ('vibration','temperature'):
                    if active is not None:print('An intervention is already open',flush=True);continue
                    if ramp is not None:print('Wait for ramp completion and 15s settling',flush=True);continue
                    active=dict(label=words[1],start_us=device_us());markers.append(active);emit('begin',**active);print('MARKED',active,flush=True)
                elif words[0]=='end' and active is not None:
                    active['end_us']=device_us();emit('end',**active);active=None;print('Intervention closed',flush=True)
                else:print('begin vibration | begin temperature | end | run 40..70 | stop | quit',flush=True)
    except (Exception,KeyboardInterrupt) as exc:
        error=str(exc) or 'Interrupted';print(colored('KORUYUCU DURUŞ: '+error,'31'),flush=True)
    finally:
        if client:
            client.watching=False;client.enforcing=False;client.owns_arm=False
            if active is not None:active['end_us']=device_us()
            try:client.close()
            except Exception as exc:error=error or str(exc)
        selector.close();log.close();raw.close()
        report=dict(guided=a.guided,scheduled_actions_not_verified=a.guided,profile_id=model['profile_id'],error=error,markers=markers,**trial_metrics(windows,markers))
        (out/'report.json').write_text(json.dumps(report,indent=2)+'\n');print('REPORT:',out/'report.json',flush=True)

if __name__=='__main__':main()

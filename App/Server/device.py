"""Workers feeding the live store.  RealWorker is the single UART owner (STM32 board); ReplayWorker plays a recorded
session (no board, no motor) for development, tests and as a demo fallback.

The motor only turns on an explicit start / speed / calibrate command, only while a controlling client keeps
polling with its token (dead man, core.KEEPALIVE_S), and is stopped on every error, disconnect and shutdown.
"""
import json
import queue
import sqlite3
import sys
import threading
import time
from pathlib import Path

from App.AI import virtual_speed, calibration_store, commissioning
from App.AI.fazd_v3 import hybrid, v31
from App.Server import core

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / 'App/Data/server'
VS = ROOT / 'App/AI/work/virtual-speed/model.json'
PRIOR = ROOT / 'App/AI/work/faz-d-v3/hybrid_prior.json'
CALIBRATION = DATA / 'calibration.json'
I2C = (1, 2, 4)
CAL_S = 30.0


def vib_ratio(mon, duty):
    """Raw ADXL RMS of the last 2 s / calibration RMS of this duty (1.0 = like the calibration)."""
    fb = mon.pipe.fast_base or {}
    vb = (fb.get('vib') or {}).get(duty)
    rms = mon.pipe.raw_vib_rms()
    return rms / vb if vb and rms is not None else None


def sensors_from(last, dec, duty, vs):
    """Display values from the newest raw samples (+ vibration ratio from the newest decision)."""
    ina, ntc, bme = last.get(2) or {}, last.get(3) or {}, last.get(4) or {}
    cur = ina.get('current_a')
    volt = ina.get('voltage_v')
    rpm = None
    if duty and vs and volt:
        try:
            rpm = virtual_speed.estimate(vs['coefficients'], duty, volt, cur)
        except Exception:
            rpm = None
    snap = (dec or {}).get('snapshot') or {}
    return dict(current_ma=core._r(cur * 1000 if cur is not None else None, 1), voltage_v=core._r(volt, 2),
                motor_c=core._r(ntc.get('temperature_c'), 1), ambient_c=core._r(bme.get('temperature_c'), 1),
                humidity=core._r(bme.get('humidity_percent'), 1),
                pressure_hpa=core._r(bme['pressure_pa'] / 100 if bme.get('pressure_pa') else None, 1),
                vibration=core._r((dec or {}).get('vib_now', snap.get('vib')), 2), rpm_est=core._r(rpm, 0))


class Worker(threading.Thread):
    daemon = True

    def __init__(self, live, control):
        super().__init__(name=type(self).__name__)
        self.live, self.control = live, control
        self.cmds = queue.Queue()
        self.stop_event = threading.Event()
        self.motor = dict(state='connecting', duty=0, monitored=False, calibrated=False, calibration=None)
        self.message = 'karta bağlanılıyor'
        self.last = {}
        self.dec = None
        self.dec_wall = 0.0
        self.next_pub = 0.0
        self.vs = None
        self.stop_gen = 0
        self.stop_wall = -10.0
        self.submit_lock = threading.RLock()
        self.urgent = threading.Event()
        self.urgent_estop = False
        self.stop_failed = None                  # set by the heartbeat thread: an unconfirmed stop ends the session
        self.cal_pending = None                  # stop_gen of an accepted calibration the worker has not started yet
        self.deferred = []                       # worker-owned: motion commands waiting for the next loop

    # ---- commands (called from HTTP threads) ----------------------------------
    def submit(self, action, duty=None, owner=None, cal_seconds=None):
        """Validate and queue a command.  Returns (ok, message).  Atomic against other submissions; `owner` (the
        PIN token) becomes the dead-man owner only if the motion command is accepted."""
        with self.submit_lock:
            return self._submit(action, duty, owner, cal_seconds)

    def invalidate_motion(self):
        """Every motion command queued so far is void (after any stop: user, safety, error, reboot)."""
        with self.submit_lock:
            self.stop_gen += 1

    def _submit(self, action, duty, owner, cal_seconds=None):
        if cal_seconds is not None and (type(cal_seconds) is not int or cal_seconds not in (30, 40, 60)):
            return False, 'Geçersiz kalibrasyon süresi'
        if getattr(self, 'virtual', None) and action not in ('stop', 'estop'):
            if not getattr(self, 'mixed', None):
                return False, 'Sanal ADXL panelinde motor kilitli'
            if action in ('start','speed') and duty == 0:
                return self._submit('stop', None, None)
            issue = self.virtual.issue()
            if issue:
                return False, issue
            if action == 'calibrate' and self.motor['duty']:
                return False, 'Önce motoru durdurun'
        st = self.motor['state']
        if action in ('stop', 'estop'):
            self.stop_gen += 1                   # every motion command queued before this stop is void
            if action == 'estop':
                self.stop_wall = time.monotonic()   # and no new motion for 1 s after an emergency stop
            self.cmds.put((action, None))
            self.urgent_estop = self.urgent_estop or action == 'estop'
            self.urgent.set()                    # the heartbeat thread applies it even if the worker is busy
            return True, 'acil durdurma gönderildi' if action == 'estop' else 'durdurma gönderildi'
        if st in ('connecting', 'error'):
            return False, 'kart hazır değil (%s)' % core.MOTOR_TR.get(st, st)
        if action in ('start', 'speed', 'calibrate') and time.monotonic() - self.stop_wall < 1.0:
            return False, 'acil durdurmadan hemen sonra: 1 s bekleyip tekrar deneyin'
        pending = self.cal_pending is not None and self.cal_pending == self.stop_gen
        if action in ('start', 'speed'):
            if st == 'calibrating' or pending:
                return False, 'kalibrasyon sürüyor: hız değiştirilemez'
            d, err = core.validate_duty(40 if duty is None else duty)
            if err:
                return False, err
            if d == 0:
                return self._submit('stop', None, None)
            if owner:
                self.control.take_control(owner)
            self.cmds.put(('speed', (d, self.stop_gen)))
            note = '' if d in core.MONITORED_DUTIES else ' (AI/kural izleme yalnız %40/60/80 hızlarında)'
            return True, 'motor %%%d%s' % (d, note)
        if action == 'calibrate':
            if st not in ('ready', 'running', 'replay') or pending:
                return False, 'kalibrasyon şimdi başlatılamaz'
            if owner:
                self.control.take_control(owner)
            self.cal_pending = self.stop_gen          # until the worker takes it: speed commands are refused
            seconds = cal_seconds if cal_seconds is not None else getattr(self, 'cal_s', CAL_S)
            self.cmds.put(('calibrate', (seconds, self.stop_gen)))
            return True, 'kalibrasyon başladı: 3 x %d s, motora dokunmayın' % seconds
        return False, 'bilinmeyen komut'

    def shutdown(self):
        self.stop_event.set()

    def publish(self, force=False):
        now = time.monotonic()
        if not force and now < self.next_pub:
            return
        self.next_pub = now + 1.0 / core.POINT_HZ
        fresh = self.dec if time.monotonic() - self.dec_wall <= 1.5 else None
        self.live.update(dict(self.motor), sensors_from(self.last, fresh, self.motor['duty'], self.vs), fresh,
                         ('ADXL SANAL · ' if getattr(self, 'virtual', None) else '') + self.message)


SCENARIO_TR = dict(healthy='Sağlıklı motor', overload='Aşırı yük', imbalance='Dengesizlik', encoder='Enkoder arızası')


class ReplayWorker(Worker):
    """Virtual motor from recorded sessions (no board, no motor).

    Each session ("scenario") is cut into its constant-speed segments (%40/60/80).  The commanded speed picks the
    recorded segment of that speed and plays it in real time from its start (the real speed-change transient is
    included), then loops over that speed's segments.  A speed that was never recorded plays the nearest recorded
    speed's sensor data without AI/rule monitoring (as on the real board).  Stop shows a stopped motor.
    Decisions were computed by the same v3.1 monitor with each session's evaluation reference calibration.
    """

    def __init__(self, live, control, session, baseline=None, speed=1.0, start_duty=40):
        super().__init__(live, control)
        self.session, self.baseline, self.speed = session, baseline, speed
        self.frames = []
        self.segments = {}                 # sid -> [(duty, start, end)]
        self.scenarios = []                # [(sid, class, base)]
        self.lock = threading.Lock()
        self.scn = None
        self.cmd_duty = start_duty
        self.pos = None
        self.seg_i = 0
        self.changed = True

    def prepare(self):
        from App.AI.tools import fazd_v3_hybrid_eval as E
        info = E.ctx()['info']
        self.frames = []
        for sid in [x.strip() for x in self.session.split(',') if x.strip()]:
            frames, base = self.prepare_one(sid)
            i0 = len(self.frames)
            self.frames += [(d, last, sid, base) for d, last in frames]
            segs = []
            for i in range(i0, len(self.frames)):
                duty = self.frames[i][0]['duty']
                if not duty:
                    continue
                if segs and segs[-1][0] == duty and segs[-1][2] == i:
                    segs[-1][2] = i + 1
                else:
                    segs.append([duty, i, i + 1])
            self.segments[sid] = [tuple(x) for x in segs if x[2] - x[1] >= 20]
            self.scenarios.append((sid, info[sid]['class'], base))
            self.message = 'sanal motor hazırlanıyor: %s hazır' % sid
            self.publish(True)
        self.scn = self.scenarios[0][0]
        self.motor.update(state='replay', calibrated=True)

    def scenario_list(self):
        return [dict(id=sid, cls=cls, name='%s (%s)' % (SCENARIO_TR.get(cls, cls), sid),
                     duties=sorted({d for d, _, _ in self.segments.get(sid, [])}))
                for sid, cls, _ in self.scenarios]

    def prepare_one(self, session):
        from App.AI.tools import fazd_v3_hybrid_eval as E
        info = E.ctx()['info']
        base = self.baseline
        if base is None:                     # same pairing as the offline evaluation, else nearest healthy recording
            base = E.ctx()['anyp'].get(session)
        if base is None:
            me = info[session]
            cand = [s for s, i in info.items() if s != session and i['class'] == 'healthy']
            cand.sort(key=lambda s: (info[s].get('setup') != me.get('setup'), info[s]['boot'] != me['boot'],
                                     abs(info[s]['start_us'] - me['start_us'])))
            base = cand[0]
        c = E.commission(base)
        if c['problems']:
            raise RuntimeError('kalibrasyon oturumu geçersiz: %s' % c['problems'])
        prior = json.loads(PRIOR.read_text())
        self.vs = E.ctx()['vs']
        mon = v31.make_monitor('v31', E.rules_excluding((base, session)), self.vs, prior, state=c['state'])
        samples, phases = E.session_samples(session)
        frames, last = [], {}
        k = 0
        samples.sort(key=lambda s: s['timestamp_us'])

        def on_dec(d):
            nonlocal k
            while k < len(samples) and samples[k]['timestamp_us'] <= d['t_us']:
                s = samples[k]
                if s['values'] and not s['status']:
                    last[s['sensor']] = s['values']
                k += 1
            d['vib_now'] = vib_ratio(mon, d['duty'])
            frames.append((d, {key: dict(v) for key, v in last.items()}))
        hybrid.feed(mon, samples, phases, True, on_decision=on_dec)
        return frames, base

    def submit(self, action, duty=None, owner=None, cal_seconds=None):
        if owner and action in ('start', 'speed'):
            self.control.take_control(owner)
        with self.lock:
            if action in ('stop', 'estop'):
                self.cmd_duty = 0
                self.changed = True
                return True, 'sanal motor durdu' if action == 'stop' else 'ACİL DURDURMA: sanal motor durdu'
            if action in ('start', 'speed'):
                d, err = core.validate_duty(40 if duty is None else duty)
                if err:
                    return False, err
                self.cmd_duty = d
                self.changed = True
                if d == 0:
                    return True, 'hız 0: sanal motor durdu'
                avail = sorted({x for x, _, _ in self.segments.get(self.scn, [])})
                if d in avail:
                    return True, 'sanal motor %%%d' % d
                near = min(avail, key=lambda x: abs(x - d)) if avail else None
                return True, 'sanal motor %%%d: bu hız kayıtta yok, en yakın kayıtlı hız %%%s verisi, AI izlemesi yok' \
                    % (d, near)
            if action == 'calibrate':
                return False, 'sanal motorda kalibrasyon yok (her kayıt kendi referansıyla izleniyor)'
            return False, 'bilinmeyen komut'

    def set_scenario(self, sid):
        with self.lock:
            if sid not in self.segments:
                return False, 'bilinmeyen senaryo'
            self.scn = sid
            self.changed = True
            cls = next(c for s, c, _ in self.scenarios if s == sid)
            return True, 'senaryo: %s (%s)' % (SCENARIO_TR.get(cls, cls), sid)

    def _step(self):
        """Next frame index for the commanded speed, or None while stopped."""
        with self.lock:
            if not self.cmd_duty:
                self.pos = None
                return None, 0
            segs = self.segments.get(self.scn) or []
            if not segs:
                return None, 0
            avail = sorted({d for d, _, _ in segs})
            play = self.cmd_duty if self.cmd_duty in avail else min(avail, key=lambda x: abs(x - self.cmd_duty))
            mine = [sg for sg in segs if sg[0] == play]
            if self.changed or self.pos is None:
                self.changed = False
                self.seg_i = 0
                self.pos = mine[0][1]
            seg = mine[self.seg_i % len(mine)]
            if self.pos >= seg[2]:                       # next recorded segment of this speed (loops)
                self.seg_i += 1
                seg = mine[self.seg_i % len(mine)]
                self.pos = seg[1]
            i = self.pos
            self.pos += 1
            return i, play

    def run(self):
        try:
            self.prepare()
        except Exception as exc:
            self.motor['state'] = 'error'
            self.message = 'kayıt yüklenemedi: %s' % exc
            self.publish(True)
            return
        while not self.stop_event.is_set():
            i, play = self._step()
            sid = self.scn
            cls = next(c for s, c, _ in self.scenarios if s == sid)
            base = next(b for s, _, b in self.scenarios if s == sid)
            self.motor.update(scenario=sid, scenario_name=SCENARIO_TR.get(cls, cls),
                              calibration='kayıt: %s (referans %s)' % (sid, base))
            if i is None:
                idle = {k: dict(v) for k, v in self.last.items() if k in (3, 4)}
                if 2 in self.last:
                    idle[2] = dict(self.last[2], current_a=0.002, power_w=0.0)
                self.last, self.dec = idle, None
                self.motor.update(duty=0, monitored=False)
                self.message = 'SANAL MOTOR (%s): duruyor' % SCENARIO_TR.get(cls, cls)
            else:
                d, last, _, _ = self.frames[i]
                exact = play == self.cmd_duty
                self.last = last
                self.dec, self.dec_wall = (d if exact else None), time.monotonic()
                self.motor.update(duty=self.cmd_duty, monitored=exact and play in core.MONITORED_DUTIES)
                self.message = 'SANAL MOTOR (%s, kayıt %s): %%%d%s - gerçek motor yok' % (
                    SCENARIO_TR.get(cls, cls), sid, self.cmd_duty,
                    '' if exact else ', kayıtta yok: %%%d verisi gösteriliyor' % play)
            self.publish(True)
            self.stop_event.wait(0.5 / self.speed)


def log_exc(what):
    import traceback
    print('[%s] %s:\n%s' % (time.strftime('%H:%M:%S'), what, traceback.format_exc()), file=sys.stderr, flush=True)


class I2CLock(Exception):
    pass


class StopFailed(Exception):
    pass


class BoardRebooted(Exception):
    pass


SLOW_RESET_S = 60.0                                      # after 3 failed resets: one more every minute
RESET_BUDGET_S = 120.0                                   # a session this long resets the I2C-lock reset budget


DEFAULT_PORT = '/dev/ttyUSB0'


def serial_port(port, candidates=None):
    """The USB-UART adapter is /dev/ttyUSB0 on the bench, but enumerates as ttyUSB1.. when another USB serial
    device came first: with the default port missing and exactly one /dev/ttyUSB* present, that one is used.
    An explicit --port-uart is never changed (ttyACM = ST-Link is never picked)."""
    if port != DEFAULT_PORT or Path(port).exists():
        return port
    import glob
    found = sorted(glob.glob('/dev/ttyUSB*') if candidates is None else candidates)
    return found[0] if len(found) == 1 else port


class RealWorker(Worker):
    """Single UART owner: acquisition, v3.1 monitor, calibration and motor commands (fazd_v3_live pattern)."""

    def __init__(self, live, control, port=DEFAULT_PORT, db=None, use_calibration=True, cal_s=CAL_S,
                 client_factory=None, calibration_file=None, rules=None, board_reset=None):
        super().__init__(live, control)
        self.port = port
        # how an I2C lock is cleared: the real board via ST-Link; an emulated board passes its own reset so
        # that a real board left on the ST-Link is never reset by an emulator session
        self.board_reset = board_reset
        self.db = Path(db or DATA / 'live.sqlite')
        self.use_calibration = use_calibration
        self.cal_s = cal_s
        self.client_factory = client_factory
        self.lock = threading.RLock()
        self.calibration_file = Path(calibration_file or CALIBRATION)
        self.rules = rules
        self.resets = 0
        self.cal_state = None
        self.calibration_error = None
        if use_calibration and self.calibration_file.exists():
            try:
                saved = calibration_store.load(self.calibration_file)
                self.cal_state = saved['state']
                self.motor.update(calibrated=True, calibration=saved.get('saved'))
            except (OSError, ValueError) as exc:
                self.calibration_error = 'kayıtlı kalibrasyon geçersiz: yeniden kalibre edin (%s)' % exc

    # ---- helpers ---------------------------------------------------------------
    def _client(self):
        if self.client_factory:
            return self.client_factory()
        from App.PC import DeviceClient
        self.db.parent.mkdir(parents=True, exist_ok=True)
        return DeviceClient(serial_port(self.port), str(self.db), 'motorscope-app', 'motor', 'bench:v2',
                            discovery_timeout=10)

    def _set_duty(self, client, duty):
        """Speed change while running = DUTY only (CLEAR would disarm the running motor); CLEAR only a FAULT."""
        from App.AI.tools.fazd_live_console import set_duty
        if duty and client.state == 3:
            client.request('clear')
        gen = self.stop_gen
        # a stop submitted meanwhile (or the commanding app gone) ends the retries: the caller then stops the motor
        if not set_duty(client, duty, abort=lambda: self.urgent.is_set() or self.stop_gen != gen or
                        self.control.keepalive_lost(self._keepalive_limit())):
            raise RuntimeError('motor komutu kabul edilmedi')

    def _stop_motor(self, client, estop=False, invalidate=True):
        """STOP (or ESTOP) must be confirmed; otherwise raise: the session ends, the client is closed, the
        heartbeat stops and the firmware faults the motor within 500 ms."""
        if invalidate:                           # user stops were already counted when submitted
            self.invalidate_motion()
            self.deferred.clear()
        ok = False
        for op in (('estop',) if estop else ()) + ('stop',):
            for _ in range(2):
                try:
                    client.request(op, timeout=1)
                    ok = True
                    break
                except Exception as exc:
                    self.message = 'durdurma hatası (%s): %s' % (op, exc)
            if ok:
                break
        self.motor.update(duty=0, monitored=False, state='ready' if self.motor['state'] != 'error' else 'error')
        self.phase_on = False
        self.cal = None
        self.ramp = None
        self.low_current_since = None
        if not ok:
            raise StopFailed(self.message)

    def run(self):
        try:                                     # models first: the UART must be polled once acquisition runs
            from App.AI.tools.fazd_v3_live import fit_rules, warm_up
            self.vs = self.vs or virtual_speed.load(VS)
            self.rules = self.rules or fit_rules()
            self.prior = json.loads(PRIOR.read_text())
            warm_up()                            # scipy is imported now, not in the middle of a calibration
        except Exception as exc:
            self.motor.update(state='error')
            self.message = 'model yüklenemedi: %s' % exc
            self.publish(True)
            return
        while not self.stop_event.is_set():
            try:
                with self._client() as client:
                    self.stop_failed = self.cal_pending = None
                    hb_stop = self._start_heartbeat(client)
                    try:
                        with self.lock:
                            self.session_started = time.monotonic()
                            self.session(client)
                    finally:
                        hb_stop.set()
                        self.lock.acquire()
                        if getattr(self, 'con', None) is not None:
                            self.con.close()
                            self.con = None
                        try:
                            self._stop_motor(client)
                        except StopFailed:
                            pass                         # closing the client stops the heartbeat -> board FAULT
                        try:
                            client.request('stopacq', timeout=1)
                        except Exception:
                            pass
                        finally:
                            self.lock.release()
            except BoardRebooted:
                self.motor.update(state='connecting', duty=0, monitored=False)
                self.message = 'kart yeniden başladı (motor durdu): yeniden bağlanılıyor'
                self.publish(True)
                self.stop_event.wait(1.0)
            except (I2CLock, TimeoutError, OSError, StopFailed) as exc:
                log_exc('kart oturumu bitti')
                self.motor.update(state='error', duty=0, monitored=False)
                what = ('I2C hattı kilitlendi (%s)' % exc if isinstance(exc, I2CLock) else
                        'durdurma onaylanmadı: bağlantı kesildi, kart heartbeat yokluğunda motoru durdurur'
                        if isinstance(exc, StopFailed) else 'kart cevap vermiyor: %s' % exc)
                if time.monotonic() - getattr(self, 'session_started', 0.0) > RESET_BUDGET_S:
                    self.resets = 0                  # the last reset helped: a new lock hours later gets 3 again
                # the firmware recovers a stuck I2C1 itself (AppBoardBusService: 9 SCL clocks + STOP + re-init);
                # a lock that outlives it (or the November fallback firmware, which has no recovery) is cleared by
                # an MCU reset: 3 quick resets, then one every SLOW_RESET_S (the cable may have been fixed since)
                driver = 'DRIVER_ERROR' in str(exc)
                if (isinstance(exc, I2CLock) or driver) and self._may_reset():
                    self._reset_board('motor sürücüsü hata durumunda kaldı (STOP bile reddedildi)' if driver
                                      else what)
                else:
                    self.message = '%s - USB kablosunu ve sensör kablolarını kontrol edin; 5 s sonra tekrar' % what
                    self.publish(True)
                self.stop_event.wait(5.0)
            except Exception as exc:          # never leave the loop silently
                log_exc('sunucu hatası')
                self.motor.update(state='error', duty=0, monitored=False)
                if 'DRIVER_ERROR' in str(exc) and self._may_reset():
                    # the board refuses even STOP: its driver is stuck (EN pins are already low, the motor is
                    # stopped); only a board reset re-initialises TIM1/BTS7960
                    self._reset_board('motor sürücüsü hata durumunda kaldı (STOP bile reddedildi)')
                else:
                    self.message = 'sunucu hatası: %s' % exc
                    self.publish(True)
                self.stop_event.wait(5.0)

    def _may_reset(self):
        if getattr(self, 'virtual', None):
            return False
        return self.resets < 3 or time.monotonic() - getattr(self, 'last_reset', 0.0) > SLOW_RESET_S

    def _reset_board(self, what):
        from App.AI.tools.fazd_v3_live import stlink_reset
        self.resets += 1
        self.last_reset = time.monotonic()
        self.message = '%s - motor durduruldu, kart resetleniyor (%d%s)' % (
            what, self.resets, '/3' if self.resets <= 3 else ', 60 s arayla')
        self.publish(True)
        (self.board_reset or stlink_reset)()

    def _keepalive_limit(self):
        return core.CAL_KEEPALIVE_S if self.cal else core.KEEPALIVE_S

    def _start_heartbeat(self, client):
        """The board faults the motor if no heartbeat arrives for 500 ms.  The worker loop can be busy for a
        while (monitor windows, HTTP load in the same process), so a small thread keeps polling the client
        (= sends the heartbeat) whenever the worker has not polled for 50 ms.  All client access is under
        self.lock; the worker releases it only while it processes samples."""
        stop = threading.Event()
        orig = client.poll
        self.last_poll = time.monotonic()

        def poll(seconds=0):
            self.last_poll = time.monotonic()
            return orig(seconds)
        client.poll = poll

        worker_ident = threading.get_ident()

        def beat():
            warned = 0.0
            while not stop.wait(0.02):
                gap = time.monotonic() - self.last_poll
                if gap < 0.05:
                    continue
                if gap > 0.3 and time.monotonic() - warned > 5:      # diagnosis: what blocks the UART loop?
                    import traceback
                    warned = time.monotonic()
                    frame = sys._current_frames().get(worker_ident)
                    print('[%s] UYARI: %.0f ms poll yok; işçi şurada:\n%s' % (
                        time.strftime('%H:%M:%S'), gap * 1e3, ''.join(traceback.format_stack(frame)[-4:])
                        if frame else '?'), file=sys.stderr, flush=True)
                if self.lock.acquire(timeout=0.05):
                    try:
                        if stop.is_set():
                            continue
                        limit = self._keepalive_limit()
                        lost = self.motor['duty'] > 0 and self.control.keepalive_lost(limit)
                        stale = (self.motor['duty'] > 0 and getattr(self, 'mixed', None)
                                 and self.virtual.issue())
                        if self.urgent.is_set() or lost or stale:
                            estop, self.urgent_estop = self.urgent_estop, False
                            self.urgent.clear()
                            self._stop_motor(client, estop=estop)
                            if stale:
                                self.message = stale + ' • motor durduruldu'
                                self.publish(True)
                            if lost:
                                self.message = 'kontrol eden uygulama bağlantısı koptu (%g s): motor güvenlik ' \
                                    'için durduruldu' % limit
                                self.publish(True)
                        client.poll(0.01)                    # several loop rounds: queued frames go out too
                    except StopFailed as exc:
                        # the motor may still run: stop sending heartbeats at once (the board then faults the
                        # motor within 500 ms) and let the worker end the session
                        self.stop_failed = str(exc) or 'durdurma onaylanmadı'
                        stop.set()
                        log_exc('heartbeat: durdurma onaylanmadı')
                    except Exception:
                        if time.monotonic() - warned > 5:
                            warned = time.monotonic()
                            log_exc('heartbeat poll hatası')
                    finally:
                        self.lock.release()
        threading.Thread(target=beat, daemon=True, name='board-heartbeat').start()
        return stop

    def session(self, client):
        from App.AI.tools.fazd_live_console import pump
        virtual = getattr(self, 'virtual', None)
        if virtual:
            virtual.reset()
        else:
            client.request('clear')
        try:
            # A latched ESTOP rejects SET even if the mask is already correct.
            # Read the existing mask without clearing the stop or arming the motor.
            if not (virtual and hasattr(client, 'configuration') and
                    client.configuration()['configuration']['sensor_mask'] == 15):
                client.configure('sensor_mask', 15)
        except Exception:
            client.request('stopacq')
            pump(client, 0.5)
            client.configure('sensor_mask', 15)
        client.request('start')
        pump(client, 1.0)
        try:                                             # live DB is throw-away: no fsync per sample
            if not virtual:
                client.gateway.store.db.execute('PRAGMA synchronous=OFF')
        except Exception:
            pass
        con = self.con = sqlite3.connect(client.database, timeout=0.1)
        boot = client.boot
        device = client.gateway.store.device_id
        last_rec = con.execute('select coalesce(max(record),0) from samples where device=? and boot=?',
                               (device, boot)).fetchone()[0]
        self.mon = v31.make_monitor('v31', self.rules, self.vs, self.prior, use_encoder=False, state=self.cal_state) \
            if self.cal_state else None
        self.phase_on, self.cal = False, None
        self.latest_t = 0
        seen = {k: time.monotonic() for k in I2C}
        next_status = 0.0
        self.motor.update(state='ready', duty=0, monitored=False)
        self.message = self.calibration_error or ('hazır' + ('' if self.mon else ': önce kalibrasyon yapın (3 x %d s)' % self.cal_s))
        if virtual:
            self.ramp = None
            self.low_current_since = None
            self.message = ('Gerçek motor • hazır' if self.mon else 'Gerçek motor • önce kalibrasyon') if self.mixed else 'Sanal ADXL • motor kilitli'
        while not self.stop_event.is_set():
            if self.stop_failed:                         # heartbeat thread could not confirm a stop: no more polls
                raise StopFailed(self.stop_failed)
            if virtual:
                virtual.pump(client)
            client.poll(0.02)                            # also sends the board heartbeat while armed
            try:                                         # bounded: the heartbeat must go out every <500 ms
                rows = con.execute('select record,sensor,flags,timestamp_us,sensor_sequence,status,v0,v1,v2 from '
                                   'samples where device=? and boot=? and record>? order by record limit 300',
                                   (device, boot, last_rec)).fetchall()
            except sqlite3.OperationalError:             # gateway holds the write lock: next round
                rows = []
            now = time.monotonic()
            failure = None
            self.lock.release()                          # heartbeat thread may poll while we compute
            try:
                for row in rows:
                    last_rec = row[0]
                    s = hybrid.sample_from_row(boot, row)
                    if virtual:
                        virtual.observe(s)
                        if self.mixed and self.motor['duty']:
                            failure = failure or virtual.issue()
                    self.latest_t = max(self.latest_t, s['timestamp_us'])
                    if s['values'] and not s['status']:
                        self.last[s['sensor']] = s['values']
                        seen[s['sensor']] = now
                    self._feed(s)
            finally:
                self.lock.acquire()
            if self.stop_failed:
                raise StopFailed(self.stop_failed)
            client.poll(0)
            if client.boot != boot:                      # board restarted (power dip, watchdog, reset button)
                raise BoardRebooted()
            if virtual and self.mixed:
                failure = failure or virtual.issue()
                if self.motor['duty'] >= 40 and not virtual.motor_current_present():
                    if self.low_current_since is None:
                        self.low_current_since = now
                    elif now - self.low_current_since >= 1.2:
                        failure = failure or 'Motor akımı 15 mA altında, bağlantıyı kontrol edin'
                else:
                    self.low_current_since = None
                if failure and (self.motor['duty'] or self.ramp):
                    self._stop_motor(client)
                    self.message = failure + ' • motor durduruldu'
                if self.ramp and now >= self.ramp[0] and not virtual.motor_current_present():
                    self._stop_motor(client)
                    self.message = 'Hız geçişinde motor akımı yok'
                if self.ramp and now >= self.ramp[0]:
                    _, target, generation = self.ramp
                    self.ramp = None
                    if generation == self.stop_gen and self.cmds.empty() and not self.deferred:
                        self.deferred.append(('speed', (target, generation)))
            self._commands(client)                       # after the samples already received (phase boundary)
            if sum(now - seen[k] > 3.0 for k in I2C) >= 2:
                raise I2CLock(', '.join(hybrid.SENSOR_NAMES[k] for k in I2C if now - seen[k] > 3.0))
            running = self.motor['duty'] > 0
            limit = self._keepalive_limit()
            if running and self.control.keepalive_lost(limit):
                self._stop_motor(client)
                self.message = 'kontrol eden uygulama bağlantısı koptu (%g s): motor güvenlik için durduruldu' \
                    % limit
                self.publish(True)
            if self.cal and now >= self.cal['until']:
                if not self.cal.get('transition') and commissioning.wait_for_phase(
                        self.cal['mon'], self.motor['duty'], now, self.cal['until'], self.cal['seconds']):
                    self.message = 'KALİBRASYON %%%d: ölçüm pencereleri tamamlanıyor (en fazla %g s ek)' % (
                        self.motor['duty'], commissioning.EXTRA_SECONDS)
                else:
                    self._calibration_step(client)
            if now >= next_status:
                next_status = now + 0.5
                st = client.status()
                if st['state_name'] == 'FAULTED' and running:
                    self._stop_motor(client)
                    self.message = 'kart FAULT (%s): motor durduruldu; tekrar başlatabilirsiniz' % st['faults']
                    self.publish(True)
            self.publish()

    # ---- monitor feeding ---------------------------------------------------------
    def _feed(self, s):
        """Samples go to the calibration monitor, or to the monitor only while a monitored speed runs."""
        # runs WITHOUT the lock: the heartbeat thread may stop the motor meanwhile (self.cal -> None); read once
        cal = self.cal
        mon = cal['mon'] if cal else (self.mon if self.phase_on else None)
        if mon is None:
            return
        if cal and cal.get('transition'):
            return  # intermediate ramp speeds must never enter a reference
        if getattr(self, 'mixed', None) and s['sensor'] == 1:
            # Strip only the UART source bit on the AI copy. Keep GAP, error,
            # unknown flags and the original persisted sample unchanged.
            if not s['flags'] & 8:
                return
            s = dict(s, flags=s['flags'] & ~8)
        mon.push(s)
        t = mon.pipe.latest_us
        for dec in hybrid.advance(mon):                  # same tick clock as the offline evaluation
            if not cal:
                dec['vib_now'] = vib_ratio(mon, dec['duty'])
                if t - getattr(self, 'phase_t', 0) < 15_000_000 and dec.get('quality'):
                    # the first 10 s window of a new speed phase does not exist yet: not a data-stream problem
                    dec['quality'] = [q for q in dec['quality'] if q[0] != 'windows']
                self.dec, self.dec_wall = dec, time.monotonic()

    def _begin(self, mon, duty, monitoring):
        """New phase at the board's newest sample time (not the monitor's last one, which is stale after a stop)."""
        self.phase_t = max(self.latest_t, mon.pipe.latest_us or 0)
        pipe = mon.pipe
        if pipe.first_us is not None and self.phase_t - (pipe.latest_us or 0) > 200_000:
            # the monitor was not fed while the motor stood still: its sensor-health history is stale, so a quick
            # restart (< 3 s) would see the 1 Hz BME280 as "no data" for one tick -> start a fresh history
            pipe.first_us = self.phase_t
            for h in pipe.health.values():
                h.clear()
        mon.begin_phase(duty, self.phase_t, monitoring)
        mon.next_tick = None

    def _commands(self, client):
        """Stops first (all of them), then at most one motion command per loop; motion commands queued before a
        stop are dropped; transitions are re-validated here (HTTP validation is only a first check)."""
        items, self.deferred = self.deferred, []         # older deferred commands keep their place
        while True:
            try:
                items.append(self.cmds.get_nowait())
            except queue.Empty:
                break
        if not items:
            return
        try:
            self._run_commands(client, items)
        finally:
            self.publish(True)                           # the app sees the result at once

    def _run_commands(self, client, items):
        stops = [a for a, _ in items if a in ('stop', 'estop')]
        motion = [(a, arg) for a, arg in items if a not in ('stop', 'estop') and arg[1] == self.stop_gen]
        try:
            if stops:
                self.urgent.clear()
                self.urgent_estop = False                # handled here: a later dead-man stop is a plain STOP
                self._stop_motor(client, estop='estop' in stops, invalidate=False)
                self.message = 'ACİL DURDURMA yapıldı' if 'estop' in stops else 'motor durduruldu'
            if not motion:
                return
            self.deferred = motion[1:]                   # keep order: the rest waits for the next loop
            action, (arg, gen) = motion[0]
            if action == 'calibrate':
                self.cal_pending = None                  # taken (started below, or dropped)
            if gen != self.stop_gen:                     # a stop arrived meanwhile
                return
            if self.control.keepalive_lost(self._keepalive_limit()):   # the commanding app is already gone
                self.message = 'komut uygulanmadı: kontrol eden uygulama bağlantısı yok'
                return
            if getattr(self, 'mixed', None):
                problem = self.virtual.issue()
                if problem:
                    self._stop_motor(client)
                    self.message = problem
                    return
                self.ramp = None
                if action == 'speed':
                    current = self.motor['duty']
                    step = current + 10 if current >= 40 else 40
                    if arg > step:
                        self.ramp = (time.monotonic()+.8, arg, gen)
                        arg = step
                elif action == 'calibrate':
                    if self.motor['duty']:
                        self._stop_motor(client)
                        self.message = 'Durduruldu, kalibrasyonu tekrar seçin'
                        return
                    from App.Server.virtual_adxl import Settings
                    self.motor['state'] = 'calibrating'
                    self.virtual.set(Settings())
            if action == 'speed':
                if self.cal:
                    return
                self._set_duty(client, arg)
                self.motor.update(state='running', duty=arg)
                self.dec = None
                if self.mon is not None and arg in core.MONITORED_DUTIES:
                    self._begin(self.mon, arg, True)
                    self.phase_on = True
                else:
                    self.phase_on = False
                self.motor['monitored'] = self.phase_on
                self.message = 'motor %%%d' % arg + ('' if self.phase_on else (
                    ': izleme için önce kalibrasyon' if self.mon is None else ': bu hızda yalnız sensör değerleri'))
            elif action == 'calibrate':
                if self.cal:
                    return                               # already calibrating: ignore the duplicate
                mon = v31.make_monitor('v31', self.rules, self.vs, self.prior, use_encoder=False)
                self.cal = dict(mon=mon, steps=list(core.MONITORED_DUTIES), until=0.0, generation=gen, seconds=arg if arg is not None else self.cal_s)
                self.phase_on = False
                self.dec = None
                self._calibration_step(client)
        except StopFailed:
            raise
        except Exception as exc:
            log_exc('komut hatası')
            self.message = 'komut hatası (%s): motor durduruldu' % exc
            self._stop_motor(client)

    def _calibration_step(self, client):
        cal = self.cal
        if cal['steps']:
            d = cal['steps'][0]
            if getattr(self, 'mixed', None):
                problem = self.virtual.issue()
                current = self.motor['duty']
                if current and not self.virtual.motor_current_present():
                    problem = 'Kalibrasyon sırasında motor akımı yok'
                if problem or self.urgent.is_set() or self.stop_gen != cal['generation']:
                    self._stop_motor(client)
                    self.message = problem or 'Kalibrasyon iptal edildi'
                    return
                if current and d > current + 10:
                    step = current + 10
                    self._set_duty(client, step)
                    cal.update(transition=True, until=time.monotonic()+1.0)
                    self.motor.update(state='calibrating', duty=step, monitored=False)
                    self.message = 'Kalibrasyon geçişi %%%d' % step
                    return
                cal['transition'] = False
            cal['steps'].pop(0)
            self._begin(cal['mon'], d, False)
            self._set_duty(client, d)
            cal['until'] = time.monotonic() + cal['seconds']
            self.motor.update(state='calibrating', duty=d, monitored=False)
            self.message = 'KALİBRASYON %%%d (%d/3) - motora dokunmayın' % (d, 3 - len(cal['steps']))
            return
        self.cal = None
        self._stop_motor(client)                         # first: the fit below takes a while
        problems = cal['mon'].finish_commissioning()
        if problems:
            self.message = 'kalibrasyon geçersiz: %s' % '; '.join(problems)
            return
        state = cal['mon'].export_state()
        saved = time.strftime('%Y-%m-%d %H:%M')
        self.calibration_file.parent.mkdir(parents=True, exist_ok=True)
        document = dict(saved=saved, state=state, seconds_per_duty=cal['seconds'])
        if getattr(self, 'mixed', None):
            document['source'] = 'virtual-adxl'
            document['windows'] = {str(d): sum(r['pwm_percent'] == d for r in cal['mon'].comm_recs)
                                   for d in core.MONITORED_DUTIES}
        calibration_store.save(self.calibration_file, document)
        self.mon, self.cal_state = cal['mon'], state
        self.calibration_error = None
        self.motor.update(calibrated=True, calibration=saved)
        self.message = 'kalibrasyon tamam (%s): motoru %%40/60/80 ile başlatın' % saved

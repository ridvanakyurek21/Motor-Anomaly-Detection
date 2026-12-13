"""MotorScope server core: live ring buffer, alarm episodes, PIN/token and motor safety rules.

No accounts and no history: everything lives in memory for the running server (last ~10 min of points).
"""
import hashlib
import hmac
import json
import os
import secrets
import threading
import time
from collections import deque

from App.AI.fazd_v3 import hybrid

POINT_HZ = 2
BUFFER_S = 600
MONITORED_DUTIES = (40, 60, 80)
MAX_DUTY = 100
KEEPALIVE_S = 15.0           # the motor runs only while a controlling client polls with its token.  Measured over the
                             # Cloudflare quick tunnel: keep-alive polls <= 1 s apart, but re-opening a connection
                             # once took 10.5 s; 5 s stopped the motor twice in 5 min.  The board itself stops the
                             # motor within 0.5 s if the server/PC dies; ESTOP is always available.
CAL_KEEPALIVE_S = 20.0       # calibration (self-ending, ~90 s)
TOKEN_S = 600.0
PIN_TRIES = 5
PIN_LOCK_S = 60.0
ALARM_CLEAR_S = 3.0

STATUS_TR = dict(normal='NORMAL', suspect='OLASI', anomaly='ANOMALİ', idle='İZLEME YOK')
MOTOR_TR = dict(connecting='BAĞLANIYOR', ready='HAZIR', running='ÇALIŞIYOR', calibrating='KALİBRASYON',
                error='HATA', replay='KAYIT OYNATMA')


def label_tr(k):
    if k.startswith('ai:'):
        return 'AI: ' + hybrid.AI_CATEGORY_TR.get(k[3:], k[3:])
    return hybrid.LABEL_TR.get(k, k)


def _r(v, n=2):
    return None if v is None else round(float(v), n)


class Live:
    """Thread-safe store of the newest packet and a ring buffer of chart points."""

    def __init__(self, buffer_s=BUFFER_S):
        self.lock = threading.Lock()
        self.run = secrets.token_hex(4)          # per server run: the app notices a restart even if seq grew past it
        self.points = deque(maxlen=int(buffer_s * POINT_HZ))
        self.seq = 0
        self.current = dict(seq=0, status='idle', status_tr=STATUS_TR['idle'], motor=dict(state='connecting',
                            state_tr=MOTOR_TR['connecting'], duty=0, monitored=False, calibrated=False,
                            calibration=None), sensors={}, labels=[],
                            reasons=[], hints=[], ai=None, quality=[], message='sunucu başlıyor')
        self.alarms = Alarms()

    def update(self, motor, sensors, dec=None, message=None, wall=None):
        """motor: dict(state, duty, monitored); sensors: dict; dec: v3.1 decision or None."""
        wall = time.time() if wall is None else wall
        if dec is not None and motor.get('monitored'):
            status = dec['status']
            labels = [dict(code=k, name=label_tr(k)) for k in dec['labels'] + dec['ai_labels']]
            reasons = [dict(code=k, text=v) for k, v in dec['reasons'].items() if v]
            hints = [dict(code=k, name=label_tr(k), text=v) for k, v in (dec.get('hints') or {}).items()]
            suspect = [dict(code=k, name=label_tr(k)) for k in dec.get('suspect') or []]
            ai = dict(pct=_r(dec['ai']['pct'], 0), partial=bool(dec['ai'].get('partial')),
                      top=[t['text'] for t in (dec['ai'].get('top') or [])][:3]) if dec.get('ai') else None
            quality = [dict(code=c, text=t) for c, t in dec.get('quality') or []]
        else:
            status, labels, reasons, hints, suspect, ai, quality = 'idle', [], [], [], [], None, []
        with self.lock:
            self.seq += 1
            pkt = dict(seq=self.seq, t=int(wall * 1000), status=status, status_tr=STATUS_TR[status],
                       motor=dict(motor, state_tr=MOTOR_TR.get(motor['state'], motor['state'])),
                       sensors=sensors, labels=labels, reasons=reasons, hints=hints, suspect=suspect, ai=ai,
                       quality=quality, message=message)
            self.current = pkt
            self.points.append(dict(seq=self.seq, t=pkt['t'], status=status, duty=motor.get('duty', 0),
                                    ai=ai['pct'] if ai else None, **{k: sensors.get(k) for k in
                                    ('current_ma', 'voltage_v', 'motor_c', 'ambient_c', 'humidity', 'vibration',
                                     'rpm_est')}))
            self.alarms.update(pkt)
            return pkt

    def alarm_list(self):
        with self.lock:
            return self.alarms.list()

    def snapshot(self, since=0):
        with self.lock:
            pts = [p for p in self.points if p['seq'] > since] if since else list(self.points)
            return dict(run=self.run, current=self.current, points=pts, alarm_active=self.alarms.active_brief())


class Alarms:
    """Red anomaly episodes of this server run (start/end, names, first reason)."""

    def __init__(self, keep=200):
        self.episodes = deque(maxlen=keep)
        self.open = None
        self.last_red = None
        self.n = 0

    def update(self, pkt):
        t = pkt['t'] / 1000
        if pkt['status'] == 'anomaly':
            self.last_red = t
            names = [lab['name'] for lab in pkt['labels']]
            if self.open is None:
                self.n += 1
                self.open = dict(id=self.n, start=pkt['t'], end=None, names=names, reason=None,
                                 duty=pkt['motor'].get('duty'), max_ai=None, active=True)
                self.episodes.appendleft(self.open)
            ep = self.open
            ep['names'] = list(dict.fromkeys(ep['names'] + names))
            if not ep['reason'] and pkt['reasons']:
                ep['reason'] = pkt['reasons'][0]['text']
            if pkt['ai'] and pkt['ai']['pct'] is not None:
                ep['max_ai'] = max(ep['max_ai'] or 0, pkt['ai']['pct'])
            ep['last'] = pkt['t']
        elif self.open is not None and (self.last_red is None or t - self.last_red >= ALARM_CLEAR_S):
            self.open['end'] = self.open.get('last', pkt['t'])
            self.open['active'] = False
            self.open = None

    def active_brief(self):
        return None if self.open is None else dict(id=self.open['id'], names=self.open['names'])

    def list(self):
        return [dict(e) for e in self.episodes]


class Control:
    """PIN -> short-lived token; motor keep-alive (dead man).  Stop / emergency stop never need a PIN."""

    def __init__(self, pin_file, pin=None, clock=time.monotonic):
        self.clock = clock
        self.lock = threading.Lock()
        self.tokens = {}
        self.fails = 0
        self.locked_until = 0.0
        self.last_keepalive = None
        self.owner = None                        # token that last started / changed the motor
        self.pin_file = pin_file
        self.generated_pin = None
        if pin:
            self._store(pin)
        elif not os.path.exists(pin_file):
            self.generated_pin = '%06d' % secrets.randbelow(10 ** 6)
            self._store(self.generated_pin)
        with open(pin_file) as f:
            self.rec = json.load(f)

    def _store(self, pin):
        if not (str(pin).isdigit() and 4 <= len(str(pin)) <= 8):
            raise ValueError('PIN 4-8 haneli rakam olmalı')
        salt = secrets.token_hex(8)
        os.makedirs(os.path.dirname(self.pin_file) or '.', exist_ok=True)
        with open(self.pin_file, 'w') as f:
            json.dump(dict(salt=salt, hash=hashlib.sha256((salt + str(pin)).encode()).hexdigest()), f)
        os.chmod(self.pin_file, 0o600)

    def login(self, pin):
        """Returns (token, None) or (None, error text)."""
        with self.lock:
            now = self.clock()
            if now < self.locked_until:
                return None, 'çok fazla yanlış deneme: %d s bekleyin' % (self.locked_until - now + 0.999)
            h = hashlib.sha256((self.rec['salt'] + str(pin)).encode()).hexdigest()
            if not hmac.compare_digest(h, self.rec['hash']):
                self.fails += 1
                if self.fails >= PIN_TRIES:
                    self.fails, self.locked_until = 0, now + PIN_LOCK_S
                return None, 'PIN yanlış'
            self.fails = 0
            tok = secrets.token_urlsafe(24)
            self.tokens = {k: v for k, v in self.tokens.items() if v > now}
            self.tokens[tok] = now + TOKEN_S
            return tok, None

    def check(self, token, keepalive=True):
        """Valid token -> True (sliding expiry); a valid poll also counts as motor keep-alive."""
        if not token:
            return False
        with self.lock:
            now = self.clock()
            exp = self.tokens.get(token)
            if exp is None or exp <= now:
                self.tokens.pop(token, None)
                return False
            self.tokens[token] = now + TOKEN_S
            if keepalive and token == self.owner:
                self.last_keepalive = now
            return True

    def take_control(self, token):
        """The client that commands the motor becomes the one whose polls keep it running (dead man)."""
        with self.lock:
            if token in self.tokens:
                self.owner = token
                self.last_keepalive = self.clock()

    def keepalive_lost(self, limit=None):
        with self.lock:
            return self.last_keepalive is None or self.clock() - self.last_keepalive > (limit or KEEPALIVE_S)


def validate_duty(duty):
    """-> (int duty, None) or (None, error)."""
    if isinstance(duty, bool):
        return None, 'hız sayı olmalı'
    try:
        d = int(round(float(duty)))
    except (TypeError, ValueError, OverflowError):     # None, 'abc', NaN, +-Infinity
        return None, 'hız sayı olmalı'
    if not 0 <= d <= MAX_DUTY:
        return None, 'hız 0-%d %% olmalı' % MAX_DUTY
    return d, None

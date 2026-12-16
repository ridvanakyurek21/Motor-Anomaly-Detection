"""Local demonstration source. Only board-returned, marked samples drive the scope."""
import math
import random
import struct
import threading
import time
from collections import deque
from pathlib import Path

from fastapi import HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware


class Settings(BaseModel):
    amplitude: int = Field(default=6, ge=0, le=180, strict=True)
    frequency: int = Field(default=12, ge=1, le=40, strict=True)
    impulse: bool = False


class Source:
    def __init__(self):
        self.lock = threading.Lock()
        self.settings = Settings()
        self.phase = self.kick = 0
        self.rng = random.Random(345)
        self.reset()

    def reset(self):
        with self.lock:
            self.samples = deque(maxlen=400)
            self.last = self.due = self.sent = self.received = self.gaps = 0
            self.kick = 0
            self.real = {}

    def set(self, settings):
        with self.lock:
            self.settings = settings
            self.kick = 30 if settings.impulse else 0

    def batch(self, boot):
        raw = []
        for _ in range(10):
            p = self.phase
            a = self.settings.amplitude
            shock = 0
            if self.kick:
                t = 30 - self.kick
                shock = 230 * math.exp(-t / 7) * math.cos(1.4 * t)
                self.kick -= 1
            xyz = (a*math.sin(p) + shock, 0.65*a*math.cos(p) - shock/2,
                   256 + 0.38*a*math.sin(p+0.8) + shock/3)
            raw.extend(round(v + self.rng.gauss(0, 1.1)) for v in xyz)
            self.phase = (p + math.tau*self.settings.frequency/100) % math.tau
        return struct.pack('<4BI30h', 1, 3, 10, 0, boot, *raw)

    def pump(self, client):
        now = time.monotonic()
        g = client.gateway
        if now < self.due or not g.endpoint or g.pending_commands or g.pending_ack is not None:
            return
        with self.lock:
            if g.endpoint.send(self.batch(client.boot)) is not None:
                self.sent += 10
                self.due = max(self.due + .1, now - .1)

    def observe(self, s):
        with self.lock:
            if s['sensor'] != 1:
                self.real[s['sensor']] = (time.monotonic(), s['values'])
            elif s['flags'] & 8 and not s['status']:
                self.samples.append([s['timestamp_us'], *s['raw_values']])
                self.last = time.monotonic()
                self.received += 1
                self.gaps += bool(s['flags'] & 2)

    def motor_current_present(self):
        with self.lock:
            _, ina = self.real.get(2, (0, None))
            return bool(ina and ina['current_a'] >= .015)

    def issue(self):
        with self.lock:
            now = time.monotonic()
            if not self.fresh():
                return 'Sanal ADXL akışı yok'
            for k, age in ((2,.5),(3,1),(4,3)):
                t, v = self.real.get(k, (0,None))
                if not v or now-t > age:
                    return f'Sensör {k} hatalı veya eski'
                if k == 2 and (not 10.5 <= v['voltage_v'] <= 13.5 or abs(v['current_a']) > .35):
                    return 'Besleme veya akım sınır dışında'
                if k == 3 and v['temperature_c'] >= 60:
                    return 'Motor sıcaklığı yüksek'
        return None

    def fresh(self):
        return bool(self.last and time.monotonic() - self.last < .75)

    def snapshot(self):
        with self.lock:
            return dict(samples=list(self.samples), sent=self.sent, received=self.received,
                        gaps=self.gaps, online=self.fresh(), amplitude=self.settings.amplitude,
                        frequency=self.settings.frequency,
                        real={k:v for k,(t,v) in self.real.items() if time.monotonic()-t < 3})


def mount(app, worker):
    src = worker.virtual
    mixed = getattr(worker, 'mixed', None)
    hosts = ['localhost', '127.0.0.1']
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=hosts + ([mixed] if mixed else []))

    @app.get('/adxl')
    def page():
        return FileResponse(Path(__file__).with_name('adxl.html'), headers={'Cache-Control':'no-store'})

    @app.get('/api/adxl')
    def state():
        return dict(**src.snapshot(), mixed=bool(mixed), message=worker.message, duty=worker.motor['duty'])

    @app.post('/api/adxl')
    def change(request: Request, settings: Settings):
        if mixed and (not request.client or request.client.host not in ('127.0.0.1', '::1')):
            raise HTTPException(403, 'Sanal ivme yalnız yerel bilgisayardan ayarlanır')
        if request.url.hostname not in hosts or worker.motor.get('state') == 'calibrating':
            raise HTTPException(403, 'Yalnız PC ve kalibrasyon dışında')
        if request.headers.get('origin') != str(request.base_url).rstrip('/'):
            raise HTTPException(403, 'Yalnız yerel panel')
        src.set(settings)
        return {'ok': True}

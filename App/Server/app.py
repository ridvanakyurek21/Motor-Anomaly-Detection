"""MotorScope HTTP API (FastAPI) + the Flutter web build.

  GET  /api/live?since=<seq>&token=<t>   newest packet + chart points after <seq> (a valid token = motor keep-alive)
  GET  /api/alarms                        red anomaly episodes of this run
  GET  /api/info                          server mode, PIN state, limits
  POST /api/login     {"pin": "123456"}                     -> {"token": ...}
  POST /api/control   {"token": t, "action": "start|speed|calibrate", "duty": 60}
  POST /api/stop, /api/estop              no PIN (safety)
"""
import json
import time
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, field_validator

from App.Server import core

WEB = Path(__file__).resolve().parents[2] / 'Apps/motorscope_app/build/web'


class Login(BaseModel):
    pin: str


class Command(BaseModel):
    token: str | None = None
    action: str
    duty: float | None = None
    scenario: str | None = None
    cal_seconds: int | None = None

    @field_validator("cal_seconds", mode="before")
    @classmethod
    def valid_duration(cls, value):
        if value is not None and (type(value) is not int or value not in (30, 40, 60)):
            raise ValueError("Kalibrasyon süresi 30, 40 veya 60 sn olmalı")
        return value

    @field_validator('duty', mode='before')
    @classmethod
    def duty_is_not_boolean(cls, value):
        # Pydantic otherwise turns JSON true into 1.0 before validate_duty sees it.
        if isinstance(value, bool):
            raise ValueError('hız sayı olmalı; boolean kabul edilmez')
        return value


def log_command(action, detail, ok, msg):
    print('[%s] komut: %-9s %-14s -> %s %s' % (time.strftime('%H:%M:%S'), action, detail or '', 'OK ' if ok else 'RED',
                                               msg), flush=True)


def create_app(live, control, worker, mode='device'):
    app = FastAPI(title='MotorScope', docs_url=None, redoc_url=None)
    # the Android app and a browser on another origin (development) call the API directly; no cookies are used
    if not getattr(worker, 'virtual', None):
        app.add_middleware(CORSMiddleware, allow_origins=['*'], allow_methods=['GET', 'POST'], allow_headers=['*'])

    if getattr(worker, 'virtual', None):
        from App.Server.virtual_adxl import mount
        mount(app, worker)

    @app.get('/api/live')
    def get_live(since: int = 0, token: str = ''):
        snap = live.snapshot(since)
        snap['control'] = control.check(token) if token else False
        return Response(json.dumps(snap, ensure_ascii=False, default=float), media_type='application/json')

    @app.get('/api/alarms')
    def get_alarms():
        return dict(alarms=live.alarm_list())

    @app.get('/api/info')
    def info():
        sc = worker.scenario_list() if hasattr(worker, 'scenario_list') and worker.segments else []
        return dict(name='MotorScope', mode=mode, scenarios=sc, keepalive_s=core.KEEPALIVE_S, max_duty=core.MAX_DUTY,
                    monitored_duties=list(core.MONITORED_DUTIES), point_hz=core.POINT_HZ, buffer_s=core.BUFFER_S)

    @app.post('/api/login')
    def login(body: Login):
        tok, err = control.login(body.pin)
        if err:
            raise HTTPException(429 if 'bekleyin' in err else 401, err)
        return dict(token=tok, expires_s=core.TOKEN_S)

    @app.post('/api/control')
    def command(body: Command):
        if body.action in ('stop', 'estop'):
            ok, msg = worker.submit(body.action)
            log_command(body.action, '', ok, msg)
            return dict(ok=ok, message=msg)
        if not control.check(body.token, keepalive=False):   # only /api/live polls (and an accepted
            log_command(body.action, 'PIN yok', False, 'yetkisiz')  # command) keep the motor running
            raise HTTPException(401, 'kontrol için PIN gerekli')
        if body.action == 'calibrate' and body.cal_seconds is not None:
            ok, msg = worker.submit('calibrate', owner=body.token, cal_seconds=body.cal_seconds)
            detail = '%d sn/hız' % body.cal_seconds
        elif body.action == 'scenario':
            ok, msg = worker.set_scenario(body.scenario) if hasattr(worker, 'set_scenario') else \
                (False, 'senaryo yalnız sanal motorda')
            detail = body.scenario
        else:
            ok, msg = worker.submit(body.action, body.duty, owner=body.token)  # owner: dead man, if accepted
            detail = '' if body.duty is None else 'hız %%%g' % body.duty
        log_command(body.action, detail, ok, msg)
        if not ok:
            return JSONResponse(dict(ok=False, message=msg), status_code=409)
        return dict(ok=True, message=msg)

    @app.post('/api/stop')
    def stop():
        ok, msg = worker.submit('stop')
        log_command('stop', '', ok, msg)
        return dict(ok=ok, message=msg)

    @app.post('/api/estop')
    def estop():
        ok, msg = worker.submit('estop')
        log_command('estop', '', ok, msg)
        return dict(ok=ok, message=msg)

    if WEB.exists():
        app.mount('/', StaticFiles(directory=str(WEB), html=True), name='web')
    else:
        @app.get('/')
        def no_web():
            return JSONResponse(dict(message='web arayüzü derlenmemiş: tools/app_build.sh'), status_code=503)
    return app

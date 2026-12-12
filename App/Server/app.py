"""MotorScope HTTP API (FastAPI) + the Flutter web build.

  GET  /api/live?since=<seq>&token=<t>   newest packet + chart points after <seq> (a valid token = motor keep-alive)
  GET  /api/alarms                        red anomaly episodes of this run
  GET  /api/info                          server mode, PIN state, limits
  POST /api/login     {"pin": "123456"}                     -> {"token": ...}
  POST /api/control   {"token": t, "action": "start|speed|calibrate", "duty": 60}
  POST /api/stop, /api/estop              no PIN (safety)
"""
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from App.Server import core

WEB = Path(__file__).resolve().parents[2] / 'Apps/motorscope_app/build/web'


class Login(BaseModel):
    pin: str


class Command(BaseModel):
    token: str = ''
    action: str
    duty: float | None = None


def create_app(live, control, worker, mode='device'):
    app = FastAPI(title='MotorScope', docs_url=None, redoc_url=None)
    # the Android app and a browser on another origin (development) call the API directly; no cookies are used
    app.add_middleware(CORSMiddleware, allow_origins=['*'], allow_methods=['GET', 'POST'], allow_headers=['*'])

    @app.get('/api/live')
    def get_live(since: int = 0, token: str = ''):
        snap = live.snapshot(since)
        snap['control'] = control.check(token) if token else False
        return snap

    @app.get('/api/alarms')
    def get_alarms():
        return dict(alarms=live.alarms.list())

    @app.get('/api/info')
    def info():
        return dict(name='MotorScope', mode=mode, keepalive_s=core.KEEPALIVE_S, max_duty=core.MAX_DUTY,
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
            return dict(ok=ok, message=msg)
        if not control.check(body.token):
            raise HTTPException(401, 'kontrol için PIN gerekli')
        ok, msg = worker.submit(body.action, body.duty)
        if not ok:
            return JSONResponse(dict(ok=False, message=msg), status_code=409)
        return dict(ok=True, message=msg)

    @app.post('/api/stop')
    def stop():
        ok, msg = worker.submit('stop')
        return dict(ok=ok, message=msg)

    @app.post('/api/estop')
    def estop():
        ok, msg = worker.submit('estop')
        return dict(ok=ok, message=msg)

    if WEB.exists():
        app.mount('/', StaticFiles(directory=str(WEB), html=True), name='web')
    else:
        @app.get('/')
        def no_web():
            return JSONResponse(dict(message='web arayüzü derlenmemiş: tools/app_build.sh'), status_code=503)
    return app

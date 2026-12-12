"""MotorScope server: one process owns the board's UART and serves the web/Android app.

  Backend/.venv/bin/python -m App.Server                       # real board on /dev/ttyUSB0
  Backend/.venv/bin/python -m App.Server --replay imbalance-05 # no board: recorded session (demo / development)
  MOTORSCOPE_PIN=4321 ... -m App.Server                        # set the control PIN (else stored / generated)
"""
import argparse
import os
import signal
import sys

import uvicorn

from App.Server import core, device
from App.Server.app import create_app


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--host', default='0.0.0.0')
    p.add_argument('--port', type=int, default=8800)
    p.add_argument("--replay", help="kart yerine kayıtlı oturum(lar)ı sırayla oynat, ör. healthy-10,overload-01,imbalance-06")
    p.add_argument('--baseline', help='--replay için kalibrasyon oturumu (varsayılan: en yakın sağlıklı)')
    p.add_argument('--port-uart', default='/dev/ttyUSB0')
    p.add_argument('--fresh-calibration', action='store_true', help='kayıtlı kalibrasyonu kullanma')
    p.add_argument('--cal-s', type=float, default=device.CAL_S, help='kalibrasyon süresi / hız (s)')
    a = p.parse_args()
    device.DATA.mkdir(parents=True, exist_ok=True)
    control = core.Control(str(device.DATA / 'pin.json'), pin=os.environ.get('MOTORSCOPE_PIN'))
    if control.generated_pin:
        print('*** Yeni kontrol PIN\'i: %s  (App/Data/server/pin.json; değiştirmek için MOTORSCOPE_PIN=...) ***'
              % control.generated_pin, flush=True)
    live = core.Live()
    if a.replay:
        worker = device.ReplayWorker(live, control, a.replay, a.baseline)
    else:
        for suffix in ('', '-wal', '-shm'):             # no history: the acquisition DB starts empty every run
            f = device.DATA / ('live.sqlite' + suffix)
            if f.exists():
                f.unlink()
        worker = device.RealWorker(live, control, port=a.port_uart, use_calibration=not a.fresh_calibration,
                                   cal_s=a.cal_s)
    worker.start()

    def on_signal(signum, frame):
        worker.submit('stop')
        worker.shutdown()
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, on_signal)
    signal.signal(signal.SIGHUP, on_signal)
    app = create_app(live, control, worker, mode='replay' if a.replay else 'device')
    try:
        uvicorn.run(app, host=a.host, port=a.port, log_level='warning')
    finally:
        worker.submit('stop')
        worker.shutdown()
        worker.join(timeout=5)
        print('sunucu kapandı, motor durduruldu', flush=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())

"""MotorScope server: one process owns the board's UART and serves the web/Android app.

  Backend/.venv/bin/python -m App.Server                       # real board on /dev/ttyUSB0
  Backend/.venv/bin/python -m App.Server --replay imbalance-05 # no board: recorded session (demo / development)
  Backend/.venv/bin/python -m App.Server --emulator healthy-10 # no board: firmware core emulator on a PTY
                                                               # (real DeviceClient/gateway/protocol; own data dir)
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
    p.add_argument('--emulator', metavar='OTURUM',
                   help='kart yerine kart emülatörü (gerçek firmware çekirdeği + kayıtlı sensör verisi), ör. healthy-10; '
                        'veriler App/Data/server-emulator/ altına yazılır')
    p.add_argument('--engine', choices=('twin', 'fwsim'), default='twin',
                   help='--emulator motoru: twin = firmware ikizi; fwsim = GERÇEK firmware sanal STM32F407 üzerinde '
                        '(Tests/FirmwareSim, tools/fwsim.py)')
    p.add_argument('--virtual-adxl', action='store_true', help='yerel sanal ADXL paneli, motor kilitli')
    p.add_argument('--mixed-lan', help='Sanal ADXL + gerçek motor, özel ağ IPv4 adresi')
    a = p.parse_args()
    if a.mixed_lan:
        import ipaddress
        ip = ipaddress.IPv4Address(a.mixed_lan)
        if not a.virtual_adxl or not any(ip in ipaddress.ip_network(n) for n in ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16')):
            p.error('--virtual-adxl ve özel ağ adresi gerekli')
    if a.virtual_adxl:
        if a.emulator or a.replay:
            p.error('Sanal ADXL gerçek STM32 içindir')
        a.host = '127.0.0.1'
        device.DATA = device.DATA.parent / 'server-virtual-adxl'
        device.CALIBRATION = device.DATA / 'calibration.json'
    if a.cal_s < device.CAL_S:
        # each speed needs >= 5 ten-second windows after the spin-up: 15 s gives 1, 30 s is the tested minimum
        print('UYARI: --cal-s %g < %g s: kalibrasyon "yalnız N pencere" diye geçersiz sayılabilir'
              % (a.cal_s, device.CAL_S), flush=True)
    sys.setswitchinterval(0.001)                         # UART heartbeat thread gets the GIL quickly under load
    board = None
    if a.emulator:
        from tools.board_emulator import RemoteBoard
        device.DATA = device.DATA.parent / 'server-emulator'     # never touch the real board's calibration/PIN
        device.CALIBRATION = device.DATA / 'calibration.json'
        board = RemoteBoard(a.emulator, engine=a.engine)
        a.port_uart = board.port
        control_file = device.DATA / 'control.txt'
        print('KART EMÜLATÖRÜ: %s, senaryo %s; arıza denemesi: echo "scenario overload-01" >> %s '
              '(ayrıca "i2c off", "i2c silent", "i2c on", "noise 1e-4 [kayıp]", "fault 4", "reboot")' % (board.port, a.emulator, control_file), flush=True)
    device.DATA.mkdir(parents=True, exist_ok=True)
    pin_file = (device.DATA.parent / 'server' if a.emulator else device.DATA) / 'pin.json'
    pin_file.parent.mkdir(parents=True, exist_ok=True)
    control = core.Control(str(pin_file), pin=os.environ.get('MOTORSCOPE_PIN'))
    if control.generated_pin:
        print('*** Yeni kontrol PIN\'i: %s  (App/Data/server/pin.json; değiştirmek için MOTORSCOPE_PIN=...) ***'
              % control.generated_pin, flush=True)
    live = core.Live()
    if a.replay:
        worker = device.ReplayWorker(live, control, a.replay, a.baseline)
    else:
        for suffix in (() if a.virtual_adxl else ('', '-wal', '-shm')):  # preserve virtual UART ACK history
            f = device.DATA / ('live.sqlite' + suffix)
            if f.exists():
                f.unlink()
        worker = device.RealWorker(live, control, port=a.port_uart, use_calibration=not a.fresh_calibration,
                                   cal_s=a.cal_s, board_reset=board.reboot if board is not None else None)
    if a.virtual_adxl:
        from App.Server.virtual_adxl import Source
        worker.virtual = Source()
        worker.mixed = a.mixed_lan
        print(f'Sanal ADXL · http://127.0.0.1:{a.port}/adxl', flush=True)
    worker.start()
    if board is not None:
        import threading
        import time

        def control_loop():                              # same command file as tools/board_emulator.py --control
            seen = len(control_file.read_text().splitlines()) if control_file.exists() else 0
            while True:
                time.sleep(0.5)
                lines = control_file.read_text().splitlines() if control_file.exists() else []
                for line in lines[seen:]:
                    w = line.split()
                    try:
                        if w[:1] == ['scenario'] and len(w) == 2:
                            board.set_scenario(w[1])
                        elif w in (['i2c', 'off'], ['i2c', 'on']):
                            board.i2c(w[1] == 'on')
                        elif w == ['i2c', 'silent']:
                            board.i2c(False, 'silent')
                        elif w[:1] == ['noise'] and len(w) in (2, 3):
                            board.noise(float(w[1]), float(w[2]) if len(w) == 3 else 0.0)
                        elif w[:1] == ['fault'] and len(w) == 2:
                            board.fault(int(w[1], 0))
                        elif w == ['reboot']:
                            board.reboot()
                        elif w[:1] == ['sim'] and len(w) >= 2 and a.engine == 'fwsim':
                            board.sim(' '.join(w[1:]))
                        else:
                            raise ValueError('bilinmeyen komut')
                        print('emülatör: %s' % line, flush=True)
                    except Exception as exc:
                        print('emülatör komutu hatası (%s): %s' % (line, exc), flush=True)
                seen = len(lines)
        threading.Thread(target=control_loop, daemon=True).start()

    def on_signal(signum, frame):
        worker.submit('stop')
        worker.shutdown()
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, on_signal)
    signal.signal(signal.SIGHUP, on_signal)
    app = create_app(live, control, worker, mode='replay' if a.replay else 'emulator' if a.emulator else 'device')
    try:
        if a.mixed_lan:
            import socket
            from contextlib import ExitStack
            with ExitStack() as stack:
                sockets = [stack.enter_context(socket.create_server((host, a.port)))
                           for host in (a.host, a.mixed_lan)]
                uvicorn.Server(uvicorn.Config(app, log_level='warning', access_log=False)).run(sockets=sockets)
        else:
            uvicorn.run(app, host=a.host, port=a.port, log_level='warning')
    finally:
        worker.submit('stop')
        worker.shutdown()
        worker.join(timeout=5)
        if board is not None:
            board.close()
        print('sunucu kapandı, motor durduruldu', flush=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())

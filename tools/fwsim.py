"""Virtual STM32 board: the REAL, unmodified firmware (App/Src, Components, Core/Src, ST HAL, FreeRTOS kernel)
compiled for the PC and run on a simulated STM32F407 (Tests/FirmwareSim), wired to a pseudo-terminal like the
USB-UART adapter (/dev/ttyUSB0).

What is simulated (Tests/FirmwareSim/sim): Cortex-M4 interrupts/priorities/BASEPRI/PendSV/SysTick, NVIC, RCC/PLL
clocks, GPIO, TIM1 PWM (BTS7960 EN/PWM -> motor duty), TIM3 encoder, USART2 at its BRR baud rate with DMA1
stream 5 (RX, circular, IDLE) / stream 6 (TX), IWDG (LSI 32 kHz, reset on timeout), RNG, I2C1 bus timing
(100 kHz, NACK / clock stretching / stuck bus), ADXL345 / INA226 / BME280 register models, NTC on ADC1.
Every peripheral register access of the firmware/HAL is trapped and given its silicon semantics.

Sensor values: recorded bench sessions (like tools/board_emulator.py) played at the duty the FIRMWARE drives on
TIM1 (or --plant model: a small physical motor model).  This process owns the PTY across board resets
(IWDG / NVIC_SystemReset / NRST) and restarts the firmware with the matching RCC reset flags.

  Backend/.venv/bin/python -m tools.fwsim --scenario healthy-10 [--link /tmp/motorscope-board]
  Backend/.venv/bin/python -m App.Server --emulator healthy-10 --engine fwsim     # server on the virtual board
Control (--control file, one command per line; same commands from App.Server's control.txt):
  scenario X | i2c off | i2c silent | i2c on | noise <ber> [drop] | fault 4 | reboot
  sim <raw simulator command>, e.g.  sim fault adxl flaky 0.05 | sim fault ina stretch | sim sda 1 | sim ntc open |
      sim lsi 47000 | sim enc broken | sim adxl_tol -0.06 | sim devstats | sim stats | sim where
"""
import argparse
import collections
import os
import pty
import random
import select
import socket
import subprocess
import sys
import threading
import time
import tty
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tools import board_emulator as be  # noqa: E402

BUILD = Path(os.environ.get('FWSIM_BUILD', ROOT / 'App/Data/fwsim/build'))
BIN = BUILD / 'fwsim'
SIM_SRC = ROOT / 'Tests/FirmwareSim'
FW_SRC = [ROOT / 'App/Src', ROOT / 'App/Inc', ROOT / 'Components', ROOT / 'Core/Src', ROOT / 'Core/Inc', SIM_SRC]
EXIT_REASON = {3: 'iwdg', 4: 'sw', 8: 'pin'}
ADXL_PERIOD_US = 10_363


def build(force=False):
    newest = max((p.stat().st_mtime for d in FW_SRC for p in d.rglob('*') if p.suffix in ('.c', '.h', '.sh')),
                 default=0)
    if force or not BIN.exists() or BIN.stat().st_mtime < newest:
        r = subprocess.run([str(SIM_SRC / 'build.sh')], capture_output=True, text=True)
        if r.returncode != 0 or not BIN.exists():
            raise RuntimeError('firmware simülatörü derlenemedi:\n' + r.stdout[-4000:] + r.stderr[-4000:])
    return BIN


class _Duty:
    def __init__(self):
        self.duty = 0

    def api_duty(self):
        return self.duty


class Player(be.Board):
    """board_emulator.Board's recorded-data playback (segment per duty, loops, thermal joins, idle values) without
    its emulated firmware: the duty comes from the simulated TIM1 outputs."""

    def __init__(self, scenario):  # noqa: D401 - no Board.__init__ (no PTY, no core)
        self.lock = threading.Lock()
        self.core = _Duty()
        self.data = {}
        self.last_vals = {}
        self.join = {}
        self.set_scenario(scenario)
        self.cursor = None
        self.last_duty = 0
        self.idle_next = {1: 0, 2: 0, 3: 0, 4: 0}

    def rows(self, now_us, duty):
        with self.lock:
            self.core.duty = abs(int(duty))
            out = self._rows_due(now_us)
            for r in out:
                if r[3] == 0:
                    self.last_vals[r[1]] = r[2:]
                    self._remember(r[1], r[4:])
            return out


class FwSimBoard:
    """Same interface as board_emulator.Board / RemoteBoard (port, state, set_scenario, i2c, noise, fault, reboot,
    boot, commands, stalls, close)."""

    def __init__(self, scenario='healthy-10', plant=False, lsi_hz=None, seed=None, log=None, encoder='broken'):
        self.bin = build()
        self.plant = plant
        self.lsi_hz = lsi_hz
        self.seed = seed if seed is not None else random.randrange(1, 1 << 31)
        self.encoder = encoder
        self.log = open(log, 'a', buffering=1) if log else None
        self.player = None if plant else Player(scenario)
        self.scenario = scenario
        self.master, self.slave = pty.openpty()
        tty.setraw(self.slave)
        tty.setraw(self.master)
        os.set_blocking(self.master, False)
        self.port = os.ttyname(self.slave)
        self.lock = threading.RLock()
        self.noise_ber = 0.0
        self.noise_drop = 0.0
        self.noise_framing = True   # a hit on the start/stop bit -> framing error at the USART (real line)
        self.i2c_mode = 'ok'
        self.duty = 0
        self.enabled = False
        self.boots = []                    # (wall, reason)
        self.resets = collections.Counter()
        self.reports = collections.deque(maxlen=2000)
        self.stalls = []
        self.commands = []
        self.boot = 0
        self.fw_state = self.fw_duty = self.fw_faults = 0
        self.acquiring = False
        self.drop_next = 0
        self.health = dict(spool=0, fast_pauses=0, slow_pauses=0, retransmits=0, invalid_frames=0, rejected=0)
        self.health_t = 0.0
        self.tx_parse = b''
        self.stop_event = threading.Event()
        self.t0 = time.monotonic()
        self.proc = None
        self._start('por')
        self.threads = [threading.Thread(target=f, daemon=True) for f in (self._pump, self._feed, self._watch)]
        for t in self.threads:
            t.start()

    # ---------------------------------------------------------------------------------------- process ----
    def _start(self, reason):
        u_fw, self.uart = socket.socketpair()
        c_fw, self.ctl = socket.socketpair()
        env = dict(os.environ, FWSIM_RESET=reason, FWSIM_SEED=str(self.seed + len(self.boots)))
        if self.lsi_hz:
            env['FWSIM_LSI_HZ'] = str(self.lsi_hz)

        def fds():
            os.dup2(u_fw.fileno(), 3)
            os.dup2(c_fw.fileno(), 4)
        self.proc = subprocess.Popen([str(self.bin)], pass_fds=(3, 4), preexec_fn=fds, env=env,
                                     stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        u_fw.close()
        c_fw.close()
        self.uart.setblocking(False)
        self.ctl.setblocking(False)
        self.ctl_buf = b''
        self.out_buf = b''
        self.pending_in = b''
        self.tx_parse = b''
        self.boots.append((time.time(), reason))
        self.fw_state, self.fw_duty, self.fw_faults, self.acquiring = 0, 0, 0, False
        self.resets[reason] += 1
        init = ['plant %s' % ('model' if self.plant else 'feed'), 'enc %s' % self.encoder]
        init += self._i2c_cmds()
        if self.player is not None:
            init.append(self._adxl_clock())
        self._ctl_send(init)
        self._say('BOOT %s (%d)' % (reason, len(self.boots)))

    def _ctl_send(self, lines):
        data = ''.join(l + '\n' for l in lines).encode()
        try:
            self.ctl.sendall(data)
        except (BlockingIOError, BrokenPipeError, OSError):
            pass

    def sim(self, line):
        with self.lock:
            self._ctl_send([line])

    def _say(self, msg):
        line = '[%s] fwsim: %s' % (time.strftime('%H:%M:%S'), msg)
        self.reports.append((time.time(), msg))
        if self.log:
            self.log.write(line + '\n')

    def _watch(self):
        """Firmware stdout (AppLog over the debug console), control reports, exits -> board reset."""
        while not self.stop_event.is_set():
            with self.lock:
                proc, ctl = self.proc, self.ctl
            fds = [proc.stdout, ctl]
            try:
                r, _, _ = select.select(fds, [], [], 0.2)
            except (ValueError, OSError):
                continue
            if proc.stdout in r:
                d = os.read(proc.stdout.fileno(), 65536)
                if d:
                    self.out_buf += d
                    *lines, self.out_buf = self.out_buf.split(b'\n')
                    for l in lines:
                        s = l.decode(errors='replace')
                        if self.log:
                            self.log.write(s + '\n')
                        self._parse_log(s)
                        if not s.startswith('[FWSIM] stats'):
                            self.reports.append((time.time(), s))
            if ctl in r:
                try:
                    d = ctl.recv(65536)
                except (BlockingIOError, OSError):
                    d = b''
                self.ctl_buf += d
                *lines, self.ctl_buf = self.ctl_buf.split(b'\n')
                for l in lines:
                    s = l.decode(errors='replace')
                    if s.startswith('M '):
                        w = s.split()
                        self.duty, self.enabled = int(w[1]), w[2] == '1'
                    else:
                        self.reports.append((time.time(), s))
                        if self.log:
                            self.log.write('CTL ' + s + '\n')
            code = proc.poll()
            if code is not None and not self.stop_event.is_set():
                try:
                    rest = proc.stdout.read()
                    if rest and self.log:
                        self.log.write(rest.decode(errors='replace'))
                except Exception:
                    pass
                reason = EXIT_REASON.get(code)
                with self.lock:
                    self.duty, self.enabled = 0, False
                    if reason is None:
                        self._say('SİMÜLATÖR ÇÖKTÜ (exit %s) -> güç açma resetiyle yeniden başlatılıyor' % code)
                        reason = 'por'
                    else:
                        self._say('kart resetlendi: %s (exit %d)' % (reason, code))
                    time.sleep(0.02)
                    self._start(reason)

    def _parse_log(self, s):
        """The firmware's own AppLog lines: [ms][CMD] id= op= arg= result= state= duty= faults= / [BOOT] session=."""
        if '][CMD] ' in s:
            kv = dict(x.split('=', 1) for x in s.split('] ', 1)[1].split() if '=' in x)
            try:
                op, res = int(kv['op']), int(kv['result'])
                self.commands.append((time.time(), op, int(kv['arg']), res))
                if len(self.commands) > 20000:
                    del self.commands[:10000]
                self.fw_state, self.fw_duty = int(kv['state']), int(kv['duty'])
                self.fw_faults = int(kv['faults'], 16)
                if op == 9 and res == 0:
                    self.acquiring = True
                elif op == 10 and res == 0:
                    self.acquiring = False
            except (KeyError, ValueError):
                pass
        elif '][BOOT] session=' in s:
            try:
                self.boot = int(s.split('session=')[1].split()[0])
            except ValueError:
                pass
        elif '][HEALTH] ' in s:
            kv = dict(x.split('=', 1) for x in s.split('] ', 1)[1].split() if '=' in x)
            try:
                self.fw_state, self.fw_duty = int(kv['state']), int(kv['duty'])
                self.fw_faults = int(kv['faults'], 16)
            except (KeyError, ValueError):
                pass

    # ------------------------------------------------------------------------------------------- wire ----
    def _flip(self, b):
        return b ^ (1 << random.randrange(8))

    def _pump(self):
        """PTY (PC side) <-> simulated USART2 pins.  PC->MCU records: [flags, byte]; flags 1 = framing error."""
        while not self.stop_event.is_set():
            with self.lock:
                uart = self.uart
            try:
                r, _, _ = select.select([self.master, uart], [], [], 0.05)
            except (ValueError, OSError):
                time.sleep(0.01)
                continue
            if self.master in r:
                try:
                    d = os.read(self.master, 65536)
                except (BlockingIOError, OSError):
                    d = b''
                out = bytearray()
                for b in d:
                    if self.noise_drop and random.random() < self.noise_drop:
                        continue
                    flags = 0
                    if self.noise_ber and random.random() < self.noise_ber:
                        bit = random.randrange(10)     # start, 8 data, stop
                        if not self.noise_framing:
                            b = self._flip(b)
                        elif bit == 9:
                            flags = 1                  # stop bit sampled low: FE
                        elif bit == 0:
                            flags, b = 1, self._flip(b)  # start bit lost: resync on a data edge
                        else:
                            b ^= 1 << (bit - 1)
                    out += bytes((flags, b))
                self.pending_in += bytes(out)
            if self.pending_in:
                try:
                    n = uart.send(self.pending_in)
                    self.pending_in = self.pending_in[n:]
                except (BlockingIOError, OSError):
                    pass
            if uart in r:
                try:
                    d = uart.recv(65536)
                except (BlockingIOError, OSError):
                    d = b''
                self.tx_parse += d
                cut = self.tx_parse.rfind(b'\x00')
                if cut < 0:
                    continue
                chunk, self.tx_parse = self.tx_parse[:cut + 1], self.tx_parse[cut + 1:]
                parts = []
                for frame in chunk.split(b'\x00'):
                    if frame and self._observe(frame) == 1 and self.drop_next > 0:
                        self.drop_next -= 1
                        continue
                    parts.append(frame)
                out = b'\x00'.join(parts)
                if self.noise_ber or self.noise_drop:
                    o = bytearray()
                    for b in out:
                        if self.noise_drop and random.random() < self.noise_drop:
                            continue
                        if self.noise_ber and random.random() < self.noise_ber:
                            b = self._flip(b)
                        o.append(b)
                    out = bytes(o)
                while out:
                    try:
                        n = os.write(self.master, out)
                        out = out[n:]
                    except (BlockingIOError, OSError):
                        # nobody reads the PTY: a real USB-UART adapter drops bytes when its FIFO is full
                        break

    def _observe(self, frame):
        """Passive decoder of the board -> PC stream: link frame kind; HEALTH (kind 131) counters."""
        try:
            kind, session, seq, payload = be.link.decode(frame)
        except ValueError:
            return None
        if kind == 1 and len(payload) >= 52 and payload[0] == 1 and payload[1] == 131:
            import struct
            v = struct.unpack_from('<12I', payload, 4)
            self.health = dict(boot=v[0], device_ms=v[1], spool=v[2], committed=v[3], fast_pauses=v[4],
                               slow_pauses=v[5], rejected=v[6], retransmits=v[7], invalid_frames=v[8],
                               hstate=v[9], hfaults=v[10])
            self.health_t = time.time()
        return kind

    def framing_errors(self, on):
        """False: line noise flips data bits only (like the firmware twin), never a framing error."""
        self.noise_framing = bool(on)

    def inject_rx(self, flags=1, byte=0x55, n=1):
        """n bytes with line errors on the board's RX pin (flags 1 FE, 2 NE, 4 break), e.g. one EMI spike."""
        with self.lock:
            self.pending_in += bytes((flags, byte)) * int(n)

    def drop_frames(self, n=1):
        """Lose the next n whole board -> PC DATA frames (deterministic link-loss test)."""
        self.drop_next = int(n)

    def set_retry(self, ms):
        raise ValueError('fwsim: yeniden gönderim süresi firmware sabiti (App/Src/app_uart.c), değiştirilemez')

    # ------------------------------------------------------------------------------------------- feed ----
    def _feed(self):
        last = time.monotonic()
        while not self.stop_event.is_set():
            time.sleep(0.005)
            now = time.monotonic()
            if now - last > 0.1:
                self.stalls.append((time.time(), int((now - last) * 1000)))
            last = now
            if self.player is None:
                continue
            duty_pct = int(round(abs(self.duty) / 100.0)) if self.enabled else 0
            rows = self.player.rows(int((now - self.t0) * 1e6), duty_pct * 100)
            lines = []
            for t, sen, flags, status, v0, v1, v2 in rows:
                if status != 0:
                    continue
                if sen == 1:
                    lines.append('A %d %d %d' % (v0, v1, v2))
                elif sen == 2:
                    lines.append('I %d %d' % (v0, v1))
                elif sen == 3:
                    lines.append('N %d' % v1)
                elif sen == 4:
                    lines.append('B %d %d %d' % (v0, v1, v2))
            if lines:
                with self.lock:
                    self._ctl_send(lines)

    # ------------------------------------------------------------------------------- control (API) ----
    def _i2c_cmds(self):
        if self.i2c_mode == 'ok':
            return ['sda 0'] + ['fault %s ok' % d for d in ('adxl', 'ina', 'bme')]
        if self.i2c_mode == 'silent':
            # a slave holds SCL (stretch): the HAL times out mid-transfer without STOP and the I2C1 peripheral
            # stays BUSY -> every transfer fails until an MCU reset (the 20 Nov 2026 bench lock-up, cured by the
            # ST-Link reset).  A bus held low by a slave ("sim sda 1") is NOT cured by a reset.
            return ['sda 0'] + ['fault %s stretch' % d for d in ('adxl', 'ina', 'bme')]
        return ['fault %s nack' % d for d in ('adxl', 'ina', 'bme')]

    def i2c(self, ok, mode='errors'):
        with self.lock:
            self.i2c_mode = 'ok' if ok else mode
            self._ctl_send(self._i2c_cmds())
        self._say('I2C %s' % self.i2c_mode)

    def noise(self, ber=0.0, drop=0.0):
        """ber: probability PER BYTE of one hit bit (as the firmware twin), drop: per byte lost."""
        self.noise_ber, self.noise_drop = float(ber), float(drop)
        self._say('UART gürültüsü ber=%g drop=%g' % (self.noise_ber, self.noise_drop))

    def fault(self, cause):
        """4: motor driver upset (TIM1 main output enable lost, as after an ESD/EMI glitch); the firmware's own
        BTS7960 health check must notice it."""
        if int(cause) != 4:
            raise ValueError('fwsim: yalnız "fault 4" (sürücü) desteklenir; diğer arızalar için "sim ..." komutları')
        self.sim('clr 0x40010044 0x8000')
        self._say('TIM1 MOE düşürüldü (sürücü arızası)')

    def set_scenario(self, sid):
        if self.player is None:
            raise ValueError('--plant modunda senaryo yok')
        self.player.set_scenario(sid)
        self.scenario = sid
        with self.lock:
            self._ctl_send([self._adxl_clock()])
        self._say('senaryo %s' % sid)

    def _adxl_clock(self):
        """The virtual ADXL345 samples at the recording's own rate (a real chip's ODR is ~96.5-96.8 Hz, fixed per
        chip): feeder and sensor clock then agree and no recorded value is skipped or repeated."""
        n, span = 0, 0
        for seg in self.player.data.values():
            ts = [r[0] for r in seg if r[1] == 1 and r[3] == 0]
            if len(ts) > 100:
                n += len(ts) - 1
                span += ts[-1] - ts[0]
        rate = n * 1e6 / span if span else 96.5
        return 'adxl_tol %.6f' % (rate / 100.0 - 1.0)

    def reboot(self, timeout=10.0):
        """NRST (ST-Link reset): returns when the new firmware has logged its boot session."""
        old = self.boot
        self.sim('reset')
        end = time.monotonic() + timeout
        while time.monotonic() < end and (self.boot == old or not self.boot):
            time.sleep(0.02)
        return self.boot != old

    def state(self):
        """state/duty: as the firmware reports them (CMD/HEALTH log); motor_*: what TIM1 + EN pins really drive."""
        return dict(state=self.fw_state, duty=self.fw_duty / 100.0, acquiring=self.acquiring, faults=self.fw_faults,
                    motor_duty=self.duty / 100.0, motor_enabled=self.enabled, scenario=self.scenario,
                    i2c=self.i2c_mode == 'ok', i2c_mode=self.i2c_mode, resets=dict(self.resets),
                    noise=self.noise_ber, **{k: self.health.get(k, 0) for k in (
                        'spool', 'fast_pauses', 'slow_pauses', 'retransmits', 'invalid_frames', 'rejected')})

    def start(self):
        return self

    def close(self):
        self.stop_event.set()
        with self.lock:
            p = self.proc
        if p and p.poll() is None:
            p.kill()
            p.wait(2)
        for t in self.threads:
            t.join(1)
        os.close(self.master)
        os.close(self.slave)
        if self.log:
            self.log.close()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--scenario', default='healthy-10')
    ap.add_argument('--plant', action='store_true', help='kayıt yerine basit fiziksel motor modeli')
    ap.add_argument('--control', help='komut dosyası (bkz. yukarı)')
    ap.add_argument('--link', help='/dev/pts/N için sabit sembolik bağlantı')
    ap.add_argument('--lsi', type=int, help='LSI frekansı Hz (IWDG; datasheet 17..47 kHz)')
    ap.add_argument('--log', default=str(ROOT / 'App/Data/fwsim/fwsim.log'))
    ap.add_argument('--encoder', default='broken', choices=('broken', 'ok', 'glitch'))
    a = ap.parse_args()
    Path(a.log).parent.mkdir(parents=True, exist_ok=True)
    b = FwSimBoard(a.scenario, plant=a.plant, lsi_hz=a.lsi, log=a.log, encoder=a.encoder)
    if a.link:
        if os.path.islink(a.link):
            os.unlink(a.link)
        os.symlink(b.port, a.link)
    print('SANAL KART (gerçek firmware) hazır: port %s%s, senaryo %s, günlük %s' % (
        b.port, ' (%s)' % a.link if a.link else '', a.scenario, a.log), flush=True)
    seen = len(Path(a.control).read_text().splitlines()) if a.control and os.path.exists(a.control) else 0
    shown = 0
    try:
        while True:
            time.sleep(0.5)
            if a.control and os.path.exists(a.control):
                lines = Path(a.control).read_text().splitlines()
                for line in lines[seen:]:
                    apply_command(b, line)
                seen = len(lines)
            rep = list(b.reports)
            for _, s in rep[shown:] if len(rep) >= shown else rep:
                if not s.startswith('[FWSIM] stats'):
                    print(s, flush=True)
            shown = len(rep)
    except KeyboardInterrupt:
        pass
    finally:
        b.close()


def apply_command(b, line):
    w = line.split()
    if not w:
        return
    if w[0] == 'scenario' and len(w) == 2:
        b.set_scenario(w[1])
    elif w in (['i2c', 'off'], ['i2c', 'on']):
        b.i2c(w[1] == 'on')
    elif w == ['i2c', 'silent']:
        b.i2c(False, 'silent')
    elif w[0] == 'noise' and len(w) in (2, 3):
        b.noise(float(w[1]), float(w[2]) if len(w) == 3 else 0.0)
    elif w[0] == 'fault' and len(w) == 2:
        b.fault(int(w[1], 0))
    elif w == ['reboot']:
        b.reboot()
    elif w[0] == 'sim' and len(w) >= 2:
        b.sim(' '.join(w[1:]))
    else:
        raise ValueError('bilinmeyen komut: %s' % line)


if __name__ == '__main__':
    main()

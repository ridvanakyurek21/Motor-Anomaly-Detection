"""STM32 board emulator on a pseudo-terminal: the real firmware command/state machine + recorded sensor data.

Default engine "twin" (TwinBoard): the FIRMWARE TWIN Tests/Application/fw_twin.c = the board's own C code
(app_core.c + Components/UART_Link + app_runtime.c task logic) at 115200 baud, with optional line noise.
The description below is the simpler legacy engine "core" (Board).

What is real:
  * App/Src/app_core.c (ARM / DUTY / STOP / ESTOP / CLEAR, 500 ms heartbeat -> FAULT, acquisition, API v1
    status/caps/config replies) compiled for the PC with Tests/Application/api_bridge.c,
  * the reliable UART link (App/PC/transport.Endpoint: COBS + CRC32, window 8, 250 ms retry), INFO discovery
    every 1 s, 40-byte sample records in batches of <= 6 (kind 132),
  * sensor values: recorded bench sessions (ADXL345, INA226, NTC, BME280) played in real time; the commanded
    duty selects the recorded segment of that speed (40/60/80 %; other speeds: nearest), stop = idle motor.
What is NOT real: the physics (no new measurement), the motor driver (always accepts), timing jitter of the MCU.

  Backend/.venv/bin/python -m tools.board_emulator --scenario healthy-10      # prints the /dev/pts/N to use
  ... App.Server --port-uart /dev/pts/N
Control while running (file given with --control, one command per line, re-read every 0.5 s):
  scenario overload-01 | i2c off | i2c on | reboot
"""
import argparse
import collections
import math
import statistics
import ctypes
import os
import pty
import random
import struct
import subprocess
import sys
import tempfile
import threading
import time
import tty
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'App/PC'))
import transport as link  # noqa: E402

UID = (0x00410017, 0x3235510C, 0x36363436)           # same device id as the bench board (hybrid.DEVICE)
DUTIES = (40, 60, 80)
SETTLE_SKIP_US = 6_000_000                            # when a segment loops, skip its start-up transient


THERMAL_TAU_US = 300e6


def discovery_frame(boot, payload):
    """Out-of-band INFO frame (kind 3, sequence 0): CRC32 + COBS like the firmware's UP_Encode."""
    import zlib
    raw = struct.pack('<BBIIH', 1, 3, boot, 0, len(payload)) + payload
    raw += struct.pack('<I', zlib.crc32(raw))
    out = bytearray([0, 0])
    code_at, code = 1, 1
    for byte in raw:
        if byte == 0:
            out[code_at] = code
            code_at = len(out)
            out.append(0)
            code = 1
        else:
            out.append(byte)
            code += 1
            if code == 255:
                out[code_at] = code
                code_at = len(out)
                out.append(0)
                code = 1
    out[code_at] = code
    out.append(0)
    return bytes(out)


def build_core(out_dir):
    lib = Path(out_dir) / 'app_core_emu.so'
    subprocess.run(['gcc', '-std=c11', '-O1', '-shared', '-fPIC', '-I' + str(ROOT / 'App/Inc'),
                    str(ROOT / 'App/Src/app_core.c'), str(ROOT / 'Tests/Application/api_bridge.c'),
                    '-o', str(lib)], check=True)
    c = ctypes.CDLL(str(lib))
    c.api_command.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_size_t]
    c.api_command.restype = ctypes.c_int
    c.api_init.argtypes = [ctypes.c_uint32]
    c.api_tick.argtypes = [ctypes.c_uint32]
    c.api_duty.restype = ctypes.c_int32
    c.api_setting.argtypes = [ctypes.c_uint]
    c.api_setting.restype = ctypes.c_uint32
    return c


def load_scenario(sid):
    """{duty: [(t_rel_us, sensor, flags, status, v0, v1, v2)]} from a recorded session."""
    from App.AI.tools import fazd_v3_hybrid_eval as E
    samples, phases = E.session_samples(sid)
    out = {}
    for duty, a, b in phases:
        if duty not in DUTIES or duty in out:
            continue
        seg = [s for s in samples if a <= s['timestamp_us'] < b and s['sensor'] in (1, 2, 3, 4)]
        if len(seg) < 500:
            continue
        seg.sort(key=lambda s: s['timestamp_us'])
        out[duty] = [(s['timestamp_us'] - a, s['sensor'], s['flags'] & 0xFF, s['status'], *s['raw_values'])
                     for s in seg]
    if not out:
        raise ValueError('no 40/60/80 %% segment in %s' % sid)
    return out


def detrend_slow(data):
    """Healthy recordings: remove the linear trend of NTC/BME inside each segment (keep its mean and noise).
    A segment is looped and re-entered at every speed change with a continuous temperature (_thermal_join); the
    warm-up trend inside a 60 s segment would otherwise ratchet up on every re-entry (+4 C after 30 min of quick
    speed changes -> a correct 'MOTOR SICAKLIĞI ARTTI', but an emulator artefact)."""
    out = {}
    for duty, seg in data.items():
        fits = {}
        for sen in (3, 4):
            pts = [(r[0], r[4:]) for r in seg if r[1] == sen and r[3] == 0]
            if len(pts) < 3:
                continue
            ts = [t for t, _ in pts]
            tm = sum(ts) / len(ts)
            var = sum((t - tm) ** 2 for t in ts) or 1.0
            slopes = [sum((t - tm) * v[k] for t, v in pts) / var for k in range(3)]
            fits[sen] = (tm, slopes)
        rows = []
        for r in seg:
            f = fits.get(r[1])
            if f and r[3] == 0:
                tm, sl = f
                r = (*r[:4], *(int(round(v - k * (r[0] - tm))) for v, k in zip(r[4:], sl)))
            rows.append(r)
        out[duty] = rows
    return out


def adxl_dc(data):
    """Mean raw ADXL x/y/z over all speed segments of a scenario (gravity + mounting)."""
    sums, n = [0, 0, 0], 0
    for seg in data.values():
        for r in seg:
            if r[1] == 1 and r[3] == 0:
                sums = [a + b for a, b in zip(sums, r[4:])]
                n += 1
    return tuple(x / n for x in sums) if n else (0.0, 0.0, 0.0)


class Board:
    def __init__(self, scenario='healthy-10', boot=None, workdir=None):
        self.tmp = tempfile.mkdtemp(prefix='boardemu-') if workdir is None else workdir
        self._build()
        self.master, self.slave = pty.openpty()
        tty.setraw(self.slave)
        os.set_blocking(self.master, False)
        self.port = os.ttyname(self.slave)
        self.lock = threading.Lock()
        self.data = {}
        self.set_scenario(scenario)
        self.i2c_ok = True
        self.stop_event = threading.Event()
        self.commands = []                               # (wall, op, arg, result) for checks
        self.stalls = []                                 # (wall, ms) emulator loop pauses > 100 ms
        self.rx_log = []                                 # (wall, link seq) of every DATA frame received
        self._reset(boot)

    def _build(self):
        self.core = build_core(self.tmp)

    # ---- control -----------------------------------------------------------------------------
    def set_scenario(self, sid):
        """Another recording on the SAME board: the ADXL345 does not rotate, so its gravity (DC) vector is aligned
        to the first scenario's mounting (each recording's own vibration is kept).  Without this every switch to
        a session recorded with another sensor orientation looks like 'SENSÖR / MONTAJ YÖNÜ DEĞİŞTİ'."""
        data = load_scenario(sid)
        if sid.startswith('healthy'):
            data = detrend_slow(data)
        dc = adxl_dc(data)
        with self.lock:
            if getattr(self, 'adxl_ref', None) is None:
                self.adxl_ref = dc
            self.adxl_off = tuple(int(round(a - b)) for a, b in zip(self.adxl_ref, dc))
            self.data, self.scenario = data, sid
            self.cursor = None

    def i2c(self, ok):
        self.i2c_ok = ok

    def reboot(self):
        with self.lock:
            self._reset(None)

    def _reset(self, boot):
        self.boot = boot or random.randrange(1, 0x7FFFFFFF)
        self.core.api_init(self.boot)
        self.t0 = time.monotonic()
        self.ep = link.Endpoint(self.boot, self.boot ^ 0xA5A5A5A5)
        self.pending = []
        self.record = 0
        self.seq = {1: 0, 2: 0, 3: 0, 4: 0}
        self.last_request = 0
        self.hello = 0.0
        self.cursor = None                               # (duty, index, segment start device-us)
        self.last_duty = 0
        self.idle_next = {1: 0, 2: 0, 3: 0, 4: 0}
        # a board reset does not cool the motor or change the room: keep the last physical values
        self.last_vals = getattr(self, 'last_vals', {})

    def now_ms(self):
        return int((time.monotonic() - self.t0) * 1000) & 0xFFFFFFFF

    # ---- sensor stream -------------------------------------------------------------------------
    def _rows_due(self, now_us):
        """Recorded rows to emit up to now (re-stamped to device time)."""
        duty = abs(self.core.api_duty()) // 100
        rows = []
        if duty == 0:
            # motor stopped: last NTC/BME values, INA ~0 A, ADXL gravity of the last segment + small noise
            periods = {1: 10_363, 2: 100_000, 3: 200_000, 4: 1_000_000}
            for sen, per in periods.items():
                while self.idle_next[sen] <= now_us:
                    t = self.idle_next[sen]
                    self.idle_next[sen] += per
                    base = self.last_vals.get(sen) or self._first_values(sen)
                    if base is None:
                        continue
                    flags, status, v0, v1, v2 = base
                    if sen == 1:
                        v0, v1, v2 = (v + random.randint(-2, 2) for v in (v0, v1, v2))
                    elif sen == 2:
                        v0, v2 = random.randint(500, 2500), random.randint(5, 30)
                    rows.append((t, sen, flags, status, v0, v1, v2))
            self.cursor = None
            self.last_duty = 0
            return rows
        play = duty if duty in self.data else min(self.data, key=lambda d: abs(d - duty))
        seg = self.data[play]
        if self.cursor is None or self.cursor[0] != play or duty != self.last_duty:
            self.cursor = [play, 0, now_us]
            self._thermal_join(seg, now_us)
        self.last_duty = duty
        _, i, start = self.cursor
        while True:
            if i >= len(seg):                             # loop the segment without its start transient
                skip = next((k for k, r in enumerate(seg) if r[0] >= SETTLE_SKIP_US), 0)
                start = now_us - seg[skip][0]
                i = skip
                continue
            r = seg[i]
            t = start + r[0]
            if t > now_us:
                break
            rows.append(self._thermal(t, r))
            i += 1
        self.cursor = [play, i, start]
        for sen in (1, 2, 3, 4):
            self.idle_next[sen] = now_us
        return rows

    def _thermal_join(self, seg, now_us):
        """Temperatures/humidity/pressure of a real motor are continuous: when another recorded segment starts,
        offset NTC and BME so they continue from the last emitted value, and let the offset fade (tau 5 min)."""
        self.join = {}
        for sen in (3, 4):
            # medians, not single samples: the recorded NTC is noisy (+-1.5 C per sample), a one-sample join
            # left a permanent step of up to 1 C (-> false 'ANİ SICAKLIK ARTIŞI' after quick speed changes)
            last = list(getattr(self, 'recent', {}).get(sen, ()))
            if not last and self.last_vals.get(sen):
                last = [self.last_vals[sen][2:]]
            first = [r[4:] for r in seg if r[1] == sen and r[3] == 0][:10]
            if last and first:
                med = lambda vals, k: statistics.median(v[k] for v in vals)
                self.join[sen] = (now_us, [med(last, k) - med(first, k) for k in range(3)])

    def _remember(self, sen, vals):
        if sen in (3, 4):
            if not hasattr(self, 'recent'):
                self.recent = {3: collections.deque(maxlen=10), 4: collections.deque(maxlen=10)}
            self.recent[sen].append(vals)

    def _thermal(self, t, r):
        if r[1] == 1 and r[3] == 0 and any(getattr(self, 'adxl_off', ())):
            r = (*r[:4], *(v + d for v, d in zip(r[4:], self.adxl_off)))
        j = getattr(self, 'join', {}).get(r[1])
        if not j or r[3] != 0:
            return (t, *r[1:])
        k = math.exp(-(t - j[0]) / THERMAL_TAU_US)
        return (t, *r[1:4], *(int(round(v + d * k)) for v, d in zip(r[4:], j[1])))

    def _first_values(self, sen):
        for seg in self.data.values():
            for r in seg:
                if r[1] == sen and r[3] == 0:
                    return r[2:]
        return None

    def _emit(self, rows):
        mask = self.core.api_setting(1) or 15
        recs = []
        for t, sen, flags, status, v0, v1, v2 in rows:
            if not mask & (1 << (sen - 1)):
                continue
            if not self.i2c_ok and sen in (1, 2, 4):
                continue                                  # I2C bus locked: those sensors go silent
            if status == 0:
                self.last_vals[sen] = (flags, status, v0, v1, v2)
                self._remember(sen, (v0, v1, v2))
            self.record += 1
            self.seq[sen] += 1
            recs.append(struct.pack('<BBBBIIQIiiii', 1, 130, sen, flags, self.boot, self.record, int(t),
                                    self.seq[sen], status, v0, v1, v2))
        for k in range(0, len(recs), 6):
            chunk = recs[k:k + 6]
            self.pending.append(struct.pack('<BBBBI', 1, 132, len(chunk), 0, self.boot) + b''.join(chunk))

    # ---- link ------------------------------------------------------------------------------------
    def _info(self, now):
        b = bytearray(76)
        struct.pack_into('<BBBBI', b, 0, 1, 128, 0, 0, self.boot)
        struct.pack_into('<III', b, 8, *UID)
        struct.pack_into('<IIII', b, 20, now, 2, 1, self.core.api_setting(1) or 15)
        struct.pack_into('<III', b, 52, 32, 40, 500)
        struct.pack_into('<III', b, 64, self.ep.next_rx, self.ep.next_tx, self.last_request)
        return bytes(b)

    def _write(self, frame):
        try:
            return os.write(self.master, frame) == len(frame)
        except (BlockingIOError, OSError):
            return False

    def step(self):
        with self.lock:
            now = self.now_ms()
            gap = now - getattr(self, 'last_step', now)
            self.last_step = now
            if gap > 100:
                self.stalls.append((time.time(), gap))
            if time.monotonic() - self.hello >= 1.0:
                self._write(discovery_frame(self.boot, self._info(now)))
                self.hello = time.monotonic()
            try:
                self.ep.feed(os.read(self.master, 65536))
            except (BlockingIOError, OSError):
                pass
            replies = []
            while self.ep.rx:
                _, payload = self.ep.receive()
                if payload[:2] != b'\x01\x01':
                    continue                              # sample ACKs etc.
                out = ctypes.create_string_buffer(256)
                n = self.core.api_command(payload, len(payload), now, out, 256)
                if n > 0:
                    replies.append(out.raw[:n])
                    op, rid, arg = payload[2], struct.unpack_from('<I', payload, 8)[0], \
                        struct.unpack_from('<i', payload, 16)[0]
                    self.last_request = max(self.last_request, rid)
                    self.commands.append((time.time(), op, arg, out.raw[3]))
                    if len(self.commands) > 20000:
                        del self.commands[:10000]
            self.core.api_tick(now)
            if self.core.api_acquiring():
                self._emit(self._rows_due(now * 1000))
            self.pending[:0] = replies                     # command results first
            while self.pending and self.ep.send(self.pending[0]) is not None:
                self.pending.pop(0)
            if len(self.pending) > 2000:                    # host not reading: drop the oldest (spool overflow)
                del self.pending[:len(self.pending) - 2000]
            self.ep.service(now, self._write)

    def state(self):
        return dict(state=self.core.api_state(), duty=self.core.api_duty() / 100,
                    acquiring=bool(self.core.api_acquiring()), scenario=self.scenario, i2c=self.i2c_ok)

    def run(self):
        while not self.stop_event.is_set():
            self.step()
            time.sleep(0.002)

    def start(self):
        self.thread = threading.Thread(target=self.run, daemon=True, name='board-emulator')
        self.thread.start()
        return self

    def close(self):
        self.stop_event.set()
        if getattr(self, 'thread', None):
            self.thread.join(2)
        for fd in (self.master, self.slave):
            try:
                os.close(fd)
            except OSError:
                pass


BAUD_BYTES_PER_MS = 115200 / 10 / 1000                # 8N1: 11.52 bytes per millisecond
FAST_SENSORS = (1, 5)                                  # fast acquisition task: ADXL345 (+ encoder)


def build_twin(out_dir):
    lib = Path(out_dir) / 'fw_twin.so'
    proto = ROOT / 'Components/UART_Link/uart_protocol.c'
    subprocess.run(['gcc', '-std=c11', '-O1', '-shared', '-fPIC', '-I' + str(ROOT / 'App/Inc'),
                    '-I' + str(ROOT / 'Components/UART_Link'),
                    str(ROOT / 'App/Src/app_core.c'), str(ROOT / 'Components/UART_Link/uart_link.c'),
                    str(proto), str(ROOT / 'Tests/Application/fw_twin.c'), '-o', str(lib)], check=True)
    c = ctypes.CDLL(str(lib))
    u32, i32, sz = ctypes.c_uint32, ctypes.c_int32, ctypes.c_size_t
    c.twin_init.argtypes = [u32, u32]
    c.twin_push.argtypes = [ctypes.c_int, ctypes.c_uint8, ctypes.c_uint8, i32, i32, i32, i32, ctypes.c_uint64]
    c.twin_push.restype = ctypes.c_int
    c.twin_rx.argtypes = [ctypes.c_void_p, sz]
    c.twin_tx_frame.argtypes = [ctypes.c_void_p, sz]
    c.twin_tx_frame.restype = sz
    c.twin_step.argtypes = [u32]
    c.twin_state.restype = u32
    c.twin_duty.restype = i32
    c.twin_faults.restype = u32
    c.twin_setting.argtypes = [ctypes.c_uint]
    c.twin_setting.restype = u32
    c.twin_counters.argtypes = [ctypes.c_void_p]
    c.twin_fault.argtypes = [u32]
    c.twin_set_retry.argtypes = [u32]
    c.twin_link.argtypes = [ctypes.c_void_p]
    return c


class _TwinCore:
    """The api_* names Board's sensor playback uses, answered by the firmware twin."""

    def __init__(self, c):
        self.c = c

    def api_duty(self):
        return self.c.twin_duty()

    def api_acquiring(self):
        return self.c.twin_acquiring()

    def api_setting(self, key):
        return self.c.twin_setting(key)

    def api_state(self):
        return self.c.twin_state()


class TwinBoard(Board):
    """Board emulator built on the FIRMWARE TWIN (Tests/Application/fw_twin.c): the real app_core.c plus the real
    firmware UART stack (Components/UART_Link: uart_link.c + uart_protocol.c) and app_runtime.c's task logic
    (command/urgent queues with stop epochs, result queue, outstanding limit, 32-record spool released only by the
    PC's STORED acks, 40 ms batches of <= 6 records, sample queues 32/16 with GAP flags, INFO + HEALTH every 1 s),
    stepped once per millisecond.  Python adds: the 115200 baud wire in both directions, optional line noise
    (bit errors / lost bytes), sensor data from recordings, I2C failure modes, reboot."""

    def __init__(self, scenario='healthy-10', boot=None, workdir=None):
        self.noise_ber = 0.0                             # probability per byte of one flipped bit
        self.noise_drop = 0.0                            # probability per byte of a lost byte
        self.i2c_mode = 'ok'                             # ok | errors (status != 0) | silent
        super().__init__(scenario, boot, workdir)

    def _build(self):
        self.twin = build_twin(self.tmp)
        self.core = _TwinCore(self.twin)

    def i2c(self, ok, mode='errors'):
        self.i2c_ok = bool(ok)
        self.i2c_mode = 'ok' if ok else mode

    def noise(self, ber=0.0, drop=0.0):
        self.noise_ber, self.noise_drop = float(ber), float(drop)

    def drop_frames(self, n=1):
        """Lose the next n whole board -> PC frames (deterministic link-loss test)."""
        self.drop_next = int(n)

    def fault(self, cause):
        with self.lock:
            self.twin.twin_fault(cause)

    def set_retry(self, ms):
        """What-if only: the firmware uses 250 ms (App/Src/app_uart.c)."""
        with self.lock:
            self.retry_ms = int(ms)
            self.twin.twin_set_retry(self.retry_ms)

    def _reset(self, boot):
        self.boot = boot or random.randrange(1, 0x7FFFFFFF)
        self.t0 = time.monotonic()
        self.ms = 0
        self.twin.twin_init(self.boot, 0)
        if getattr(self, 'retry_ms', None):
            self.twin.twin_set_retry(self.retry_ms)
        self.rx_queue = bytearray()                      # PC -> board bytes waiting for the wire
        self.tx_frame = b''                              # board -> PC frame on the wire
        self.tx_pos = 0
        self.rx_budget = self.tx_budget = 0.0
        self.parse = bytearray()                         # passive decoder of PC frames (command log)
        self.seen_ids = set()
        self.record = 0
        self.seq = {1: 0, 2: 0, 3: 0, 4: 0}
        self.cursor = None
        self.last_duty = 0
        self.idle_next = {1: 0, 2: 0, 3: 0, 4: 0}
        # a board reset does not cool the motor or change the room: keep the last physical values
        self.last_vals = getattr(self, 'last_vals', {})
        self.join = {}
        self.lost_samples = 0

    def now_ms(self):
        return self.ms

    def _corrupt(self, data):
        if not (self.noise_ber or self.noise_drop) or not data:
            return data
        out = bytearray()
        for b in data:
            if self.noise_drop and random.random() < self.noise_drop:
                continue
            if self.noise_ber and random.random() < self.noise_ber:
                b ^= 1 << random.randrange(8)
            out.append(b)
        return bytes(out)

    def _log_pc_bytes(self, data):
        for byte in data:
            if byte:
                if len(self.parse) < 300:
                    self.parse.append(byte)
                continue
            frame, self.parse = bytes(self.parse), bytearray()
            if not frame:
                continue
            try:
                kind, _, _, payload = link.decode(frame)
            except ValueError:
                continue
            if kind == link.DATA and payload[:2] == b'\x01\x01' and len(payload) >= 20:
                op, rid = payload[2], struct.unpack_from('<I', payload, 8)[0]
                if rid not in self.seen_ids:
                    self.seen_ids.add(rid)
                    self.commands.append((time.time(), op, struct.unpack_from('<i', payload, 16)[0], None))
                    if len(self.commands) > 20000:
                        del self.commands[:10000]

    def _emit(self, rows):
        for t, sen, flags, status, v0, v1, v2 in rows:
            if sen in (1, 2, 4) and self.i2c_mode == 'silent':
                continue
            if sen in (1, 2, 4) and self.i2c_mode == 'errors':
                status, v0, v1, v2 = -1, 0, 0, 0             # HAL_I2C error: the sample still goes out
            elif status == 0:
                self.last_vals[sen] = (flags, status, v0, v1, v2)
                self._remember(sen, (v0, v1, v2))
            if self.twin.twin_push(1 if sen in FAST_SENSORS else 0, sen, flags & ~0x2, status, v0, v1, v2,
                                   int(t)) == 0:
                self.lost_samples += 1

    def step(self):
        with self.lock:
            target = int((time.monotonic() - self.t0) * 1000)
            try:
                data = os.read(self.master, 65536)
            except (BlockingIOError, OSError):
                data = b''
            if data:
                self._log_pc_bytes(data)
                self.rx_queue += self._corrupt(data)
            if target - self.ms > 200:                   # host stalled us (should not happen): no catch-up storm
                self.stalls.append((time.time(), target - self.ms))
                self.ms = target - 200
            while self.ms < target:
                self.ms += 1
                self._millisecond()

    def _millisecond(self):
        tw = self.twin
        # PC -> board wire
        self.rx_budget = min(self.rx_budget + BAUD_BYTES_PER_MS, 64)
        n = int(self.rx_budget)
        if n and self.rx_queue:
            chunk = bytes(self.rx_queue[:n])
            del self.rx_queue[:len(chunk)]
            self.rx_budget -= len(chunk)
            tw.twin_rx(chunk, len(chunk))
        # sensors (rows due at this millisecond, re-stamped to board time)
        if tw.twin_acquiring():
            self._emit(self._rows_due(self.ms * 1000))
        tw.twin_step(self.ms)
        # board -> PC wire (DMA): one frame at a time at 115200 baud
        if not self.tx_frame:
            buf = ctypes.create_string_buffer(512)
            k = tw.twin_tx_frame(buf, 512)
            if k:
                self.tx_frame, self.tx_pos, self.tx_budget = buf.raw[:k], 0, 0.0
                self.tx_lost = getattr(self, 'drop_next', 0) > 0
                if self.tx_lost:
                    self.drop_next -= 1
        if self.tx_frame:
            self.tx_budget += BAUD_BYTES_PER_MS
            k = int(self.tx_budget)
            if k:
                part = self.tx_frame[self.tx_pos:self.tx_pos + k]
                self.tx_pos += len(part)
                self.tx_budget -= len(part)
                if not getattr(self, 'tx_lost', False):
                    self._write(self._corrupt(part))
                if self.tx_pos >= len(self.tx_frame):
                    self.tx_frame = b''
                    tw.twin_tx_done()

    def _write(self, data):
        try:
            os.write(self.master, data)
        except (BlockingIOError, OSError):
            pass                                         # PC not reading: bytes lost like on a real UART
        return True

    def state(self):
        c = (ctypes.c_uint32 * 10)()
        self.twin.twin_counters(c)
        lk = (ctypes.c_uint32 * 8)()
        self.twin.twin_link(lk)
        link_info = dict(zip(('win', 'next_tx', 'highest_sent', 'next_rx', 'dups', 'rx_backpressure', 'ul_queue',
                              'oldest_unacked'), lk))
        names = ('retransmits', 'invalid_frames', 'rx_overflows', 'fast_pauses', 'slow_pauses', 'rejected',
                 'outstanding', 'spool', 'committed', 'io_errors')
        return dict(state=self.twin.twin_state(), duty=self.twin.twin_duty() / 100,
                    acquiring=bool(self.twin.twin_acquiring()), scenario=self.scenario, i2c=self.i2c_ok,
                    faults=self.twin.twin_faults(), lost_samples=self.lost_samples,
                    panicked=bool(self.twin.twin_panicked()), link=link_info, **dict(zip(names, c)))

    def run(self):
        while not self.stop_event.is_set():
            self.step()
            time.sleep(0.0005)


def _serve(conn, scenario, engine='twin'):
    if engine == 'fwsim':                                 # the real firmware on the simulated STM32 (tools/fwsim.py)
        from tools.fwsim import FwSimBoard
        b = FwSimBoard(scenario, log=str(ROOT / 'App/Data/fwsim/server-board.log'))
    else:
        b = (TwinBoard if engine == 'twin' else Board)(scenario).start()
    conn.send(b.port)
    while True:
        try:
            name, args = conn.recv()
        except EOFError:
            break
        if name == 'close':
            b.close()
            conn.send(None)
            break
        try:
            if name in ('boot', 'commands', 'scenario', 'stalls', 'rx_log', 'reports'):
                conn.send(('ok', list(getattr(b, name)) if name in ('commands', 'stalls', 'rx_log', 'reports')
                           else getattr(b, name)))
            else:
                conn.send(('ok', getattr(b, name)(*args)))
        except Exception as exc:
            conn.send(('err', repr(exc)))


class RemoteBoard:
    """The same Board in its own process: like the real board, it keeps running at its own pace however busy
    the PC side is (in one process the GIL would starve the emulator during monitor computations)."""

    def __init__(self, scenario='healthy-10', engine='twin'):
        import multiprocessing as mp
        ctx = mp.get_context('spawn')
        self.conn, child = ctx.Pipe()
        self.proc = ctx.Process(target=_serve, args=(child, scenario, engine), daemon=True)
        self.proc.start()
        if not self.conn.poll(120):                      # child failed (compile error, bad scenario...)
            self.proc.terminate()
            raise RuntimeError('kart emülatörü başlamadı (exit %s)' % self.proc.exitcode)
        self.port = self.conn.recv()
        self.plock = threading.Lock()

    def start(self):
        return self

    def _call(self, name, *args):
        with self.plock:
            self.conn.send((name, args))
            kind, value = self.conn.recv()
        if kind == 'err':
            raise RuntimeError(value)
        return value

    def state(self):
        return self._call('state')

    def set_scenario(self, sid):
        return self._call('set_scenario', sid)

    def i2c(self, ok, *mode):
        return self._call('i2c', ok, *mode)

    def noise(self, ber=0.0, drop=0.0):
        return self._call('noise', ber, drop)

    def fault(self, cause):
        return self._call('fault', cause)

    def set_retry(self, ms):
        return self._call('set_retry', ms)

    def drop_frames(self, n=1):
        return self._call('drop_frames', n)

    def reboot(self):
        return self._call('reboot')

    def sim(self, line):
        return self._call('sim', line)

    def inject_rx(self, flags=1, byte=0x55, n=1):
        return self._call('inject_rx', flags, byte, n)

    def framing_errors(self, on):
        return self._call('framing_errors', on)

    @property
    def reports(self):
        return self._call('reports')

    @property
    def boot(self):
        return self._call('boot')

    @property
    def commands(self):
        return self._call('commands')

    @property
    def stalls(self):
        return self._call('stalls')

    def close(self):
        try:
            with self.plock:
                self.conn.send(('close', ()))
                self.conn.recv()
        except Exception:
            pass
        self.proc.join(3)
        if self.proc.is_alive():
            self.proc.terminate()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--scenario', default='healthy-10')
    ap.add_argument('--control', help='komut dosyası (scenario X | i2c off | i2c on | reboot)')
    ap.add_argument('--engine', choices=('twin', 'core'), default='twin',
                    help='twin: firmware ikizi (gerçek UART yığını, spool, 115200 baud); core: yalnız app_core.c')
    ap.add_argument('--link', help='/dev/pts/N için sabit bir sembolik bağlantı yolu (ör. /tmp/motorscope-board)')
    a = ap.parse_args()
    b = (TwinBoard if a.engine == 'twin' else Board)(a.scenario).start()
    if a.link:
        if os.path.islink(a.link):
            os.unlink(a.link)
        os.symlink(b.port, a.link)
    print('KART EMÜLATÖRÜ hazır: port %s%s, senaryo %s' % (b.port, ' (%s)' % a.link if a.link else '', a.scenario),
          flush=True)
    seen = 0
    last = None
    try:
        while True:
            time.sleep(0.5)
            if a.control and os.path.exists(a.control):
                lines = Path(a.control).read_text().splitlines()
                for line in lines[seen:]:
                    w = line.split()
                    if w[:1] == ['scenario'] and len(w) == 2:
                        b.set_scenario(w[1])
                    elif w == ['i2c', 'off']:
                        b.i2c(False)
                    elif w == ['i2c', 'on']:
                        b.i2c(True)
                    elif w == ['reboot']:
                        b.reboot()
                    print('[%s] emülatör: %s' % (time.strftime('%H:%M:%S'), line), flush=True)
                seen = len(lines)
            st = b.state()
            if st != last:
                print('[%s] kart: durum %d, duty %.0f %%, ölçüm %s, senaryo %s, I2C %s' % (
                    time.strftime('%H:%M:%S'), st['state'], st['duty'], 'açık' if st['acquiring'] else 'kapalı',
                    st['scenario'], 'tamam' if st['i2c'] else 'KİLİTLİ'), flush=True)
                last = st
    except KeyboardInterrupt:
        pass
    finally:
        b.close()


if __name__ == '__main__':
    main()

#!/usr/bin/env python3
"""Interactive 115200 UART console using the firmware's CRC/COBS protocol."""

import argparse
import selectors
import sys
import time
import struct
import json
from collections import deque

if __package__:
    from . import gateway, api_v1
else:
    import gateway
    import api_v1
NAMES = {1: "ADXL345", 2: "INA226", 3: "NTC", 4: "BME280", 5: "ENCODER"}
OPS = api_v1.OPS


class DisplayStore(gateway.Store):
    def __init__(self, device, filename):
        super().__init__(filename, device, "bench-" + device, "motor", "bench:v2")
        self.last = {}

    def commit_sample(self, payload):
        ack = super().commit_sample(payload)
        sensor = payload[2]
        now = time.monotonic()
        if now - self.last.get(sensor, 0) >= 1:
            self.last[sensor] = now
            boot, record, stamp, seq, status, a, b, c = struct.unpack_from("<IIQIiiii", payload, 4)
            if status:
                value = f"ERROR driver_rc={status} (values invalid)"
            elif sensor == 1:
                value = f"raw xyz=({a},{b},{c})"
            elif sensor == 2:
                value = f"I={a/1e6:.6f}A V={b/1000:.3f}V P={c/1000:.3f}W"
            elif sensor == 3:
                value = f"T={a/1000:.3f}C ADC={b} R={c}ohm"
            elif sensor == 4:
                value = f"T={a/1000:.3f}C P={b}Pa RH={c/1000:.3f}%"
            else:
                position = ((c & 0xFFFFFFFF) << 32) | (b & 0xFFFFFFFF)
                if position & (1 << 63):
                    position -= 1 << 64
                value = f"RPM={a/1000:.3f} position={position}"
            print(f"RX {NAMES[sensor]} seq={seq} flags=0x{payload[3]:02x} {value}", flush=True)
        return ack


def discover(data, encoded):
    for byte in data:
        if byte:
            encoded.append(byte)
            if len(encoded) > 280:
                encoded.clear()
        elif encoded:
            frame = bytes(encoded)
            encoded.clear()
            try:
                kind, session, seq, payload = gateway.link.decode(frame)
                if (
                    kind == 3
                    and seq == 0
                    and len(payload) == 76
                    and payload[:2] == b"\x01\x80"
                    and struct.unpack_from("<I", payload, 4)[0] == session
                ):
                    uid = "".join(f"{v:08x}" for v in struct.unpack_from("<III", payload, 8))
                    return uid, b"\0" + frame + b"\0"
            except ValueError:
                pass
    return None, None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("port")
    parser.add_argument("--baud", type=int, default=115200)
    parser.add_argument("--db", default="motor-bench.sqlite")
    args = parser.parse_args()
    import serial

    selector = selectors.DefaultSelector()
    selector.register(sys.stdin, selectors.EVENT_READ)
    g = None
    encoded = bytearray()
    frames = deque()
    offset = 0
    last_hb = 0
    auto_hb = True
    state = 0
    running = True

    def write(frame):
        if len(frames) >= 8:
            return False
        frames.append(frame)
        return True

    print(
        "Commands: status | start | stopacq | arm | duty PERCENT (-100..100) | stop | disarm | estop | clear | hb on/off | quit"
    )
    print(
        "API v1.1: caps | config | set KEY INTEGER | diag [0..5] | sensor 1..5 | defaults | statusx"
    )
    print("Waiting for device discovery. Motor remains stopped until arm + duty.")
    with serial.Serial(args.port, args.baud, timeout=0, write_timeout=0) as port:
        try:
            while running:
                now = time.monotonic_ns() // 1000000
                data = port.read(4096)
                if g is None:
                    uid, first = discover(data, encoded)
                    if uid:
                        print("Device UID=" + uid, flush=True)
                        g = gateway.Gateway(DisplayStore(uid, args.db))
                        data = first
                if g:
                    previous = g.boot
                    g.feed(data, now)
                    if previous != g.boot:
                        state = 0
                        frames.clear()
                        offset = 0
                        print(f"BOOT session={g.boot}; previous ARM token invalidated", flush=True)
                        g.command(1, now)
                    while g.results:
                        payload = g.results.popleft()
                        op, result = payload[2:4]
                        _, request, state, duty, faults, token, device_ms = struct.unpack_from(
                            "<IIIiIII", payload, 4
                        )
                        if op != 8 or result:
                            print(
                                f"ACK id={request} op={op} result={result} state={state} duty={duty/100:.2f}% faults=0x{faults:x}",
                                flush=True,
                            )
                    while g.api_results:
                        reply = g.api_results.popleft()
                        state = reply["state"]
                        print("API " + json.dumps(reply, ensure_ascii=False), flush=True)
                    if auto_hb and state in (1, 2) and now - last_hb >= 100:
                        if g.command(8, now) is not None:
                            last_hb = now
                    g.service(now, write)
                for key, event in selector.select(0):
                    line = sys.stdin.readline()
                    if not line:
                        running = False
                        break
                    words = line.lower().split()
                    if not words:
                        continue
                    if words[0] == "quit":
                        running = False
                        break
                    if words[0] == "help":
                        print(
                            "status start stopacq arm duty <percent> stop disarm estop clear hb on/off quit; caps config set KEY INTEGER diag [0..5] sensor 1..5 defaults statusx"
                        )
                        print("Setting keys:", ", ".join(api_v1.SETTING_IDS))
                        continue
                    if words[0] == "hb" and len(words) == 2 and words[1] in ("on", "off"):
                        auto_hb = words[1] == "on"
                        print("Automatic heartbeat", auto_hb)
                        continue
                    if not g or not g.boot:
                        print("Device not discovered yet")
                        continue
                    try:
                        op = OPS[words[0]]
                        if op == 3:
                            if len(words) != 2:
                                raise ValueError("usage: duty -100..100")
                            value = float(words[1])
                            if not -100 <= value <= 100:
                                raise ValueError("duty range -100..100")
                            arg = round(value * 100)
                        elif op == 13:
                            if len(words) != 3:
                                raise ValueError("usage: set KEY INTEGER")
                            arg = api_v1.setting_argument(words[1], int(words[2], 0))
                        elif op in (14, 15):
                            if op == 14 and len(words) == 1:
                                arg = 0
                            elif len(words) == 2:
                                arg = int(words[1], 0)
                            else:
                                raise ValueError("usage: diag [0..5] or sensor 1..5")
                        else:
                            if len(words) != 1:
                                raise ValueError("unexpected argument")
                            arg = 0
                        request = g.command(op, now, arg)
                        print(
                            (
                                f"TX id={request} command={words[0]} arg={arg}"
                                if request is not None
                                else "Not queued: wait for STATUS/time sync or queue capacity"
                            ),
                            flush=True,
                        )
                    except (KeyError, ValueError) as ex:
                        print("Invalid command:", ex)
                if frames:
                    try:
                        n = port.write(frames[0][offset:])
                    except serial.SerialTimeoutException:
                        n = 0
                    offset += n
                    if offset == len(frames[0]):
                        frames.popleft()
                        offset = 0
                time.sleep(0.001)
        except KeyboardInterrupt:
            pass
        finally:
            # Best-effort ESTOP; heartbeat watchdog also disarms after disconnect.
            if g and g.boot:
                frames.clear()
                offset = 0
                now = time.monotonic_ns() // 1000000
                g.command(6, now)
                for _ in range(20):
                    g.service(time.monotonic_ns() // 1000000, write)
                    if frames:
                        try:
                            n = port.write(frames[0][offset:])
                            offset += n
                            if offset == len(frames[0]):
                                frames.popleft()
                                offset = 0
                        except serial.SerialTimeoutException:
                            pass
                    g.feed(port.read(4096), time.monotonic_ns() // 1000000)
                    time.sleep(0.01)
                g.store.db.close()


if __name__ == "__main__":
    main()

"""Run the real serial CLI over a PTY against the C application state machine."""

import unittest

if __name__ != '__main__':
    raise unittest.SkipTest('compiled C bridge harness: run sh Tests/Application/run.sh')

import ctypes
import os
import pty
import subprocess
import sys
import time
import struct
import selectors
import tempfile
import zlib
from pathlib import Path

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root / "App/PC"))
import gateway

lib = ctypes.CDLL(sys.argv[1])
lib.bench_init()
lib.bench_command.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p]
output = (ctypes.c_ubyte * 32)()
master, slave = pty.openpty()
os.set_blocking(master, False)
boot = 123
endpoint = gateway.link.Endpoint(boot, boot ^ 0xA5A5A5A5)


def discovery(now):
    payload = struct.pack(
        "<BBBB18I", 1, 128, 0, 0, boot, 1, 2, 3, now, 2, 1, 100, 10, 5, 1, 20, 32, 40, 500, 1, 1, 0
    )
    raw = struct.pack("<BBIIH", 1, 3, boot, 0, len(payload)) + payload
    raw += struct.pack("<I", zlib.crc32(raw))
    encoded = bytearray([0, 0])
    code_at = 1
    code = 1
    for b in raw:
        if b == 0:
            encoded[code_at] = code
            code_at = len(encoded)
            encoded.append(0)
            code = 1
        else:
            encoded.append(b)
            code += 1
    encoded[code_at] = code
    encoded.append(0)
    return bytes(encoded)


with tempfile.TemporaryDirectory() as temp:
    proc = subprocess.Popen(
        [
            sys.executable,
            str(root / "App/PC/console.py"),
            os.ttyname(slave),
            "--db",
            temp + "/test.sqlite",
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        bufsize=0,
    )
    os.set_blocking(proc.stdout.fileno(), False)
    text = ""
    start = time.monotonic()
    sent = False
    hello = 0
    sample_sent = False
    pending = []
    seen = []

    def pump(duration):
        global text, hello, sample_sent
        end = time.monotonic() + duration
        while time.monotonic() < end:
            now = 100 + int((time.monotonic() - start) * 1000)
            if time.monotonic() - hello > 0.5:
                os.write(master, discovery(now))
                hello = time.monotonic()
            try:
                endpoint.feed(os.read(master, 4096))
            except BlockingIOError:
                pass
            while endpoint.rx:
                _, payload = endpoint.receive()
                if payload[:2] == b"\x01\x01":
                    n = lib.bench_command(payload, now, output)
                    assert n == 32
                    pending.append(bytes(output))
                    seen.append(payload[2])
                    if payload[2] == 9 and not sample_sent:
                        pending.append(
                            struct.pack(
                                "<BBBBIIQIiiii",
                                1,
                                130,
                                3,
                                4,
                                123,
                                1,
                                now * 1000,
                                1,
                                0,
                                25000,
                                2048,
                                10000,
                            )
                        )
                        sample_sent = True
            while pending and endpoint.send(pending[0]) is not None:
                pending.pop(0)
            endpoint.service(now, lambda frame: os.write(master, frame) == len(frame))
            lib.bench_tick(now)
            try:
                text += os.read(proc.stdout.fileno(), 65536).decode()
            except BlockingIOError:
                pass
            if proc.poll() is not None:
                break
            time.sleep(0.002)

    def command(line, op):
        proc.stdin.write((line + "\n").encode())
        proc.stdin.flush()
        pump(0.25)
        assert f"op={op} result=0" in text, (line, text)

    pump(0.5)
    command("status", 1)
    command("start", 9)
    command("arm", 2)
    command("duty 10", 3)
    pump(0.7)  # automatic heartbeat keeps C motor armed beyond 500ms
    command("status", 1)
    assert "state=2 duty=10.00%" in text, text
    command("stop", 4)
    command("estop", 6)
    command("clear", 7)
    assert "RX NTC" in text and "T=25.000C" in text, text
    command("arm", 2)
    proc.stdin.write(b"hb off\n")
    proc.stdin.flush()
    pump(0.8)
    proc.stdin.write(b"status\n")
    proc.stdin.flush()
    pump(0.25)
    assert "state=3" in text and "faults=0x2" in text, text
    proc.stdin.write(b"quit\n")
    proc.stdin.flush()
    pump(0.5)
    proc.wait(timeout=3)
    assert proc.returncode == 0, text
    assert 8 in seen and sample_sent
    print(
        "CONSOLE PASS: PTY serial discovery, C command results, ARM/DUTY/STOP/ESTOP/CLEAR, live NTC decode, auto heartbeat and disconnect timeout"
    )
    print(text)
os.close(master)
os.close(slave)

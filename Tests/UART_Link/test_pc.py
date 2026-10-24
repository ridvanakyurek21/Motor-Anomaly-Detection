"""Independent Python zlib/struct codec against compiled C + full duplex peer."""

import ctypes as C
from collections import deque
import importlib.util
from pathlib import Path
import random
import sys

path = Path(__file__).resolve().parents[2] / "App/PC/transport.py"
spec = importlib.util.spec_from_file_location("pc_link", path)
pc = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = pc
spec.loader.exec_module(pc)
lib = C.CDLL(sys.argv[1])
ByteArray = C.c_ubyte * 280
lib.UP_Encode.argtypes = [
    C.c_uint8,
    C.c_uint32,
    C.c_uint32,
    C.c_void_p,
    C.c_size_t,
    C.c_void_p,
    C.c_size_t,
    C.POINTER(C.c_size_t),
]
lib.bridge_feed.argtypes = [C.c_void_p, C.c_size_t]
lib.bridge_send.argtypes = [C.c_void_p, C.c_size_t]
lib.bridge_service.argtypes = [C.c_uint32]
rng = random.Random(926451)
wire = ByteArray()
size = C.c_size_t()
for i in range(10000):
    payload = rng.randbytes(i % 257)
    session = rng.randrange(1, 2**32)
    seq = rng.randrange(1, 2**32 - 1)
    assert (
        lib.UP_Encode(pc.DATA, session, seq, payload, len(payload), wire, 280, C.byref(size)) == 0
    )
    c_wire = bytes(wire[: size.value])
    py_wire = pc.encode(pc.DATA, session, seq, payload)
    assert c_wire == py_wire
    assert pc.decode(c_wire[1:-1]) == (pc.DATA, session, seq, payload)

# Discovery bypasses DATA windows, but uses the same CRC/COBS codec.
for length in range(257):
    payload = bytes([length & 255]) * length
    assert lib.UP_Encode(3, 123, 0, payload, length, wire, 280, C.byref(size)) == 0
    assert pc.decode(bytes(wire[1 : size.value - 1])) == (3, 123, 0, payload)
assert lib.UP_Encode(3, 123, 1, b"", 0, wire, 280, C.byref(size)) < 0

# Cross-language ordered delivery over imperfect wire; both producers retain on full.
assert lib.bridge_init() == 0
endpoint = pc.Endpoint(2, 1, 30)
expected_c, expected_py = deque(), deque()
py_wire_queue = deque()
produced_c = produced_py = delivered_c = delivered_py = 0


def enqueue(frame):
    if len(py_wire_queue) == 8:
        return False
    py_wire_queue.append(frame)
    return True


def damage(frame):
    mode = rng.randrange(25)
    if mode == 0:
        return b""
    if mode == 1:
        frame = bytearray(frame)
        frame[len(frame) // 2] ^= 0x10
        return bytes(frame)
    if mode == 2:
        return frame[: len(frame) // 2]
    if mode == 3:
        return frame + frame
    return frame


def cycle(now, lossy):
    global delivered_c, delivered_py
    assert lib.bridge_service(now) in (0, 1)
    endpoint.service(now, enqueue)
    n = lib.bridge_wire(wire)
    if n:
        frame = bytes(wire[:n])
        endpoint.feed(damage(frame) if lossy else frame)
    if py_wire_queue:
        frame = py_wire_queue.popleft()
        frame = damage(frame) if lossy else frame
        assert lib.bridge_feed(frame, len(frame)) == 0
    while True:
        n = lib.bridge_receive(wire)
        if n < 0:
            break
        assert bytes(wire[:n]) == expected_c.popleft()
        delivered_c += 1
    while endpoint.rx:
        seq, data = endpoint.receive()
        assert seq == delivered_py + 1
        assert data == expected_py.popleft()
        delivered_py += 1


for now in range(30000):
    if now % 3 == 0:
        data = rng.randbytes(now % 257)
        result = lib.bridge_send(data, len(data))
        assert result in (0, 1)
        if result == 0:
            expected_py.append(data)
            produced_c += 1
        if endpoint.send(data) is not None:
            expected_c.append(data)
            produced_py += 1
    cycle(now, True)
for now in range(30000, 50000):
    cycle(now, False)
    if not lib.bridge_pending() and not endpoint.tx and not expected_c and not expected_py:
        break
assert not expected_c and not expected_py
assert not lib.bridge_pending() and not endpoint.tx
assert produced_c == delivered_py and produced_py == delivered_c


# SerialPump never drops a prefix when writes accept only a few bytes or zero.
class PartialSerial:
    def __init__(self):
        self.output = bytearray()
        self.calls = 0

    def read(self, _):
        return b""

    def write(self, data):
        self.calls += 1
        n = min(len(data), self.calls % 7)
        self.output.extend(data[:n])
        return n


serial = PartialSerial()
ep = pc.Endpoint(1, 2)
pump = pc.SerialPump(serial, ep)
frames = [pc.encode(pc.DATA, 1, i + 1, rng.randbytes(i * 32)) for i in range(8)]
for frame in frames:
    assert pump.enqueue(frame)
assert not pump.enqueue(b"overflow")
for _ in range(2000):
    pump.poll(0)
    if not pump.queue:
        break
assert bytes(serial.output) == b"".join(frames)
assert not pump.queue
# Reject stale/wrong-session/impossible ACK, preserve rejected producer packet.
ep = pc.Endpoint(1, 2)
assert ep.send(b"x") == 1
ep.feed(pc.encode(pc.ACK, 1, 1))
assert len(ep.tx) == 1 and ep.invalid_frames == 1
for _ in range(7):
    assert ep.send(b"x") is not None
assert ep.send(b"retain me") is None
print(
    f"PC/C: 10,000 identical codec vectors; 30,000 lossy full-duplex steps; "
    f"{delivered_c}+{delivered_py} payloads delivered; partial/zero serial writes passed"
)

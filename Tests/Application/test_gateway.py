import unittest

if __name__ != '__main__':
    raise unittest.SkipTest('compiled C bridge harness: run sh Tests/Application/run.sh')

import importlib.util
from pathlib import Path
import sqlite3
import struct
import sys
import tempfile

spec = importlib.util.spec_from_file_location(
    "gateway", Path(__file__).resolve().parents[2] / "App/PC/gateway.py"
)
g = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = g
spec.loader.exec_module(g)
UID = "000000010000000200000003"


def sample(record, boot=123):
    return struct.pack(
        "<BBBBIIQIiiii", 1, 130, 1, 1, boot, record, 1000 * record, record, 0, -1, 2, 3
    )


def discovery(boot, payload):
    # Independent raw-frame construction for out-of-band type 3.
    raw = struct.pack("<BBIIH", 1, 3, boot, 0, len(payload)) + payload
    raw += struct.pack("<I", g.link.zlib.crc32(raw))
    out = bytearray([0, 0])
    code_at = 1
    code = 1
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


def info(boot):
    return struct.pack(
        "<BBBB18I", 1, 128, 0, 0, boot, 1, 2, 3, 100, 1, 0, 100, 10, 5, 1, 20, 32, 40, 500, 1, 1, 0
    )


with tempfile.TemporaryDirectory() as temp:
    filename = str(Path(temp) / "test.sqlite")
    store = g.Store(filename, UID, "install-1", "motor-1", "profile-1:v2")
    assert struct.unpack_from("<I", store.commit_sample(sample(2)), 8)[0] == 0
    assert struct.unpack_from("<I", store.commit_sample(sample(1)), 8)[0] == 2
    assert struct.unpack_from("<I", store.commit_sample(sample(1)), 8)[0] == 2
    assert store.db.execute("SELECT COUNT(*) FROM samples").fetchone()[0] == 2
    altered = bytearray(sample(1))
    altered[-1] ^= 1
    try:
        store.commit_sample(bytes(altered))
        assert False, "ID collision was accepted"
    except ValueError:
        pass
    store.db.close()
    store = g.Store(filename, UID, "install-1", "motor-1", "profile-1:v2")
    assert struct.unpack_from("<I", store.commit_sample(sample(3)), 8)[0] == 3
    try:
        g.Store(filename, UID, "install-1", "DIFFERENT MOTOR", "profile-1:v2")
        assert False, "installation mapping changed"
    except ValueError:
        pass
    # SQLite write denial must propagate; never construct a successful storage ACK.
    store.db.execute("PRAGMA query_only=ON")
    try:
        store.commit_sample(sample(4))
        assert False, "ACK produced with read-only database"
    except sqlite3.OperationalError:
        pass
    store.db.execute("PRAGMA query_only=OFF")
    assert store.db.execute("SELECT COUNT(*) FROM samples").fetchone()[0] == 3
    gateway = g.Gateway(store)
    hello = discovery(123, info(123))
    for byte in hello:
        gateway.feed(bytes([byte]), 5000)
    assert gateway.boot == 123 and gateway.endpoint.next_rx == 1
    first_id = gateway.command(9, 5000)          # unique high ID, never below the device's last + 32
    assert first_id >= 33 and first_id >= 0xE0000000
    outbound = []
    gateway.service(5000, lambda b: outbound.append(b) or True)
    decoded = [g.link.decode(w[1:-1]) for w in outbound]
    cmd = next(p for kind, session, seq, p in decoded if kind == 1)
    assert len(cmd) == 24 and cmd[2] == 9
    assert struct.unpack_from("<I", cmd, 12)[0] == 1100
    # C application codec and Python gateway agree byte-for-byte.
    import ctypes as C

    lib = C.CDLL(sys.argv[1])
    output = (C.c_ubyte * 64)()
    lib.application_command.argtypes = [C.c_void_p, C.c_size_t, C.c_uint32, C.c_void_p]
    assert lib.application_sample(output) == 40 and bytes(output[:40]) == sample(1)
    assert lib.application_command(cmd, len(cmd), 100, output) == 28
    assert bytes(output[:4]) == bytes([1, 129, 9, 0])
    for length in range(24):
        assert lib.application_command(cmd, length, 100, output) == -1
    # Repeated data packet accepted at application once; DB duplicate also idempotent.
    frame = g.link.encode(g.link.DATA, 123, 1, sample(4))
    gateway.feed(frame + frame, 5001)
    assert struct.unpack_from("<I", gateway.pending_ack, 8)[0] == 4
    assert store.db.execute("SELECT COUNT(*) FROM samples").fetchone()[0] == 4
    # Wrong-device INFO cannot replace selected device.
    bad_info = bytearray(info(999))
    bad_info[8] ^= 4
    gateway.feed(discovery(999, bytes(bad_info)), 5002)
    assert gateway.boot == 123
    # New boot clears old pending commands/token; retired session cannot resurrect.
    gateway.feed(discovery(124, info(124)), 5003)
    assert gateway.boot == 124 and gateway.token == 0 and not gateway.pending_commands
    gateway.feed(hello, 5004)
    assert gateway.boot == 124
    # PC process restart restores UART cursors without rebooting MCU.
    resumed = g.Gateway(store)
    resume_info = bytearray(info(124))
    struct.pack_into("<III", resume_info, 64, 500, 700, 1000)
    resumed.feed(discovery(124, bytes(resume_info)), 5005)
    assert resumed.endpoint.next_tx == 500 and resumed.endpoint.next_rx == 700
    rid = resumed.command(1, 5005)
    assert rid >= 1033 and resumed.command(1, 5005) == rid + 1
    # Exactly bounded pending commands.
    for i in range(8):
        assert gateway.command(1, 5005) is not None
    assert gateway.command(1, 5005) is None
    # Persistent cumulative boundary and indexed advancing path over a long run.
    for rid in range(5, 2005):
        ack = store.commit_sample(sample(rid))
        assert struct.unpack_from("<I", ack, 8)[0] == rid
    assert store.db.execute("SELECT COUNT(*) FROM samples").fetchone()[0] == 2004
    store.db.close()
    batch_store = g.Store(":memory:", UID, "batch-install", "motor", "profile")
    batch_gateway = g.Gateway(batch_store)
    batch_gateway.feed(discovery(123, info(123)), 1000)
    batch_payload = struct.pack("<BBBBI", 1, 132, 6, 0, 123) + b"".join(
        sample(i) for i in range(1, 7)
    )
    frame = g.link.encode(g.link.DATA, 123, 1, batch_payload)
    batch_gateway.feed(frame + frame, 1001)
    assert batch_store.db.execute("SELECT COUNT(*) FROM samples").fetchone()[0] == 6
    assert struct.unpack_from("<I", batch_gateway.pending_ack, 8)[0] == 6
    batch_store.db.close()
print(
    "GATEWAY PASS: 2,010 committed records (including batches), duplicate/reorder/reopen/read-only/collision/mapping/session/command-bound tests"
)

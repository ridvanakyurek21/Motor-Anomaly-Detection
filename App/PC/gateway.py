"""Local UART->SQLite service. AI consumes committed measurements separately.
No cloud authentication or remote motor endpoint is exposed by this CLI.
"""

import argparse
from collections import deque
import importlib.util
import json
import random
from pathlib import Path
import sqlite3
import struct
import sys
import time

_api_spec = importlib.util.spec_from_file_location("api_v1", Path(__file__).with_name("api_v1.py"))
api_v1 = importlib.util.module_from_spec(_api_spec)
_api_spec.loader.exec_module(api_v1)

_spec = importlib.util.spec_from_file_location(
    "motor_monitor_transport", Path(__file__).with_name("transport.py")
)
link = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = link
_spec.loader.exec_module(link)


# PC commands include 100 ms heartbeats. Two 250 ms retries exhaust the board's
# 500 ms watchdog; 100 ms leaves recovery margin without changing firmware.
COMMAND_RETRY_MS = 100


class Store:
    def __init__(self, filename, device_id, installation_id, motor_id, profile_id):
        if not all((device_id, installation_id, motor_id, profile_id)):
            raise ValueError("installation mapping is required")
        self.device_id, self.installation = device_id.lower(), installation_id
        self.db = sqlite3.connect(filename, check_same_thread=False)  # callers serialise access
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS installations(
          installation TEXT PRIMARY KEY, device TEXT NOT NULL, motor TEXT NOT NULL, profile TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS samples(
          device TEXT NOT NULL, boot INTEGER NOT NULL, record INTEGER NOT NULL,
          installation TEXT NOT NULL, sensor INTEGER NOT NULL, flags INTEGER NOT NULL,
          timestamp_us INTEGER NOT NULL, sensor_sequence INTEGER NOT NULL, status INTEGER NOT NULL,
          v0 INTEGER NOT NULL, v1 INTEGER NOT NULL, v2 INTEGER NOT NULL, raw BLOB NOT NULL,
          received_utc_ns INTEGER NOT NULL, PRIMARY KEY(device,boot,record));
        CREATE TABLE IF NOT EXISTS streams(device TEXT NOT NULL, boot INTEGER NOT NULL, committed INTEGER NOT NULL, PRIMARY KEY(device,boot));
        CREATE TABLE IF NOT EXISTS messages(
          device TEXT NOT NULL, boot INTEGER NOT NULL, kind INTEGER NOT NULL,
          raw BLOB NOT NULL, received_utc_ns INTEGER NOT NULL);
        """)
        mapping = (self.device_id, motor_id, profile_id)
        old = self.db.execute(
            "SELECT device,motor,profile FROM installations WHERE installation=?",
            (installation_id,),
        ).fetchone()
        if old is not None and old != mapping:
            raise ValueError("existing installation mapping cannot be overwritten")
        with self.db:
            self.db.execute(
                "INSERT OR IGNORE INTO installations VALUES(?,?,?,?)", (installation_id, *mapping)
            )

    def commit_sample(self, payload):
        if len(payload) != 40 or payload[0:2] != b"\x01\x82" or payload[2] not in range(1, 6):
            raise ValueError("sample format")
        boot, record, stamp, sequence, status, v0, v1, v2 = struct.unpack_from(
            "<IIQIiiii", payload, 4
        )
        if not boot or not record or record == 0xFFFFFFFF:
            raise ValueError("sample ID")
        old = self.db.execute(
            "SELECT raw,installation FROM samples WHERE device=? AND boot=? AND record=?",
            (self.device_id, boot, record),
        ).fetchone()
        if old is not None and (old[0] != payload or (old[1] != self.installation and not getattr(self,"ack_existing_history",False))):
            raise ValueError("record identity collision / installation mismatch")
        with self.db:
            self.db.execute(
                "INSERT OR IGNORE INTO samples VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    self.device_id,
                    boot,
                    record,
                    self.installation,
                    payload[2],
                    payload[3],
                    stamp,
                    sequence,
                    status,
                    v0,
                    v1,
                    v2,
                    payload,
                    time.time_ns(),
                ),
            )
            self.db.execute("INSERT OR IGNORE INTO streams VALUES(?,?,0)", (self.device_id, boot))
            contiguous = self.db.execute(
                "SELECT committed FROM streams WHERE device=? AND boot=?", (self.device_id, boot)
            ).fetchone()[0]
            while self.db.execute(
                "SELECT 1 FROM samples WHERE device=? AND boot=? AND record=?",
                (self.device_id, boot, contiguous + 1),
            ).fetchone():
                contiguous += 1
            self.db.execute(
                "UPDATE streams SET committed=? WHERE device=? AND boot=?",
                (contiguous, self.device_id, boot),
            )
        # ACK is created ONLY after transaction commit succeeds.
        return struct.pack("<BBBBII", 1, 2, 0, 0, boot, contiguous)

    def message(self, payload):
        if len(payload) < 8:
            raise ValueError("short message")
        with self.db:
            self.db.execute(
                "INSERT INTO messages VALUES(?,?,?,?,?)",
                (
                    self.device_id,
                    struct.unpack_from("<I", payload, 4)[0],
                    payload[1],
                    payload,
                    time.time_ns(),
                ),
            )


class Gateway:
    def __init__(self, store):
        self.store = store
        self.endpoint = None
        self.boot = None
        self.retired = set()
        self.encoded = bytearray()
        self.discard = False
        self.pending_ack = None
        self.pending_commands = deque()
        self.request_id = 0xE0000000 + random.randrange(0x00000000, 0x0FFFFFFF)
        self.device_ms = 0
        self.clock_host_ms = None
        self.token = 0
        self.results = deque(maxlen=64)
        self.api_results = deque(maxlen=64)
        self.capabilities = None
        self.invalid = 0

    def feed(self, data, now_ms):
        # Discovery inspects only CRC-verified INFO from configured device UID.
        # Each framed packet is then handed to the reliable Endpoint unchanged.
        for byte in data:
            if byte:
                if not self.discard:
                    if len(self.encoded) >= 280:
                        self.discard = True
                        self.encoded.clear()
                    else:
                        self.encoded.append(byte)
                continue
            if self.encoded and not self.discard:
                frame = bytes(self.encoded)
                try:
                    kind, session, seq, payload = link.decode(frame)
                    if kind == 3 and seq == 0 and len(payload) == 76 and payload[:2] == b"\x01\x80":
                        boot = struct.unpack_from("<I", payload, 4)[0]
                        uid = "".join(f"{v:08x}" for v in struct.unpack_from("<III", payload, 8))
                        if (
                            uid == self.store.device_id
                            and boot == session
                            and boot not in self.retired
                            and (boot != self.boot or self.endpoint is None)
                        ):
                            next_tx, next_rx, last_request = struct.unpack_from("<III", payload, 64)
                            if (
                                not 1 <= next_tx <= 0xFFFFFFFE
                                or not 1 <= next_rx <= 0xFFFFFFFE
                                or last_request > 0xFFFFFF00
                            ):
                                raise ValueError("exhausted session")
                            if self.boot is not None:
                                self.retired.add(self.boot)
                            self.boot = boot
                            self.endpoint = link.Endpoint(boot ^ 0xA5A5A5A5, boot, retry_ms=COMMAND_RETRY_MS)
                            self.endpoint.next_tx = next_tx
                            self.endpoint.highest_sent = next_tx - 1
                            self.endpoint.next_rx = next_rx
                            self.pending_ack = None
                            self.pending_commands.clear()
                            self.request_id = max(self.request_id, last_request + 32)
                            self.token = 0
                            self.capabilities = None
                            self.results.clear()
                            self.api_results.clear()
                            self.clock_host_ms = None
                        if uid == self.store.device_id and boot == self.boot:
                            self._payload(payload, now_ms)
                    if self.endpoint and kind != 3:
                        self.endpoint.feed(b"\0" + frame + b"\0")
                except ValueError:
                    self.invalid += 1
            self.encoded.clear()
            self.discard = False
        if self.endpoint:
            while self.endpoint.rx:
                _, payload = self.endpoint.receive()
                self._payload(payload, now_ms)

    def _payload(self, payload, now_ms):
        if (
            len(payload) < 8
            or payload[0] != 1
            or struct.unpack_from("<I", payload, 4)[0] != self.boot
        ):
            self.invalid += 1
            return
        if payload[1] == 132:
            if (
                len(payload) < 8
                or payload[3] != 0
                or not 1 <= payload[2] <= 6
                or len(payload) != 8 + payload[2] * 40
            ):
                raise ValueError("batch format")
            for offset in range(8, len(payload), 40):
                record = payload[offset : offset + 40]
                if struct.unpack_from("<I", record, 4)[0] != self.boot:
                    raise ValueError("batch session mismatch")
                self.pending_ack = self.store.commit_sample(record)
        elif payload[1] == 130:
            self.pending_ack = self.store.commit_sample(payload)
        elif payload[1] == 133:
            decoded = api_v1.decode_result(payload)
            self.store.message(payload)
            self.device_ms = decoded["device_ms"]
            self.clock_host_ms = now_ms
            self.token = decoded["token"]
            self.api_results.append(decoded)
            if "capabilities" in decoded:
                self.capabilities = decoded["capabilities"]
        elif payload[1] in (128, 129, 131):
            self.store.message(payload)
            if payload[1] == 128 and len(payload) == 76:
                self.device_ms = struct.unpack_from("<I", payload, 20)[0]
                self.clock_host_ms = now_ms
            if payload[1] == 129 and len(payload) == 32:
                self.device_ms = struct.unpack_from("<I", payload, 28)[0]
                self.clock_host_ms = now_ms
                self.token = struct.unpack_from("<I", payload, 24)[0]
                self.results.append(payload)
        else:
            # Future message kinds are recorded, never interpreted as commands.
            self.store.message(payload)

    def command(self, op, now_ms, arg=0):
        if self.endpoint is None or len(self.pending_commands) >= 8:
            return None
        api_v1.validate_command(op, arg)
        if self.request_id >= 0xFFFFFFFE:
            raise OverflowError("request IDs exhausted")
        if self.clock_host_ms is None and op not in (1, 4, 5, 6):
            return None
        device_now = (
            self.device_ms
            + now_ms
            - (self.clock_host_ms if self.clock_host_ms is not None else now_ms)
        ) & 0xFFFFFFFF
        self.request_id += 1
        payload = struct.pack(
            "<BBBBIIIiI",
            1,
            1,
            op,
            0,
            self.boot,
            self.request_id,
            (device_now + 1000) & 0xFFFFFFFF,
            arg,
            self.token,
        )
        self.pending_commands.append(payload)
        return self.request_id

    def service(self, now_ms, write):
        if self.endpoint is None:
            return
        if self.pending_ack is not None and self.endpoint.send(self.pending_ack) is not None:
            self.pending_ack = None
        while self.pending_commands:
            if self.endpoint.send(self.pending_commands[0]) is None:
                break
            self.pending_commands.popleft()
        self.endpoint.service(now_ms, write)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("port")
    parser.add_argument("--baud", type=int, default=115200)
    parser.add_argument("--db", required=True)
    parser.add_argument(
        "--device", required=True, help="96-bit UID: three 8-hex words concatenated"
    )
    parser.add_argument("--installation", required=True)
    parser.add_argument("--motor", required=True)
    parser.add_argument(
        "--profile", required=True, help="include profile version, e.g. profile7:v2"
    )
    args = parser.parse_args()
    import serial

    store = Store(args.db, args.device, args.installation, args.motor, args.profile)
    gateway = Gateway(store)
    queue = deque()
    offset = 0
    started_boot = None
    discovered_ms = 0

    def write(frame):
        if len(queue) >= 8:
            return False
        queue.append(frame)
        return True

    with serial.Serial(args.port, args.baud, timeout=0, write_timeout=0) as port:
        while True:
            now = time.monotonic_ns() // 1_000_000
            old = gateway.boot
            gateway.feed(port.read(4096), now)
            if old != gateway.boot:
                queue.clear()
                offset = 0
                discovered_ms = now
                gateway.command(1, now)  # read-only clock query works before time sync
            if (
                gateway.boot is not None
                and started_boot != gateway.boot
                and now - discovered_ms > 2000
            ):
                if gateway.command(9, now) is not None:
                    started_boot = gateway.boot
            gateway.service(now, write)
            if queue:
                n = port.write(queue[0][offset:])
                if not isinstance(n, int) or not 0 <= n <= len(queue[0]) - offset:
                    raise IOError("invalid serial write progress")
                offset += n
                if offset == len(queue[0]):
                    queue.popleft()
                    offset = 0
            while gateway.results:
                reply = gateway.results.popleft()
                if reply[2] == 9 and reply[3] != 0:
                    started_boot = None
                print(json.dumps({"command_result_hex": reply.hex()}), flush=True)
            time.sleep(0.001)


if __name__ == "__main__":
    main()

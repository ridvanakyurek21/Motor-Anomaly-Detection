"""UART_Link v1 PC peer. Standard-library protocol; pyserial only for CLI.

Single-thread owner. ACK means accepted into this process's bounded receive
queue, not saved to disk or executed. Keep Endpoint alive across cable reconnect;
call transport_reset(), retaining sessions. Restart requires a NEW agreed session
pair. CRC is integrity checking, not authentication.
"""

from collections import deque
from dataclasses import dataclass
import struct
import zlib

MAX_PAYLOAD = 256
WINDOW = 8
WIRE_MAX = 280
DATA, ACK = 1, 2
MAX_SEQUENCE = 0xFFFFFFFE


def encode(kind, session, sequence, payload=b""):
    payload = bytes(payload)
    if (
        kind not in (DATA, ACK)
        or not 1 <= session <= 0xFFFFFFFF
        or not 0 <= sequence <= 0xFFFFFFFF
        or len(payload) > MAX_PAYLOAD
        or (kind == ACK and payload)
        or (kind == DATA and not 1 <= sequence <= MAX_SEQUENCE)
    ):
        raise ValueError("invalid frame")
    raw = struct.pack("<BBIIH", 1, kind, session, sequence, len(payload)) + payload
    raw += struct.pack("<I", zlib.crc32(raw))
    out = bytearray(b"\x00\x00")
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


def decode(encoded):
    """Decode COBS bytes excluding leading/trailing delimiters."""
    raw = bytearray()
    pos = 0
    while pos < len(encoded):
        code = encoded[pos]
        pos += 1
        if code == 0 or pos + code - 1 > len(encoded):
            raise ValueError("COBS")
        raw.extend(encoded[pos : pos + code - 1])
        pos += code - 1
        if code != 255 and pos < len(encoded):
            raw.append(0)
        if len(raw) > 272:
            raise ValueError("size")
    if len(raw) < 16:
        raise ValueError("short frame")
    version, kind, session, seq, size = struct.unpack_from("<BBIIH", raw)
    if (
        version != 1
        or size > MAX_PAYLOAD
        or len(raw) != size + 16
        or zlib.crc32(raw[:-4]) != struct.unpack_from("<I", raw, len(raw) - 4)[0]
    ):
        raise ValueError("header/CRC")
    return kind, session, seq, bytes(raw[12:-4])


@dataclass
class Pending:
    sequence: int
    payload: bytes
    sent: bool = False
    last_ms: int = 0


class Endpoint:
    def __init__(self, local_session, peer_session, retry_ms=250):
        if not (
            1 <= local_session <= 0xFFFFFFFF
            and 1 <= peer_session <= 0xFFFFFFFF
            and 1 <= retry_ms <= 0x7FFFFFFF
        ):
            raise ValueError("sessions/retry")
        self.local_session, self.peer_session = local_session, peer_session
        self.retry_ms = retry_ms
        self.next_tx = self.next_rx = 1
        self.highest_sent = 0
        self.tx, self.rx = deque(), deque()
        # Out-of-order DATA within the window, kept until the gap is filled.  The firmware sender retransmits
        # only frames whose own timer expired, so after one lost frame every new frame overtakes the pending
        # retransmissions; a receiver that drops out-of-order frames then needs a retransmission for EVERY
        # frame, forever (bench 19 Nov: ~28 retransmits/s, ADXL ~57 Hz).  Buffering breaks that loop.
        self.ooo = {}
        self.encoded = bytearray()
        self.discard = self.ack_pending = False
        self.invalid_frames = self.retransmits = self.duplicates = self.rx_backpressure = 0

    def send(self, payload):
        """Return assigned sequence, or None if full (caller retains payload)."""
        payload = bytes(payload)
        if len(payload) > MAX_PAYLOAD:
            raise ValueError("payload exceeds 256 bytes")
        if self.next_tx > MAX_SEQUENCE:
            raise OverflowError("session exhausted; negotiate fresh session pair")
        if len(self.tx) == WINDOW:
            return None
        sequence = self.next_tx
        self.tx.append(Pending(sequence, payload))
        self.next_tx += 1
        return sequence

    def receive(self):
        item = self.rx.popleft() if self.rx else None
        while self.next_rx in self.ooo and len(self.rx) < WINDOW:    # buffered frames freed by the drain
            self.rx.append((self.next_rx, self.ooo.pop(self.next_rx)))
            self.next_rx += 1
            self.ack_pending = True
        return item

    def _frame(self):
        try:
            kind, session, seq, data = decode(self.encoded)
            if kind == ACK:
                if data or session != self.local_session or seq > self.highest_sent:
                    raise ValueError("ACK")
                while self.tx and self.tx[0].sequence <= seq:
                    self.tx.popleft()
            elif kind == DATA:
                if session != self.peer_session or not 1 <= seq <= MAX_SEQUENCE:
                    raise ValueError("DATA")
                if seq == self.next_rx:
                    if len(self.rx) < WINDOW:
                        self.rx.append((seq, data))
                        self.next_rx += 1
                        while self.next_rx in self.ooo and len(self.rx) < WINDOW:
                            self.rx.append((self.next_rx, self.ooo.pop(self.next_rx)))
                            self.next_rx += 1
                    else:
                        self.rx_backpressure += 1
                elif seq < self.next_rx:
                    self.duplicates += 1
                elif seq < self.next_rx + WINDOW:
                    if seq in self.ooo:
                        self.duplicates += 1
                    self.ooo[seq] = data
                self.ack_pending = True
            else:
                raise ValueError("kind")
        except ValueError:
            self.invalid_frames += 1

    def feed(self, data):
        for byte in data:
            if byte == 0:
                if self.encoded and not self.discard:
                    self._frame()
                self.discard = False
                self.encoded.clear()
            elif not self.discard:
                if len(self.encoded) == WIRE_MAX:
                    self.invalid_frames += 1
                    self.discard = True
                    self.encoded.clear()
                else:
                    self.encoded.append(byte)

    def service(self, now_ms, write):
        """write(frame): atomically copy/accept WHOLE frame, return bool.

        Never pass serial.write directly: it may perform partial writes. Never
        reenter this Endpoint from write. now_ms is modulo 2**32 milliseconds.
        """
        now_ms &= 0xFFFFFFFF
        if self.ack_pending:
            if not write(encode(ACK, self.peer_session, self.next_rx - 1)):
                return
            self.ack_pending = False
        resend = False
        for pending in self.tx:
            expired = pending.sent and ((now_ms - pending.last_ms) & 0xFFFFFFFF) >= self.retry_ms
            # Go-back-N: once a frame is retransmitted, everything after it goes again in order (the firmware
            # receiver drops out-of-order frames; letting new frames overtake makes every frame need a retry).
            if not pending.sent or expired or resend:
                if not write(encode(DATA, self.local_session, pending.sequence, pending.payload)):
                    return
                if pending.sent:
                    self.retransmits += 1
                    resend = True
                pending.sent, pending.last_ms = True, now_ms
                self.highest_sent = max(self.highest_sent, pending.sequence)

    def transport_reset(self):
        self.encoded.clear()
        self.discard = False
        self.ack_pending = True
        for pending in self.tx:
            pending.sent = False


class SerialPump:
    """Bounded outgoing frame queue; handles serial.write partial progress."""

    def __init__(self, serial_port, endpoint):
        self.serial = serial_port
        self.endpoint = endpoint
        self.queue = deque()
        self.offset = 0

    def enqueue(self, frame):
        if len(self.queue) == WINDOW:
            return False
        self.queue.append(bytes(frame))
        return True

    def poll(self, now_ms):
        self.endpoint.feed(self.serial.read(4096))
        self.endpoint.service(now_ms, self.enqueue)
        if self.queue:
            frame = self.queue[0]
            written = self.serial.write(frame[self.offset :])
            if not isinstance(written, int) or not 0 <= written <= len(frame) - self.offset:
                raise IOError("invalid serial write result")
            self.offset += written
            if self.offset == len(frame):
                self.queue.popleft()
                self.offset = 0

    def reconnect(self, serial_port):
        """Only after old port is closed/quiescent, same remote session alive."""
        self.serial = serial_port
        self.queue.clear()
        self.offset = 0
        self.endpoint.transport_reset()


def main():
    import argparse
    import time

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("port", help="COM5 or /dev/ttyUSB0")
    parser.add_argument("--baud", type=int, default=115200)
    parser.add_argument("--local-session", required=True, type=lambda s: int(s, 0))
    parser.add_argument("--peer-session", required=True, type=lambda s: int(s, 0))
    parser.add_argument("--send-hex", help="one binary command, max 256 bytes")
    args = parser.parse_args()
    import serial  # optional dependency: pip install pyserial

    endpoint = Endpoint(args.local_session, args.peer_session)
    if args.send_hex is not None:
        endpoint.send(bytes.fromhex(args.send_hex))
    with serial.Serial(args.port, args.baud, timeout=0, write_timeout=0) as port:
        pump = SerialPump(port, endpoint)
        while True:
            pump.poll(time.monotonic_ns() // 1_000_000)
            while endpoint.rx:
                seq, data = endpoint.receive()
                print(f"{seq}: {data.hex()}", flush=True)
            time.sleep(0.001)


if __name__ == "__main__":
    main()

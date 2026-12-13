"""Single-owner PC SDK for API v1. Call poll at least every 100ms while armed.

The owning application's event loop must keep polling. There is no background
thread, network server, automatic ARM or automatic fault clearing. All requests
are correlated by ID. Command success does not prove physical motor motion.
"""

from collections import deque
import time

if __package__:
    from . import gateway, api_v1
    from .console import discover
else:
    import gateway
    import api_v1
    from console import discover


class CommandError(RuntimeError):
    def __init__(self, reply):
        self.reply = reply
        super().__init__(f"Command {reply['op']}: {reply['result_name']}")


class DeviceClient:
    def __init__(
        self,
        port,
        database,
        installation_id,
        motor_id,
        profile_id,
        *,
        baud=115200,
        discovery_timeout=5,
    ):
        import serial

        self.serial_module = serial
        self.port = serial.Serial(port, baud, timeout=0, write_timeout=0, exclusive=True)
        self.database = database
        self.mapping = (installation_id, motor_id, profile_id)
        self.gateway = None
        self.frames = deque()
        self.offset = 0
        self.encoded = bytearray()
        self.replies = {}
        self.state = 0
        self.last_heartbeat = 0
        self.closed = False
        self.boot = None
        self.session_changes = 0
        self.owns_arm = False
        try:
            end = time.monotonic() + discovery_timeout
            while self.gateway is None:
                if time.monotonic() >= end:
                    raise TimeoutError("Device discovery timed out")
                self.poll(0.01)
            self.status()
            self.request("stop")  # A new controller starts from an explicit safe baseline.
            self.capabilities()  # Negotiate before allowing motor/configuration requests.
        except BaseException:
            if self.gateway:
                self.gateway.store.db.close()
            self.port.close()
            self.closed = True
            raise

    @staticmethod
    def now_ms():
        return time.monotonic_ns() // 1000000

    def _write(self, frame):
        if len(self.frames) >= 32:
            return False
        self.frames.append(frame)
        return True

    def poll(self, seconds=0):
        if self.closed:
            raise RuntimeError("Client is closed")
        end = time.monotonic() + max(0, seconds)
        while True:
            now = self.now_ms()
            data = self.port.read(4096)
            if self.gateway is None:
                uid, first = discover(data, self.encoded)
                if uid:
                    self.gateway = gateway.Gateway(gateway.Store(self.database, uid, *self.mapping))
                    data = first
            g = self.gateway
            if g:
                g.feed(data, now)
                if g.boot != self.boot:
                    if self.boot is not None:
                        self.session_changes += 1
                    self.boot = g.boot
                    self.state = 0
                    self.owns_arm = False
                    self.frames.clear()
                    self.offset = 0
                    self.replies.clear()
                while g.results:
                    reply = api_v1.decode_result(g.results.popleft())
                    self._reply(reply)
                while g.api_results:
                    self._reply(g.api_results.popleft())
                if self.owns_arm and self.state in (1, 2) and now - self.last_heartbeat >= 100:
                    # Link keep-alive has priority: if the outbound queue is
                    # backed up (sample ACKs), drop stale frames.  Losing an ACK
                    # is recoverable (cumulative), losing the link faults the
                    # device.  The heartbeat keeps its place in the command
                    # queue: firmware requires strictly increasing request IDs,
                    # so jumping ahead of a queued command makes it REPLAY.
                    if len(self.frames) >= 32:
                        self.frames.clear()
                        self.offset = 0
                    request_id = g.command(8, now)
                    if request_id is not None:
                        self.last_heartbeat = now
                g.service(now, self._write)
            if self.frames:
                try:
                    n = self.port.write(self.frames[0][self.offset :])
                except self.serial_module.SerialTimeoutException:
                    n = 0
                self.offset += n
                if self.offset == len(self.frames[0]):
                    self.frames.popleft()
                    self.offset = 0
            if time.monotonic() >= end:
                return
            time.sleep(0.001)

    def _reply(self, reply):
        self.state = reply["state"]
        if self.state not in (1, 2):
            self.owns_arm = False
        if reply["op"] != 8:
            self.replies[reply["id"]] = reply
            while len(self.replies) > 64:
                del self.replies[next(iter(self.replies))]

    def request(self, op, arg=0, *, timeout=3):
        op = api_v1.OPS[op] if isinstance(op, str) else op
        api_v1.validate_command(op, arg)
        caps = self.gateway.capabilities
        if op not in (1, 4, 5, 6, 10, 11):
            if caps is None:
                raise RuntimeError("Query capabilities again after a device restart")
            if not caps["command_mask"] & (1 << op):
                raise ValueError("Command not advertised by this firmware")
        if op == 3 and not self.owns_arm:
            raise RuntimeError("This client must explicitly ARM before DUTY")
        deadline = time.monotonic() + timeout
        request = None
        boot = self.boot
        while time.monotonic() < deadline:
            if self.boot != boot:
                raise ConnectionError("Device rebooted; request outcome must be reconciled")
            if request is None:
                request = self.gateway.command(op, self.now_ms(), arg)
            self.poll(0.002)
            if request in self.replies:
                reply = self.replies.pop(request)
                if reply["result"] != 0:
                    raise CommandError(reply)
                if op == 2:
                    self.owns_arm = True
                return reply
        raise TimeoutError("No command result; timeout does not prove the command was not executed")

    def status(self):
        return self.request("status")

    def capabilities(self):
        return self.request("caps")["capabilities"]

    def configuration(self):
        return self.request("config")

    def configure(self, key, value):
        return self.request("set", api_v1.setting_argument(key, value))

    def diagnostics(self, sensor=0):
        return self.request("diag", sensor)["diagnostics"]

    def sensor_descriptor(self, sensor):
        return self.request("sensor", sensor)["sensor"]

    def extended_status(self):
        return self.request("statusx")["status"]

    def samples_after(self, record=0, *, limit=512):
        """Committed current-boot samples; retain (boot,last record) as the cursor.

        A returned historical sample is not automatically a fresh measurement.
        status!=0 yields values=None; raw integers stay available for diagnosis.
        """
        if self.closed:
            raise RuntimeError("Client is closed")
        if (
            type(record) is not int
            or not 0 <= record < 0xFFFFFFFF
            or type(limit) is not int
            or not 1 <= limit <= 1024
        ):
            raise ValueError("Invalid cursor or limit")
        rows = self.gateway.store.db.execute(
            "SELECT raw FROM samples WHERE device=? AND boot=? AND record>? "
            "ORDER BY record LIMIT ?",
            (self.gateway.store.device_id, self.boot, record, limit),
        )
        return [api_v1.decode_sample(raw) for (raw,) in rows]

    def close(self):
        if self.closed:
            return
        try:
            if self.gateway:
                try:
                    self.request("stop", timeout=1)
                finally:
                    self.request("stopacq", timeout=1)
        finally:
            self.closed = True
            if self.gateway:
                self.gateway.store.db.close()
            self.port.close()

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        try:
            self.close()                 # best-effort STOP + STOPACQ; the port and DB are closed in any case
        except Exception:
            if exc_type is None:
                raise
            # an exception is already on its way (board rebooted, link lost, ...): the STOP that close() could not
            # get confirmed must not replace it - the caller decides by the original cause
        return False

"""Stable v1 wire vocabulary and decoders; no serial or database side effects."""

import struct

OPS = {
    "status": 1,
    "arm": 2,
    "duty": 3,
    "stop": 4,
    "disarm": 5,
    "estop": 6,
    "clear": 7,
    "heartbeat": 8,
    "start": 9,
    "stopacq": 10,
    "caps": 11,
    "config": 12,
    "set": 13,
    "diag": 14,
    "sensor": 15,
    "defaults": 16,
    "statusx": 17,
}
RESULTS = {
    0: "OK",
    1: "BAD_COMMAND",
    2: "STALE",
    3: "DENIED",
    4: "NOT_ARMED",
    5: "DRIVER_ERROR",
    6: "WAIT",
    7: "REPLAY",
    8: "BUSY",
}
STATES = {0: "DISARMED", 1: "ARMED", 2: "RUNNING", 3: "FAULTED"}
SENSORS = {1: "ADXL345", 2: "INA226", 3: "NTC", 4: "BME280", 5: "ENCODER"}
SETTINGS = {
    1: "sensor_mask",
    2: "adxl_hz",
    3: "ina_hz",
    4: "ntc_hz",
    5: "bme_hz",
    6: "encoder_hz",
    7: "encoder_cpr",
    8: "ntc_beta_k",
    9: "ntc_r0_ohm",
    10: "ntc_series_ohm",
    11: "ina_shunt_uohm",
    12: "ina_max_ma",
}
SETTING_IDS = {name: key for key, name in SETTINGS.items()}
UNITS = {
    1: "raw_count",
    2: "A",
    3: "V",
    4: "W",
    5: "degC",
    6: "ADC_code",
    7: "ohm",
    8: "Pa",
    9: "percent_RH",
    10: "RPM",
    11: "position_i64_low",
    12: "position_i64_high",
}


def decode_sample(payload):
    if len(payload) != 40 or payload[:2] != b"\x01\x82" or payload[2] not in SENSORS:
        raise ValueError("Invalid sample")
    sensor, flags = payload[2:4]
    boot, record, stamp, sequence, status, a, b, c = struct.unpack_from("<IIQIiiii", payload, 4)
    if not boot or not 1 <= record < 0xFFFFFFFF:
        raise ValueError("Invalid sample identity")
    values = None
    if not status:
        if sensor == 1:
            values = dict(x_raw=a, y_raw=b, z_raw=c)
        elif sensor == 2:
            values = dict(current_a=a / 1e6, voltage_v=b / 1000, power_w=c / 1000)
        elif sensor == 3:
            values = dict(temperature_c=a / 1000, adc_code=b, resistance_ohm=c)
        elif sensor == 4:
            values = dict(temperature_c=a / 1000, pressure_pa=b, humidity_percent=c / 1000)
        else:
            position = ((c & 0xFFFFFFFF) << 32) | (b & 0xFFFFFFFF)
            if position & (1 << 63):
                position -= 1 << 64
            values = dict(rpm=a / 1000, position_counts=position)
    return dict(
        boot=boot,
        record=record,
        sensor=sensor,
        sensor_name=SENSORS[sensor],
        timestamp_us=stamp,
        sequence=sequence,
        status=status,
        flags=flags,
        valid=status == 0,
        values=values,
        raw_values=[a, b, c],
        time_estimated=bool(flags & 1),
        gap=bool(flags & 2),
        uncalibrated_or_range_warning=bool(flags & 4),
    )


def setting_argument(key, value):
    key = SETTING_IDS[key] if isinstance(key, str) else key
    if (
        type(key) is not int
        or key not in SETTINGS
        or type(value) is not int
        or not 0 <= value <= 0xFFFFFF
    ):
        raise ValueError("Setting requires a known key and unsigned 24-bit integer value")
    return (key << 24) | value


def validate_command(op, arg):
    if type(op) is not int or op not in OPS.values() or type(arg) is not int:
        raise ValueError("Unknown command or noninteger argument")
    if op == 3:
        valid = -10000 <= arg <= 10000
    elif op == 13:
        valid = 0 <= arg <= 0x7FFFFFFF and (arg >> 24) in SETTINGS
    elif op == 14:
        valid = 0 <= arg <= 5
    elif op == 15:
        valid = 1 <= arg <= 5
    else:
        valid = arg == 0
    if not valid:
        raise ValueError("Command argument outside v1 contract")


def signed32(value):
    return value - (1 << 32) if value & (1 << 31) else value


def decode_result(payload):
    if len(payload) < 32 or payload[0] != 1 or payload[1] not in (129, 133):
        raise ValueError("Invalid result envelope")
    boot, request, state, duty, faults, token, device_ms = struct.unpack_from(
        "<IIIiIII", payload, 4
    )
    if not boot or not request or state not in STATES or not -10000 <= duty <= 10000:
        raise ValueError("Invalid result state/identity")
    op, code = payload[2:4]
    result = dict(
        boot=boot,
        id=request,
        op=op,
        result=code,
        result_name=RESULTS.get(code, "UNKNOWN"),
        state=state,
        state_name=STATES[state],
        duty=duty,
        duty_percent=duty / 100,
        faults=faults,
        token=token,
        device_ms=device_ms,
    )
    if payload[1] == 129:
        if len(payload) != 32:
            raise ValueError("Invalid legacy result length")
        return result
    if len(payload) < 40 or op not in range(11, 18):
        raise ValueError("Invalid API result")
    selector, count = struct.unpack_from("<II", payload, 32)
    if count > 48 or len(payload) != 40 + 4 * count:
        raise ValueError("Invalid API result length")
    words = list(struct.unpack_from("<" + "I" * count, payload, 40))
    result.update(selector=selector, words=words)
    if code:
        if count:
            raise ValueError("Failed API result must not contain success data")
        return result
    expected = {11: 16, 12: 26, 13: 26, 14: 8 if selector else 16, 15: 17, 16: 26, 17: 10}[op]
    # Extra words are append-only in API minor revisions; preserve them.
    if count < expected:
        raise ValueError("Incomplete API result")
    if op == 11:
        if words[0] != 1:
            raise ValueError("Unsupported API major version")
        names = [
            "api_major",
            "api_minor",
            "schema",
            "firmware_version",
            "firmware_rc",
            "features",
            "command_mask",
            "sensor_mask",
            "max_payload",
            "batch_count",
            "heartbeat_ms",
            "pwm_hz",
            "config_keys",
            "persistent_settings",
            "time_quantum_us",
            "sensor_trip_policy",
        ]
        result["capabilities"] = dict(zip(names, words))
    elif op in (12, 13, 16):
        if words[0] == 0 or words[1] != 0:
            raise ValueError("Invalid v1 configuration metadata")
        config = {}
        for offset in range(2, 26, 2):
            key, value = words[offset : offset + 2]
            if key != 1 + (offset - 2) // 2:
                raise ValueError("Configuration keys must be ordered/unique")
            config[SETTINGS[key]] = value
        result.update(revision=words[0], persistent=False, configuration=config)
    elif op == 14:
        names = (
            [
                "sensor",
                "samples",
                "errors",
                "last_status",
                "last_sample_ms",
                "init_status",
                "enabled",
                "has_sample",
            ]
            if selector
            else [
                "reset_flags",
                "fast_pauses",
                "slow_pauses",
                "rejected",
                "retransmits",
                "invalid_frames",
                "rx_overflows",
                "io_errors",
                "spool_count",
                "committed_record",
                "protocol_tx_pending",
                "outstanding_commands",
                "rx_backpressure",
                "minimum_stack_words",
                "sensor_idle_mask",
                "queued_samples",
            ]
        )
        result["diagnostics"] = dict(zip(names, words))
        if selector:
            if words[0] != selector or selector not in SENSORS:
                raise ValueError("Diagnostic selector mismatch")
            for key in ("last_status", "init_status"):
                result["diagnostics"][key] = signed32(result["diagnostics"][key])
    elif op == 15:
        if words[0] != selector or selector not in SENSORS or not 1 <= words[3] <= 4:
            raise ValueError("Sensor descriptor mismatch")
        result["sensor"] = dict(
            id=words[0],
            name=SENSORS[selector],
            wire_value_count=words[1],
            rate_hz=words[2],
            supported_rates=words[4 : 4 + words[3]],
            unit_codes=words[8:11],
            units=[UNITS.get(x, "UNKNOWN") for x in words[8:11]],
            divisors=words[11:14],
            time_quantum_us=words[14],
            baseline_flags=words[15],
            enabled=bool(words[16]),
        )
    elif op == 17:
        names = [
            "device_ms",
            "state",
            "duty",
            "faults",
            "acquiring",
            "token",
            "config_revision",
            "sensor_mask",
            "motor_ready",
            "heartbeat_age_ms",
        ]
        result["status"] = dict(zip(names, words))
        result["status"]["duty"] = signed32(words[2])
    return result

"""Read device discovery without starting measurements or enabling motor."""

import argparse
import struct
import gateway


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("port")
    parser.add_argument("--baud", type=int, default=115200)
    args = parser.parse_args()
    import serial

    encoded = bytearray()
    with serial.Serial(args.port, args.baud, timeout=1) as port:
        while True:
            for byte in port.read(512):
                if byte:
                    encoded.append(byte)
                    if len(encoded) > 280:
                        encoded.clear()
                elif encoded:
                    try:
                        kind, session, seq, payload = gateway.link.decode(encoded)
                        if (
                            kind == 3
                            and seq == 0
                            and len(payload) == 76
                            and payload[:2] == b"\x01\x80"
                        ):
                            uid = "".join(
                                f"{v:08x}" for v in struct.unpack_from("<III", payload, 8)
                            )
                            print(
                                f'device={uid} boot={session} motor_commissioned={struct.unpack_from("<I",payload,28)[0]}',
                                flush=True,
                            )
                            return
                    except ValueError:
                        pass
                    encoded.clear()


if __name__ == "__main__":
    main()

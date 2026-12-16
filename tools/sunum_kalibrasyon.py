"""Isolated calibration demo on a C firmware twin, never on the serial board."""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def run():
    from App.Server import device
    from App.Server.__main__ import main
    os.umask(0o077)
    base = ROOT/'App/Data/sunum-kalibrasyon'
    device.DATA = base/'server'
    pin = ROOT/'App/Data/sunum-replay/sunum.pin'
    os.environ['MOTORSCOPE_PIN'] = pin.read_text().strip()
    sys.argv = ['sunum_kalibrasyon', '--emulator', 'healthy-10', '--engine', 'twin', '--port', '8816']
    main()


if __name__ == '__main__':
    run()

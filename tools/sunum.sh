#!/usr/bin/env bash
# Kayıt oynatıcı. Fiziksel karta bağlanmaz. PIN ve çalışma dizini gerçek sunucudan ayrıdır.
set -eu
cd "$(dirname "$0")/.."
umask 077
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
exec Backend/.venv/bin/python -u - <<'PY'
import secrets,sys
from App.Server import device
from App.Server.__main__ import main
device.DATA = device.DATA.parent / 'sunum-replay'
device.DATA.mkdir(parents=True,exist_ok=True)
pin = device.DATA / 'sunum.pin'
if not pin.exists():
    pin.write_text('%06d\n' % secrets.randbelow(1000000))
import os
os.environ['MOTORSCOPE_PIN'] = pin.read_text().strip()
print('Sunum: http://127.0.0.1:8800 · PIN için ayrı terminalde: cat App/Data/sunum-replay/sunum.pin')
sys.argv=['sunum','--replay','healthy-10,overload-01,imbalance-06','--port','8800']
main()
PY

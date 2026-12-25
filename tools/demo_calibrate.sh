#!/usr/bin/env bash
# Sağlıklı motorla ~5 dk kalibrasyon yapar ve kaydeder (demo öncesi, evde). Motora dokunmayın.
cd "$(dirname "$0")/.."
"${PYTHON:-python3}" -m App.AI.tools.fazd_v3_live --commission-s 100 --minutes 1 \
  --save-calibration App/Data/demo_calibration.json

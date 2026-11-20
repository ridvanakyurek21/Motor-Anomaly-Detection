#!/usr/bin/env bash
# Demo 2/2: motoru %40/%60/%80'de çalıştırır, AI (hibrit izleme) canlı ve renkli anomali raporu verir.
# Kullanım: tools/demo_run.sh [dakika]   (varsayılan 5; Ctrl+C ile güvenli durur)
set -uo pipefail
cd "$(dirname "$0")/.."
MIN=${1:-5}
cat <<EOF
================ MotorScope - hibrit AI canlı izleme ================
 1) Kayıtlı kalibrasyon varsa doğrudan izlemeye geçer (yoksa ~2 dk kalibrasyon: DOKUNMAYIN)
 2) "İZLEME BAŞLADI" yazınca anomali üretebilirsiniz:
    - motoru sallamak / masaya vurmak   -> AŞIRI TİTREŞİM
    - sensör kartını eğmek              -> AI: SENSÖR YÖNÜ DEĞİŞTİ
    - mile parmakla bastırmak           -> AŞIRI YÜK
    - NTC'ye çakmak                     -> ANİ SICAKLIK ARTIŞI / AŞIRI ISINMA
    - BME280'e çakmak / nefes           -> ORTAM SICAKLIĞI / AI: NEM DEĞİŞTİ
    - 12 V adaptörü çekmek              -> BESLEME KESİLDİ
 Renkler: yeşil = normal, sarı = doğrulanıyor/veri uyarısı, kırmızı = ANOMALİ
=====================================================================
EOF
CAL=App/Data/demo_calibration.json
if [ -f "$CAL" ]; then
  Backend/.venv/bin/python -m App.AI.tools.fazd_v3_live --minutes "$MIN" --use-calibration "$CAL"
else
  Backend/.venv/bin/python -m App.AI.tools.fazd_v3_live --minutes "$MIN"
fi

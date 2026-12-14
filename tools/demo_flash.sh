#!/usr/bin/env bash
# Demo 1/2: firmware'i derle, ST-Link ile STM32F407'ye yükle, sensörleri kontrol et (motor DÖNMEZ).
#   tools/demo_flash.sh             güncel firmware (F1 UART, F2 I2C kurtarma, F3 PWM denetimi düzeltmeli)
#   tools/demo_flash.sh --fallback  YEDEK: 19-20 Kasım tezgâhında çalışan firmware (c5b460a), derleme yok.
#                                   Güncel firmware gerçek kartta beklenmedik davranırsa bunu yükle.
set -euo pipefail
cd "$(dirname "$0")/.."
G='\033[92m'; R='\033[91m'; B='\033[1m'; N='\033[0m'
PROG=$(ls /opt/st/stm32cubeide_*/plugins/*cubeprogrammer*/tools/bin/STM32_Programmer_CLI 2>/dev/null | head -1)
[ -n "$PROG" ] || { echo -e "${R}STM32_Programmer_CLI bulunamadı${N}"; exit 1; }

if [ "${1:-}" = "--fallback" ]; then
  ELF=App/Data/firmware_fallback/STM32_Motor_Monitoring_c5b460a.elf
  echo -e "${B}[1/3] YEDEK firmware (c5b460a, Kasım tezgâhı) kullanılıyor, derleme yok${N}"
  [ -f "$ELF" ] && (cd App/Data/firmware_fallback && sha256sum -c --quiet SHA256) || {
    echo -e "${R}yedek firmware yok ya da bozuk: $ELF${N}"; exit 1; }
else
  echo -e "${B}[1/3] Firmware derleniyor...${N}"
  python3 App/build_firmware.py
  ELF=Firmware/STM32_Motor_Monitoring.elf
fi
[ -f "$ELF" ] || { echo -e "${R}derleme çıktısı yok: $ELF${N}"; exit 1; }
echo -e "${G}firmware: $ELF ($(stat -c%s "$ELF") bayt)${N}"

echo -e "${B}[2/3] ST-Link ile yükleniyor...${N}"
if "$PROG" -c port=SWD mode=UR -w "$ELF" -v -rst | tee /tmp/demo_flash.log | sed "s/\x1b\[[0-9;]*m//g" | grep -F "Download verified successfully" >/dev/null; then
  echo -e "${G}yüklendi ve doğrulandı, kart resetlendi${N}"
else
  echo -e "${R}yükleme başarısız (ST-Link USB kablosunu kontrol et). Log: /tmp/demo_flash.log${N}"; exit 1
fi
sleep 3

echo -e "${B}[3/3] Sensör ön kontrolü (motor dönmez)...${N}"
Backend/.venv/bin/python -m App.AI.tools.fazd_v3_live --precheck-only
echo -e "${G}${B}Hazır. Şimdi: tools/demo_run.sh${N}"

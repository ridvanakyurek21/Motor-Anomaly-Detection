#!/usr/bin/env bash
# Demo 1/2: firmware'i derle, ST-Link ile STM32F407'ye yükle, sensörleri kontrol et (motor DÖNMEZ).
set -euo pipefail
cd "$(dirname "$0")/.."
G='\033[92m'; R='\033[91m'; B='\033[1m'; N='\033[0m'
PROG=$(ls /opt/st/stm32cubeide_*/plugins/*cubeprogrammer*/tools/bin/STM32_Programmer_CLI 2>/dev/null | head -1)
[ -n "$PROG" ] || { echo -e "${R}STM32_Programmer_CLI bulunamadı${N}"; exit 1; }

echo -e "${B}[1/3] Firmware derleniyor...${N}"
python3 App/build_firmware.py
ELF=Firmware/STM32_Motor_Monitoring.elf
[ -f "$ELF" ] || { echo -e "${R}derleme çıktısı yok: $ELF${N}"; exit 1; }
echo -e "${G}derlendi: $ELF ($(stat -c%s "$ELF") bayt)${N}"

echo -e "${B}[2/3] ST-Link ile yükleniyor...${N}"
if "$PROG" -c port=SWD mode=UR -w "$ELF" -v -rst | tee /tmp/demo_flash.log | sed "s/\x1b\[[0-9;]*m//g" | grep -q "Download verified successfully"; then
  echo -e "${G}yüklendi ve doğrulandı, kart resetlendi${N}"
else
  echo -e "${R}yükleme başarısız (ST-Link USB kablosunu kontrol et). Log: /tmp/demo_flash.log${N}"; exit 1
fi
sleep 3

echo -e "${B}[3/3] Sensör ön kontrolü (motor dönmez)...${N}"
Backend/.venv/bin/python -m App.AI.tools.fazd_v3_live --precheck-only
echo -e "${G}${B}Hazır. Şimdi: tools/demo_run.sh${N}"

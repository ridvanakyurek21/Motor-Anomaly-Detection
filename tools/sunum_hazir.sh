#!/usr/bin/env bash
# Sunum bilgisayarı: motoru başlatmaz. Yalnız güvenilir yerel ağda kullanın.
set -euo pipefail
cd "$(dirname "$0")/.."
IP="${1:-$(hostname -I | awk '{print $1}')}"
PY="$PWD/Backend/.venv/bin/python"
"$PY" - "$IP" <<'PY'
import sys, ipaddress, socket
address=ipaddress.IPv4Address(sys.argv[1])
if not any(address in ipaddress.ip_network(n) for n in ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16')):
    raise SystemExit('Wi-Fi ağına bağlan ve bilgisayarın özel IPv4 adresini kullan.')
with socket.socket() as s:
    s.bind((str(address),0))
PY
start_if_stopped() {
  local unit="$1"
  shift
  if ! systemctl --user is-active --quiet "$unit"; then
    systemd-run --user --collect --unit="$unit" --working-directory="$PWD" "$@"
  fi
}
# Ağ değişse bile çalışan bir motorun bağlantısını kesme.
if systemctl --user is-active --quiet motorscope-mixed && ! curl --noproxy '*' -fsS --max-time 2 "http://$IP:8815/api/info" >/dev/null 2>&1; then
  curl --noproxy '*' -fsS --max-time 2 'http://127.0.0.1:8815/api/live?since=999999999' |
    "$PY" -c "import json,sys; m=json.load(sys.stdin)['current']['motor'];sys.exit(0 if m['duty']==0 and m['state']=='ready' else 'Motorun durduğunu doğrula, kartı bağla ve yeniden dene.')"
  systemctl --user stop motorscope-mixed
fi
start_if_stopped motorscope-sunum "$PWD/tools/sunum.sh"
start_if_stopped motorscope-mixed "$PWD/tools/mixed_live.sh" "$IP"
for port in 8815 8800; do
  for attempt in {1..25}; do
    if curl --noproxy '*' -fsS --max-time 1 "http://$IP:$port/api/info" >/dev/null 2>&1; then break; fi
    sleep 1
  done
  curl --noproxy '*' -fsS --max-time 2 "http://$IP:$port/api/info" |
    "$PY" -c 'import json,sys; print("http://"+sys.argv[1],json.load(sys.stdin)["mode"])' "$IP:$port"
done
curl --noproxy '*' -fsS 'http://127.0.0.1:8815/api/live?since=999999999' |
  "$PY" -c 'import json,sys; c=json.load(sys.stdin)["current"];print(c["message"],"| Kalibrasyon:",c["motor"]["calibration"],"| PWM:",c["motor"]["duty"])'
echo 'Sanal ivme paneli: http://127.0.0.1:8815/adxl'

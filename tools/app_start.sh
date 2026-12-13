#!/usr/bin/env bash
# MotorScope uygulama sunucusu + (isteğe bağlı) Cloudflare Tunnel.
#
#   tools/app_start.sh                    # gerçek kart (/dev/ttyUSB0) + internet adresi
#   tools/app_start.sh --replay overload-01   # kart yok: kayıtlı oturum (demo yedeği)
#   NO_TUNNEL=1 tools/app_start.sh        # yalnız yerel ağ: http://<bu-bilgisayar-IP>:8800
#   MOTORSCOPE_PIN=4321 tools/app_start.sh    # kontrol PIN'ini değiştir
#
# Ctrl+C: sunucu ve tünel kapanır, motor durdurulur.
set -euo pipefail
cd "$(dirname "$0")/.."
PORT="${PORT:-8800}"
PY=Backend/.venv/bin/python
CFD="${CLOUDFLARED:-$HOME/.local/bin/cloudflared}"

if [ ! -f Apps/motorscope_app/build/web/index.html ]; then
  echo "web arayüzü derlenmemiş: tools/app_build.sh web" >&2
  exit 1
fi
if ps -eo pid,args | grep -q "[f]azd_v3_live"; then
  echo "canlı araç (fazd_v3_live) çalışıyor: UART tek sahipli, önce onu kapatın" >&2
  exit 1
fi

OMP_NUM_THREADS=2 PYTHONPATH=. "$PY" -m App.Server --port "$PORT" "$@" &
SERVER=$!
TUNNEL=""
cleanup() {
  [ -n "$TUNNEL" ] && kill "$TUNNEL" 2>/dev/null || true
  kill "$SERVER" 2>/dev/null || true
  wait "$SERVER" 2>/dev/null || true
}
trap cleanup EXIT INT TERM

UP=""
for _ in $(seq 1 90); do
  if curl -sf "http://localhost:$PORT/api/info" >/dev/null; then UP=1; break; fi
  if ! kill -0 "$SERVER" 2>/dev/null; then
    echo "sunucu başlamadı (port $PORT kullanımda olabilir: başka bir App.Server açık mı?); yukarıdaki hatalara bakın" >&2
    exit 1
  fi
  sleep 1
done
if [ -z "$UP" ]; then
  echo "sunucu 90 s içinde yanıt vermedi" >&2
  exit 1
fi
IP=$(hostname -I 2>/dev/null | awk '{print $1}')
echo "yerel:      http://localhost:$PORT   ·   aynı ağ: http://$IP:$PORT"

if [ -z "${NO_TUNNEL:-}" ]; then
  if [ ! -x "$CFD" ]; then
    echo "cloudflared yok ($CFD): yalnız yerel ağ" >&2
  else
    LOG=$(mktemp)
    "$CFD" tunnel --no-autoupdate --url "http://localhost:$PORT" >"$LOG" 2>&1 &
    TUNNEL=$!
    for _ in $(seq 1 40); do
      URL=$(LC_ALL=C grep -o 'https://[a-z0-9-]*\.trycloudflare\.com' "$LOG" | head -1 || true)
      [ -n "$URL" ] && break
      sleep 1
    done
    if [ -n "${URL:-}" ]; then
      # a new quick-tunnel name needs ~10-40 s before DNS/edge serve it: print it once it really answers
      echo "tünel açılıyor (adres hazır olunca yazılacak, ~30 s)..."
      READY=""
      for _ in $(seq 1 90); do
        if curl -sf -m 5 "$URL/api/info" >/dev/null 2>&1; then READY=1; break; fi
        sleep 1
      done
      [ -z "$READY" ] && echo "UYARI: tünel adresi henüz yanıt vermiyor; birkaç saniye sonra deneyin" >&2
      echo
      echo "  İNTERNET ADRESİ:  $URL"
      echo "  (telefon tarayıcısında açın veya Android uygulamasında Ayarlar > Sunucu adresi)"
      echo
    else
      echo "tünel adresi alınamadı; günlük: $LOG" >&2
    fi
  fi
fi
wait "$SERVER"

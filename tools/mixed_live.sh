#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")/.."
umask 077
dir=App/Data/server-virtual-adxl
mkdir -p "$dir"
if [[ ! -s "$dir/motor.pin" ]]; then
  Backend/.venv/bin/python -c 'import secrets;print(100000+secrets.randbelow(900000))' >"$dir/motor.pin"
fi
export MOTORSCOPE_PIN="$(cat "$dir/motor.pin")"
exec Backend/.venv/bin/python -u -m App.Server --virtual-adxl --mixed-lan "${1:-$(hostname -I | awk '{print $1}')}" --port 8815

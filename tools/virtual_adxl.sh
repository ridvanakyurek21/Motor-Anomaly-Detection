#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")/.."
exec "${PYTHON:-python3}" -u -m App.Server --virtual-adxl --port 8815

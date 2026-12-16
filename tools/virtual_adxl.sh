#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")/.."
exec Backend/.venv/bin/python -u -m App.Server --virtual-adxl --port 8815

#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
if [[ ! -x Backend/.venv/bin/python ]]; then ./Backend/setup.sh; fi
exec Backend/.venv/bin/python Backend/deploy/local_stack.py

#!/usr/bin/env bash
set -euo pipefail
project_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$project_root"
export PYTHONPATH="$project_root${PYTHONPATH:+:$PYTHONPATH}"
if [[ -d /tmp/motor-ml-packages ]]; then
  export PYTHONPATH="/tmp/motor-ml-packages:$PYTHONPATH"
fi
exec python3 -m App.AI.monitor "$@"

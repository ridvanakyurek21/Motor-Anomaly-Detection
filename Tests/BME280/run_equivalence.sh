#!/bin/sh
set -eu
root=$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)
build=$(mktemp -d)
trap 'rm -rf "$build"' EXIT HUP INT TERM
# Compile an untouched frozen baseline, changing only names to avoid collisions.
python3 - "$root" "$build" <<'PY'
from pathlib import Path
import sys
root,build=map(Path,sys.argv[1:])
for ext in ('c','h'):
    source=(root/'Tests/BME280/reference_v1_1_0'/('bme280.'+ext+'.txt')).read_text()
    source=source.replace('BME280_','Legacy_BME280_').replace('"bme280.h"','"legacy_bme280.h"')
    (build/('legacy_bme280.'+ext)).write_text(source)
PY
"${CC:-gcc}" ${BME280_TEST_OPT:--O1} -std=c11 -Wall -Wextra -Werror -Wconversion -Wshadow -pedantic \
    -g -fsanitize=undefined -fno-sanitize-recover=all \
    -I"$build" -I"$root/Tests/BME280/fake_hal" -I"$root/Components/BME280" \
    "$root/Tests/BME280/test_equivalence.c" "$build/legacy_bme280.c" \
    "$root/Components/BME280/bme280.c" "$root/Components/BME280/bme280_stm32.c" \
    -o "$build/equivalence"
"$build/equivalence"

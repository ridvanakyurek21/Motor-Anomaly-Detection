#!/bin/sh
set -eu
root=$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)
build=$(mktemp -d)
trap 'rm -rf "$build"' EXIT HUP INT TERM
"${CC:-gcc}" -std=c11 -Wall -Wextra -Werror -Wconversion -Wshadow -pedantic \
    -g -O1 -fsanitize=undefined -fno-sanitize-recover=all \
    -I"$root/Tests/ADXL345/fake_hal" -I"$root/Components/ADXL345" \
    "$root/Tests/ADXL345/test_adxl345.c" \
    "$root/Components/ADXL345/adxl345.c" \
    "$root/Components/ADXL345/adxl345_stm32.c" -lm -o "$build/test_adxl345"
"$build/test_adxl345"

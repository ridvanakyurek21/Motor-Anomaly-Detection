#!/bin/sh
set -eu
root=$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)
build=$(mktemp -d)
trap 'rm -rf "$build"' EXIT HUP INT TERM
"${CC:-gcc}" -std=c11 -Wall -Wextra -Werror -Wconversion -Wshadow -pedantic \
    -g -O1 -fsanitize=undefined -fno-sanitize-recover=all \
    -I"$root/Tests/BME280/fake_hal" -I"$root/Components/BME280" \
    "$root/Tests/BME280/test_bme280.c" "$root/Components/BME280/bme280.c" \
    "$root/Components/BME280/bme280_stm32.c" -lm -o "$build/test_bme280"
"$build/test_bme280"

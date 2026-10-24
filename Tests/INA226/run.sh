#!/bin/sh
set -eu
root=$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)
build=$(mktemp -d)
trap 'rm -rf "$build"' EXIT HUP INT TERM
"${CC:-gcc}" -std=c11 -O1 -g -Wall -Wextra -Werror -Wconversion -Wshadow -pedantic \
 -fsanitize=undefined,float-cast-overflow -fno-sanitize-recover=all \
 -I"$root/Tests/INA226/fake_hal" -I"$root/Components/INA226" \
 "$root/Tests/INA226/test_ina226.c" "$root/Components/INA226/ina226.c" \
 "$root/Components/INA226/ina226_stm32.c" -lm -o "$build/test"
"$build/test"

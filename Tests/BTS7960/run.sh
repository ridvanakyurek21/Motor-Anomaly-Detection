#!/bin/sh
set -eu
root=$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)
build=$(mktemp -d)
trap 'rm -rf "$build"' EXIT HUP INT TERM
"${CC:-gcc}" -std=c11 -O1 -g -Wall -Wextra -Werror -Wconversion -Wshadow -pedantic \
 -fsanitize=undefined -fno-sanitize-recover=all \
 -I"$root/Tests/BTS7960/fake_hal" -I"$root/Components/BTS7960_Motor_Driver" \
 "$root/Tests/BTS7960/test_bts7960.c" \
 "$root/Components/BTS7960_Motor_Driver/bts7960_motor_driver.c" \
 "$root/Components/BTS7960_Motor_Driver/bts7960_motor_driver_stm32.c" -lm -o "$build/test"
"$build/test"

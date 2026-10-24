#!/bin/sh
set -eu
root=$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)
build=$(mktemp -d)
trap 'rm -rf "$build"' EXIT HUP INT TERM
"${CC:-gcc}" -std=c11 -O1 -g -Wall -Wextra -Werror -Wconversion -Wshadow -pedantic \
 -fsanitize=undefined -fno-sanitize-recover=all \
 -I"$root/Tests/Motor_Encoder/fake_hal" -I"$root/Components/Motor_Encoder" \
 "$root/Tests/Motor_Encoder/test_encoder.c" \
 "$root/Components/Motor_Encoder/motor_encoder.c" \
 "$root/Components/Motor_Encoder/motor_encoder_stm32.c" -lm -o "$build/test"
"$build/test"

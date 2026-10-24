#!/bin/sh
set -eu
root=$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)
build=$(mktemp -d)
trap 'rm -rf "$build"' EXIT HUP INT TERM
"${CC:-gcc}" -std=c11 -Wall -Wextra -Werror -Wconversion -Wshadow -pedantic \
    -g -O1 -fsanitize=undefined -fno-sanitize-recover=all \
    -I"$root/Tests/NTC/fake_hal" -I"$root/Components/NTC" \
    "$root/Tests/NTC/test_ntc.c" "$root/Components/NTC/ntc.c" \
    "$root/Components/NTC/ntc_stm32.c" -lm -o "$build/test_ntc"
"$build/test_ntc"

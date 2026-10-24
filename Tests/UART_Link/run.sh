#!/bin/sh
set -eu
root=$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)
build=$(mktemp -d)
trap 'rm -rf "$build"' EXIT HUP INT TERM
"${CC:-gcc}" -std=c11 -O1 -g -Wall -Wextra -Werror -Wconversion -Wshadow -pedantic \
 -fsanitize=address,undefined -fno-sanitize-recover=all \
 -I"$root/Tests/UART_Link/fake_hal" -I"$root/Components/UART_Link" \
 "$root/Tests/UART_Link/test_uart.c" "$root/Components/UART_Link/uart_link.c" \
 "$root/Components/UART_Link/uart_protocol.c" "$root/Components/UART_Link/uart_link_stm32.c" \
 -o "$build/test"
ASAN_OPTIONS="${ASAN_OPTIONS:-detect_leaks=0}" "$build/test"
"${CC:-gcc}" -std=c11 -O2 -g -Wall -Wextra -Werror -Wconversion -Wshadow -pedantic \
 -shared -fPIC -fsanitize=undefined -fno-sanitize-recover=all \
 -I"$root/Components/UART_Link" "$root/Tests/UART_Link/bridge.c" \
 "$root/Components/UART_Link/uart_link.c" "$root/Components/UART_Link/uart_protocol.c" \
 -o "$build/bridge.so"
PYTHONDONTWRITEBYTECODE=1 python3 "$root/Tests/UART_Link/test_pc.py" "$build/bridge.so"

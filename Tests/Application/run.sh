#!/bin/sh
set -eu
root=$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)
build=$(mktemp -d)
trap 'rm -rf "$build"' EXIT HUP INT TERM
"${CC:-gcc}" -std=c11 -O1 -g -Wall -Wextra -Werror -Wconversion -Wshadow -pedantic \
 -fsanitize=address,undefined -fno-sanitize-recover=all -I"$root/App/Inc" \
 "$root/App/Src/app_core.c" "$root/Tests/Application/test_core.c" -o "$build/test"
ASAN_OPTIONS="${ASAN_OPTIONS:-detect_leaks=0}" "$build/test"
"${CC:-gcc}" -std=c11 -O2 -Wall -Wextra -Werror -Wconversion -Wshadow -pedantic \
 -shared -fPIC -fsanitize=undefined -fno-sanitize-recover=all -I"$root/App/Inc" \
 "$root/App/Src/app_core.c" "$root/Tests/Application/bridge.c" -o "$build/app.so"
PYTHONDONTWRITEBYTECODE=1 python3 "$root/Tests/Application/test_gateway.py" "$build/app.so"
PYTHONDONTWRITEBYTECODE=1 python3 "$root/Tests/Application/test_integration.py"
PYTHONDONTWRITEBYTECODE=1 python3 "$root/Tests/Application/test_api_v1.py"

# The serial console harness needs its own real C bridge (not unittest discovery).
"${CC:-gcc}" -std=c11 -O2 -Wall -Wextra -Werror -Wconversion -Wshadow -pedantic \
 -shared -fPIC -fsanitize=undefined -fno-sanitize-recover=all -I"$root/App/Inc" \
 "$root/App/Src/app_core.c" "$root/Tests/Application/console_bridge.c" -o "$build/console.so"
PYTHONDONTWRITEBYTECODE=1 python3 "$root/Tests/Application/test_console.py" "$build/console.so"

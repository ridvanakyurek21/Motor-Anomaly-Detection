#!/usr/bin/env bash
# MotorScope Flutter uygulamasını derler.
#   tools/app_build.sh        # web + Android APK
#   tools/app_build.sh web    # yalnız web (sunucu bunu yayınlar)
#   tools/app_build.sh apk    # yalnız APK -> Apps/motorscope_app/build/app/outputs/flutter-apk/app-release.apk
set -euo pipefail
cd "$(dirname "$0")/../Apps/motorscope_app"
if command -v flutter >/dev/null 2>&1; then FLUTTER=flutter; elif [ -x "$HOME/sdk/flutter/bin/flutter" ]; then FLUTTER="$HOME/sdk/flutter/bin/flutter"; else echo "flutter bulunamadı; PATH'e ekleyin veya FLUTTER değişkenini ayarlayın" >&2; exit 1; fi
FLUTTER="${FLUTTER:-flutter}"
what="${1:-all}"
"$FLUTTER" pub get >/dev/null
if [ "$what" = all ] || [ "$what" = web ]; then
  "$FLUTTER" build web --release --no-web-resources-cdn
fi
if [ "$what" = all ] || [ "$what" = apk ]; then
  "$FLUTTER" build apk --release
  echo "APK: $(pwd)/build/app/outputs/flutter-apk/app-release.apk"
fi

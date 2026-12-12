#!/usr/bin/env bash
# MotorScope Flutter uygulamasını derler.
#   tools/app_build.sh        # web + Android APK
#   tools/app_build.sh web    # yalnız web (sunucu bunu yayınlar)
#   tools/app_build.sh apk    # yalnız APK -> Apps/motorscope_app/build/app/outputs/flutter-apk/app-release.apk
set -euo pipefail
cd "$(dirname "$0")/../Apps/motorscope_app"
export PATH="$HOME/sdk/flutter/bin:$PATH"
what="${1:-all}"
flutter pub get >/dev/null
if [ "$what" = all ] || [ "$what" = web ]; then
  flutter build web --release --no-web-resources-cdn
fi
if [ "$what" = all ] || [ "$what" = apk ]; then
  flutter build apk --release
  echo "APK: $(pwd)/build/app/outputs/flutter-apk/app-release.apk"
fi

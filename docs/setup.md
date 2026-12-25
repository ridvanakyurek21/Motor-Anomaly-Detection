# Kurulum ve çalıştırma

## Gereksinimler

- Python 3.14 (test edilen sürüm), `pip`
- STM32CubeIDE 2.2.0 (firmware derleme/yükleme)
- Flutter SDK (web/Android)
- `arm-none-eabi-gcc` (firmware komut satırı derlemesi için)
- Gerçek kart kullanımında STM32F4 Discovery + USB-UART + 12 V motor beslemesi

## 1. Python ortamı

Proje kökünde:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Aktif bağımlılıklar: FastAPI, Uvicorn, Pydantic, NumPy, SciPy, scikit-learn, pyserial.
Docker/PostgreSQL gerekmez.

## 2. Veritabanı ve kalibrasyon

Depoda büyük veritabanları ve PIN dosyaları yoktur. Yalnızca küçük bir sanal ADXL
kalibrasyon örneği bulunur:

- `App/Data/server-virtual-adxl/calibration.json`

Gerçek kartta kendi ortamınızda kalibrasyon yapın. Replay kullanacaksanız geçmiş veri
arşivini `App/Data/bench-history.sqlite` olarak yerleştirin.

## 3. Sunucu

### Gerçek kart

```bash
python3 -m App.Server --port 8815
```

Varsayılan UART: `/dev/ttyUSB0`. Pin dosyası yoksa sunucu bir PIN üretir.

### Kart olmadan replay

```bash
python3 -m App.Server --replay healthy-10 --port 8815
```

### Sanal ADXL (motor kilitli)

```bash
python3 -m App.Server --virtual-adxl --port 8815
```

Sanal ADXL gerçek titreşim ölçümü değildir; haberleşme, kayıt ve alarm hattını test eder.

## 4. Flutter web / Android

```bash
cd Apps/motorscope_app
flutter pub get
flutter build web
flutter build apk --release
```

- Web çıktısı: `Apps/motorscope_app/build/web/` (FastAPI tarafından sunulur).
- Android APK: `Apps/motorscope_app/build/app/outputs/flutter-apk/app-release.apk`.
- Geliştirme: `flutter run -d chrome`.

## 5. Firmware

```bash
python3 App/build_firmware.py
```

Çıktı: `Firmware/STM32_Motor_Monitoring.elf`. Yükleme STM32CubeIDE veya ST-Link ile
yapılır. `tools/demo_flash.sh` normal firmware yazar; sanal ADXL firmware'ini kaldırır.

## 6. Testler

```bash
PYTHONPATH=.:Tests/Application python3 -m unittest discover -s Tests/Application -p 'test_*.py'
```

Firmware sürücü testleri ve C harness'ları için `Tests/README.md` içindeki komutları
kullanın. Testler sahte HAL kullanır; motoru hareket ettirmez.

## 7. Motor güvenliği

- Motoru yalnız kullanıcı onayıyla çalıştırın.
- UART'ta aynı anda tek süreç olmalı.
- Fiziksel E-stop yoktur; acil durdurma yazılım komutudur.
- Aşırı yük, dengesizlik ve sıcaklık testleri kontrollü tezgâh ortamında yapılmalıdır.

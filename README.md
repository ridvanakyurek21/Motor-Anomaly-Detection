# STM32 Motor Monitoring

STM32F407VG tabanlı motor izleme ve kontrol firmware'i; UART üzerinden PC istemcisi,
beş ölçüm kaynağı ve BTS7960 motor sürücüsü içerir. Firmware sürümü **1.0.0-rc1**,
uygulama entegrasyon sözleşmesi **UART API v1.1**'dir.

## Başlangıç

- [AI geliştirme için başlangıç ve devir belgesi](App/AI/README.md)
- [Kartı çalıştırma, bağlantılar ve debug](App/RUN_TR.md)
- [PC uygulaması için API ve SDK rehberi](App/PC/README.md)
- [Bayt düzeyinde sabit UART sözleşmesi](App/API_V1.md), [makine sözlüğü](App/API_V1.json)
- [Firmware mimarisi](App/README.md)
- [Yazılım testleri](Tests/README.md), [fiziksel doğrulama](App/QUALIFICATION_TR.md)
- [Korunan kart kabul sonuçları ve açık konular](App/Evidence/README.md)

## Donanım

| İşlev | Bağlantı | Açıklama |
|---|---|---|
| PC UART | USART2 PA2 TX / PA3 RX | 115200, 8N1, ortak GND, harici USB–UART |
| Debug | ITM / SWV port 0 | printf → ITM_SendChar; CPU 168 MHz |
| Sensör hattı | I2C1 PB6 SCL / PB9 SDA | 100 kHz; paylaşılan mutex |
| ADXL345 | I2C 0x53 | İvme, ham sayımlar |
| INA226 | I2C 0x40 | Akım, gerilim, güç; R100 = 0.1 Ω |
| BME280 | I2C 0x76 | Sıcaklık, basınç, bağıl nem |
| NTC | ADC1_IN0 PA0 | 10 kΩ, Beta3950 varsayımı |
| Motor PWM | TIM1 PE9 / PE11 | RPWM / LPWM, 20 kHz |
| Sürücü enable | PB0 / PB1 | R_EN / L_EN |
| Encoder | TIM3 PC6 / PB5 | A/B; 3960 count/tur varsayımı |

Motor açılışta durur. Hareket için ayrı ARM ve DUTY gerekir. Heartbeat kesilince
500 ms sonunda motor durdurulur ve fault kilitlenir. DUTY hız geri besleme ayarı
değil, işaretli PWM oranıdır. NTC ve encoder ölçeği henüz referansla kalibre edilmemiştir.

## Proje düzeni

| Dizin | İçerik |
|---|---|
| `App/Inc`, `App/Src` | Uygulama, FreeRTOS entegrasyonu ve kart adaptörleri |
| `App/PC` | SDK, protokol, konsol ve kabul testleri |
| `Components` | Bağımsız sensör, motor, encoder ve UART sürücüleri |
| `Core`, `USB_HOST` | CubeMX kaynakları |
| `Drivers`, `Middlewares` | STM32 HAL/CMSIS, FreeRTOS ve üretici lisansları |
| `Tests` | Host testleri, sahte HAL ve gerekli referans fixture'ları |
| `App/Evidence` | Küçük, gerçek kart kabul raporları |
| `App/Data` | Yeniden bağlantı için yerel ölçüm geçmişi; üretilen veri |
| `Debug`, `Firmware` | Derleme çıktıları; kaynak kod değildir |

## Derleme ve geliştirme

STM32CubeIDE 2.2.0 ile projeyi açıp Debug yapılandırmasını derleyin. Aktif launch
`Debug/STM32_Motor_Monitoring.elf` dosyasını kullanır. Alternatif bağımsız derleme:

```sh
python3 App/build_firmware.py
```

Bu komut `Firmware/STM32_Motor_Monitoring.elf` üretir; otomatik yükleme yapmaz.
Araç zinciri otomatik bulunur; farklı kurulumda `ARM_CC` ortam değişkenini kullanın.
CubeMX yeniden kod üretirse `python3 App/restore_cubemx.py` ardından temiz derleme
ve [testler](Tests/README.md) çalıştırılmalıdır. `.cproject` içindeki `fileVersion`
bilgisi ve FreeRTOS include/source yolları korunmalıdır.

PC bağımlılıkları: Python 3.11+ ve pyserial. Proje kökünde:

```sh
python3 -m pip install -r requirements.txt
python3 App/PC/console.py /dev/ttyUSB0
```

Kendi C/C++ kaynaklarımız `.clang-format`, Python kaynakları `pyproject.toml`
ile biçimlendirilir. Üretici ve CubeMX kaynakları topluca biçimlendirilmez.
Geliştirme araçları `requirements-dev.txt` içindedir:

```sh
python3 -m black --workers 1 App Tests
```

C için clang-format'ı `App/Inc`, `App/Src`, `Components`, `Tests` altındaki `.c/.h`
dosyalarına uygulayın. API değişikliklerinde tel sözleşmesi ve geriye uyumluluk
testleri birlikte değerlendirilmelidir; mevcut v1.1 alanlarının anlamı değiştirilmez.

## İki backend planı

[Merkezi servis ve Linux edge backend mimarisi, veritabanı şemaları ve uygulama sırası](docs/backend-plan/README.md).
Durum:26 Ekim 2026 — [backend uygulaması ve çalıştırma bilgileri](Backend/README.md).
[Tamamlananlar ve kalan işler](Backend/IMPLEMENTATION_STATUS.md); mobil/web arayüz içermez.


## Flutter web, yönetici ve teknisyen portalı

Yerel hesaplı sistemi başlatmak için proje kökünde `./start_app.sh` çalıştırın.
İlk yönetici parolasını terminalde siz belirlersiniz. Web: http://localhost:8082.
Müşteri kaydı, servis yetkileri, teknisyen ataması ve kurulum onayları için
[portal kullanım kılavuzuna](Frontend/motor_console/QUICK_START_TR.md), doğrulanmış
kapsam için [test raporuna](Frontend/motor_console/VALIDATION.md) bakın.
Bu komut motoru çalıştırmaz; localhost geliştirme ortamını başlatır.

## Hocaya sunum ve yazılım kabulü

[Sunum rehberi](docs/presentation/README_TR.md), [teknik savunma](docs/presentation/DEFENSE_QA_TR.md), [kanıt tablosu](docs/presentation/ACCEPTANCE_TR.md).

`python3 tools/verify_presentation.py --identity --stack` yazılım kabulünü; `python3 tools/presentation_ai.py` UART açmadan kayıtlı veri ve sentetik sapma gösterimini çalıştırır. Stack testi öncesinde aynı portlardaki yerel uygulamayı kapatın. Model skoru gerçek arıza olasılığı değildir; fiziksel/genel model kabul sınırları sunum dosyasında belirtilmiştir.

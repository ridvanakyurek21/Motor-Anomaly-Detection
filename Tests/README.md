# Testler

Bu depo aktif MotorScope hattının testlerini içerir. Testler sahte HAL, firmware ikizi
veya geçici SQLite dosyaları kullanır; normal çalıştırmada motoru hareket ettirmez.

## Python testleri

Proje kökünde, sanal ortam aktifken:

```bash
PYTHONPATH=.:Tests/Application python3 -m unittest discover -s Tests/Application -p 'test_*.py'
```

Kapsanan başlıca alanlar:

- sunucu API'si, PIN/veli/ölü adam akışı ve oturum yönetimi,
- `DeviceClient` / transport / gateway ve SQLite commit + ACK davranışı,
- v3.1 hibrit AI ve sanal hız,
- sanal ADXL paneli,
- firmware ikizi ile uçtan uca akış,
- firmware emülatörü ve test sahte kartları.

Bazı testler birkaç dakika sürebilir. Ağır donanım testleri ayrıdır; gerçek kart
gerektiren komutlar [App/RUN_TR.md](../App/RUN_TR.md) içindedir.

## C testleri

```bash
sh Tests/ADXL345/run.sh
sh Tests/BME280/run.sh
sh Tests/INA226/run.sh
sh Tests/NTC/run.sh
sh Tests/Motor_Encoder/run.sh
sh Tests/BTS7960/run.sh
sh Tests/UART_Link/run.sh
sh Tests/Application/run.sh
```

Bazı C testleri `arm-none-eabi-gcc` ve gerçek HAL/CMSIS kaynaklarını kullanır.
`check_arm.sh` betikleri gerçek HAL ile strict derleme yapar.

## Kapsam notu

Bu depo üretim hattına odaklanır; tarihsel araştırma ve deneysel model testleri bu
sürüme dahil edilmemiştir. Veri gerektiren testler `App/Data` altındaki yerel arşivle
çalışır; arşiv depoda bulunmaz.

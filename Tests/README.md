# Yazılım doğrulaması

Testler üretim kodunun parçası değildir; sürücü ve sabit API davranışını koruyan
geliştirme kaynaklarıdır. Sahte HAL ve C bridge dosyaları bu nedenle tutulur.

## Tüm yazılım kontrolleri

Proje kökünde, GCC, Python ve ARM araç zinciri kurulu iken:

```sh
python3 App/PC/qualification.py software
python3 -m unittest discover -s Tests/Application -p test_qualification.py
```

İlk komut sensör/motor/encoder/UART sürücüleri, uygulama, gateway, API, SDK ve
strict ARM kontrollerini çalıştırır. Sonuçları `App/Validation/` altında üretir.
Donanıma bağlanmaz ve firmware yüklemez.

## Bağımsız gruplar

| Komut | Kapsam |
|---|---|
| `sh Tests/ADXL345/run.sh` | İvme sürücüsü, hata durumları |
| `sh Tests/BME280/run.sh` | BME280 ölçüm/dönüşüm |
| `sh Tests/BME280/run_equivalence.sh` | Korunan referansa sayısal eşdeğerlik |
| `sh Tests/INA226/run.sh` | Akım/gerilim/güç ve taşma |
| `sh Tests/NTC/run.sh` | ADC/direnç/sıcaklık ve sınırlar |
| `sh Tests/Motor_Encoder/run.sh` | Sayaç sarımı, yön ve RPM |
| `sh Tests/BTS7960/run.sh` | PWM/yön/enable/durdurma |
| `sh Tests/UART_Link/run.sh` | COBS, CRC, ACK, pencere ve Python uyumu |
| `sh Tests/UART_Link/check_arm.sh` | Gerçek HAL ile aktif DMA adaptörü |
| `sh Tests/Application/run.sh` | Durum makinesi, gateway, entegrasyon, API/SDK |
| `sh Tests/Application/check_arm.sh` | Gerçek HAL/CMSIS/FreeRTOS ile strict C derleme |

BME280 `reference_v1_1_0/*.txt` dosyaları yedek değil, eşdeğerlik testinin
aktif girdileridir. Üretim derlemesine dahil edilmezler.

## Gerçek kart

[Çalıştırma rehberi](../App/RUN_TR.md) ve [fiziksel doğrulama planı](../App/QUALIFICATION_TR.md).
`api_acceptance.py --final-3min` motoru hareket ettirir; otomatik test bu README'yi
okumakla başlatılmaz. Yazılım simülasyonu elektriksel çıkışı veya kalibrasyonu
kanıtlamaz. PASS / FAIL / UNVERIFIED ayrımı raporda korunmalıdır.

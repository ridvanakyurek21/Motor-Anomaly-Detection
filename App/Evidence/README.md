# Korunan gerçek kart kabul kanıtları

Bu dosyalar 17 Ekim 2026 tarihli önceki gerçek kart testlerinden değiştirilmeden
korunmuştur. Kaynak temizliği sonrası donanıma yeniden yükleme yapılmamıştır.

| Dosya | Kapsam |
|---|---|
| [api-v1-acceptance.json](api-v1-acceptance.json) | API v1.1 gerçek kart kabulü |
| [final-3min.json](final-3min.json) | 178.2 saniyelik son API/motor/akış kabulü |
| [API_ACCEPTANCE_TR.md](API_ACCEPTANCE_TR.md) | O tarihteki kabul kararı ve sınırlar |

Son kabulde beş sensör hata kodu üretmedi; ±20% yön/durdurma, ESTOP ve heartbeat
kontrolleri geçti. Kademeli 70/80/90/100% testleri geçti. 100% tutma 10.042 saniye,
medyan hız 111.363 RPM, medyan akım 149.522 mA, gerilim 12.622–12.626 V idi.
Son durum DISARMED, duty=0, faults=0, token=0; akış kapalı ve kuyruklar boştu.

Bunlar tüm koşullarda hatasızlık garantisi değildir. NTC Beta3950 ve encoder
3960 count/tur varsayımları, ADXL345 fiziksel kalibrasyonu ve INA226 referans akım
ölçümü açık kalır. Önceki bir reset oturumunda I2C BUSY görüldü; güç kesip açtıktan
sonra kabul geçti. Kök neden ve otomatik I2C kurtarma henüz doğrulanmadı.
PWM dalga biçimi, yük altı davranış ve bağımsız koruma ayrıca ölçülmelidir.
Kümülatif UART sayaçları eski başarısız denemeleri de içerebilir.

Eski tekrarlı rapor/DB arşivleri kaldırılmıştır; ölçümler tek
`../Data/bench-history.sqlite` dosyasında korunur.

Kaynak temizliği ve son yazılım kontrolleri: [source-cleanup-20261017](source-cleanup-20261017/README.md).

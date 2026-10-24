# Firmware mimarisi

Kullanım için [RUN_TR.md](RUN_TR.md), uygulama entegrasyonu için
[PC/README.md](PC/README.md), tel sözleşmesi için [API_V1.md](API_V1.md).

## Katmanlar

| Kaynak | Sorumluluk |
|---|---|
| `Inc/app_api.h` | Sabit API sürümü, komutlar, ayar anahtarları ve birimler |
| `Src/app_core.c` | HAL/RTOS bağımsız durum makinesi, doğrulama, API, kayıt kuyruğu |
| `Src/app_board.c` | Pinler, sensör çağrıları, ayarlar, sayısal dönüşümler |
| `Src/app_runtime.c` | Statik task'lar, kaynak sahipliği, kuyruklar ve akış kontrolü |
| `Src/app_uart.c` | USART2 DMA, IRQ ve HAL callback bağlantısı |
| `Src/app_debug.c` | ITM logları, fault logları ve hata ayıklama |
| `Inc/FreeRTOSConfig.h` | Statik bellek, tick ve öncelik ayarları |
| `../Components` | Taşınabilir sürücüler ve HAL adaptörleri |
| `PC/transport.py` | PC tarafı COBS/CRC, sıralama, ACK ve tekrar gönderme |
| `PC/gateway.py` | Cihaz kimliği, SQLite commit ve uygulama onayı |

`Core/Src/main.c` çevre birimleri başladıktan sonra `AppStart()` çağırır.
USB host başlatılmaz; PC bağlantısı UART2'dir. CubeMX kaynakları korunur.

## FreeRTOS ve eşzamanlılık

FreeRTOS V10.3.1, statik task/queue/semaphore belleği ve 1 kHz tick kullanılır.
Beş task'ın her biri 1536 word stack ayırır.

| Task | Öncelik | Sahiplik |
|---|---:|---|
| motor | 5 | Durum makinesi ve BTS7960 çıkışları |
| uart | 4 | UART protokolü, spool, teslim/onay sıralaması |
| fast-sensors | 3 | ADXL345 ve encoder |
| slow-sensors | 2 | INA226, BME280 ve NTC |
| health | 1 | Task ilerlemesi, stack kontrolü, IWDG besleme |

İki sensör task'ı I2C1'i aynı mutex ile korur. ISR içinde paket ayrıştırma,
sensör okuma veya motor komutu yürütülmez. UART/USART IRQ önceliği 5'tir.
SVC ve PendSV FreeRTOS portuna aittir; SysTick HAL ve RTOS tick'lerini besler.

Normal ve acil komut kuyrukları ayrıdır. Durdurma, daha önce kuyruğa alınmış
hareket komutlarının generation'ını geçersiz kılar. Yayımlanan durum ve görevler
arası alanlar kritik bölgelerle aktarılır. Yeni bir sürücü eklerken tek kaynak
sahipliğini ve I2C mutex'ini koruyun.

## Motor sözleşmesi

DISARMED → ARM → ARMED → sıfırdan farklı DUTY → RUNNING.
STOP/DISARM token'ı siler; tekrar hareket için yeni ARM gerekir. ESTOP ve heartbeat
kaybı FAULTED üretir; CLEAR motoru çalıştırmaz, DISARMED durumuna döndürür.
Heartbeat süresi 500 ms; pozitif/negatif DUTY iki yönü seçer. PWM 20 kHz'dir.
DUTY argümanı yüzde ×100'dür: 89% = 8900, −20% = −2000.

Komut başarı yanıtı, fiziksel hareket veya doğru sensör kalibrasyonu kanıtı değildir.
Firmware'de kapalı çevrim RPM kontrolü, bağımsız aşırı akım/sıcaklık/stall trip'i ve
kimlik doğrulama yoktur. PC testlerinin örneklenmiş akım kontrolü donanım korumasının
yerini tutmaz. Mevcut elektriksel/kalibrasyon sınırları [kanıt notlarında](Evidence/README.md).

## Ölçüm ve kalıcı kayıt

Örnekler sensör kimliği, boot kimliği, global record, sensör sequence, zaman,
durum kodu, kalite bayrakları ve üç i32 değer taşır. Zaman alanı mikrosaniye
olarak kodlanır, gerçek çözünürlüğü 1 ms'dir. En fazla altı kayıt paketlenir.

UART link ACK'i RAM kabulünü gösterir. STORED_ACK ayrı bir katmandır: PC ancak
SQLite commit tamamlandıktan sonra kesintisiz record sınırını onaylar. STM32 spool
32 kayıtlık RAM'dir; üzerine yazmak yerine akış duraklatılır. Bu nedenle yeniden
bağlanan PC önceki DB'yi kullanmalıdır; ölçüm geçmişi rastgele silinmez.
Cihaz resetlenirse RAM spool ve RAM ayarları kaybolur.

## Bakım

- Kart değişikliği: `app_board.*` ve CubeMX `.ioc` birlikte incelenir.
- API değişikliği: `app_api.h`, PC sözlüğü, sözleşme ve uyumluluk testleri birlikte güncellenir.
- CubeMX üretimi: `python3 App/restore_cubemx.py`; temiz derleme ve strict ARM testi.
- Yazılım doğrulaması: [Tests/README.md](../Tests/README.md).
- Fiziksel kabul: [QUALIFICATION_TR.md](QUALIFICATION_TR.md).

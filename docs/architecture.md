# Mimari

MotorScope dört katmandan oluşur: STM32 firmware'i, PC veri hattı, FastAPI sunucusu ve
Flutter arayüzü. AI karar noktası PC tarafındaki sunucuda çalışır.

```mermaid
flowchart LR
    subgraph Edge["Motor tezgâhı"]
        MOTOR["JGB37-520 motor"]
        DRV["BTS7960 sürücü"]
        SENS["ADXL345 · INA226 · NTC · BME280 · enkoder"]
        FW["STM32F407 + FreeRTOS"]
        MOTOR --- DRV --- FW
        SENS --- FW
    end

    UART["UART 115200 8N1<br/>COBS + CRC32 · ACK"]
    PC["PC hattı<br/>DeviceClient → transport → gateway"]
    DB[("SQLite")]
    AI["v3.1 hibrit anomali motoru"]
    API["FastAPI"]
    UI["Flutter web / Android"]

    FW --> UART --> PC --> DB
    PC --> API
    DB --> AI --> API --> UI
```

## 1. Firmware

- MCU: STM32F407VG, 168 MHz.
- FreeRTOS: 5 statik görev; dinamik bellek ayırma kullanılmaz.
- Sensör sürücüleri: ADXL345, INA226, NTC, BME280, Hall enkoder, BTS7960, UART.
- UART protokolü: COBS + CRC32, ACK, pencere 8, 250 ms tekrar, 32 kayıtlık spool,
  40 ms'de en fazla 6 kayıt.
- Motor güvenliği: motor açılışta durur; heartbeat kesilirse 500 ms içinde durdurulur.
- Fiziksel acil durdurma donanımı yoktur; `estop` yazılım komutudur.

## 2. PC veri hattı

- `App/PC/device_client.py`: kartın tek UART sahibi; arka plan thread'i yoktur.
- `App/PC/transport.py`: seri çerçeveleme, COBS/CRC32 ve Go-back-N pencere yönetimi.
- `App/PC/gateway.py`: gelen kayıtları SQLite'a yazar; her örnek ayrı bir transaction'dır.
- Veri yazıldıktan sonra karta `STORED_ACK` döner; kart spool'u bu ACK'ten sonra boşalır.
- Aynı anda ikinci bir UART istemcisi açılmamalıdır.

## 3. Sunucu

`App/Server/` altındadır.

- FastAPI + Uvicorn; `App/PC` üzerinden kartı yönetir.
- SQLite'a doğrudan Python `sqlite3` ile bağlanır; Docker/PostgreSQL/ORM yoktur.
- PIN'li motor kontrolü, ölü adam ve yazılım E-stop sunar.
- Web derlemesini `Apps/motorscope_app/build/web/` altından statik dosya olarak sunar.
- Sanal ADXL paneli (`/adxl`) ve replay/emülatör modları geliştirme içindir.

## 4. AI

- Aktif yol: tek sınıflı istatistiksel normal davranış modeli + fizik kuralları.
- Model dosyaları JSON istatistikleridir; sinir ağı ağırlığı yüklenmez.
- `App/AI/fazd_v3/` altında `hybrid.py`, `v31.py`, `core.py`, `order1x.py`, `vibtach.py`,
  `extra.py` bulunur.
- Ayrıntı: [ai.md](ai.md).

## 5. Arayüz

- Flutter/Dart; aynı kod tabanı web ve Android'e derlenir.
- `lib/api.dart` 500 ms'de `/api/live`, 3 s'de `/api/alarms` okur.
- Ekranlar: genel bakış, grafikler, alarmlar, kontrol, ayarlar.
- Android APK aynı kodun release derlemesidir; mağaza yayını yapılmamıştır.

## Güvenlik kuralları

1. Motor kullanıcı onayı olmadan çalıştırılmaz.
2. UART'ın tek sahibi vardır.
3. Karttaki sanal ADXL firmware'i normal firmware ile ezilmez.
4. `demo_flash.sh` normal firmware yazar; sanal ADXL'yi kaldırır.
5. Fiziksel E-stop olmadığı için uzaktan ve gözetimsiz motor testi yapılmaz.

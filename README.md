# MotorScope

**STM32 Tabanlı Yapay Zekâ Destekli Motor İzleme ve Anomali Tespiti**

[![STM32F407](https://img.shields.io/badge/MCU-STM32F407-1f6feb?style=for-the-badge)](https://www.st.com/en/microcontrollers-microprocessors/stm32f407vg.html)
[![FreeRTOS](https://img.shields.io/badge/RTOS-FreeRTOS-2ea043?style=for-the-badge)](https://www.freertos.org/)
[![Python](https://img.shields.io/badge/Python-3.14-3776ab?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/API-FastAPI-009688?style=for-the-badge&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Flutter](https://img.shields.io/badge/UI-Flutter%20web%20%2B%20Android-02569b?style=for-the-badge&logo=flutter&logoColor=white)](https://flutter.dev/)
[![SQLite](https://img.shields.io/badge/DB-SQLite-003b57?style=for-the-badge&logo=sqlite&logoColor=white)](https://sqlite.org/)

MotorScope; STM32F407 üzerinde çalışan FreeRTOS firmware'i, güvenilir UART veri hattı,
Python/FastAPI tabanlı sunucu, Flutter web/Android arayüzü ve açıklanabilir bir anomali
motorunu bir araya getiren uçtan uca bir motor izleme sistemidir.

> **Durum:** Bitirme projesi prototipi. Donanım üzerinde gerçek sensör kayıtlarıyla
> doğrulanmıştır; ancak saha/üretim sertifikası ve fiziksel acil durdurma sistemi yoktur.

## Video

https://github.com/user-attachments/assets/c69176d2-84b0-4b4a-ae65-a31e81934766

---

## Öne çıkanlar

- **5 ölçüm kaynağı:** ADXL345, INA226, NTC, BME280 ve Hall enkoder arayüzü.
- **Güvenilir UART:** COBS + CRC32, ACK, pencere 8, 250 ms tekrar, 32 kayıtlık spool.
- **Tek UART sahibi:** PC sunucusu kartın tek erişim noktasıdır; ikinci istemci açılmaz.
- **Veri kaybına karşı:** Her örnek ayrı SQLite transaction'ıyla yazılır; karta `STORED_ACK` döner.
- **Açıklanabilir AI:** Tek sınıflı normal davranış modeli + fizik kuralları; sinir ağı ağırlığı yüklenmez.
- **Web + Android:** Aynı Flutter/Dart kodu; web derlemesi FastAPI tarafından sunulur.
- **Güvenli kontrol:** PIN'li motor kontrolü, ölü adam (dead-man) ve yazılım E-stop.
- **Şeffaf sonuçlar:** Sentetik enjeksiyon, gerçek arıza ve bilinen sınırlar ayrı ayrı raporlanır.

## Mimari

```mermaid
flowchart LR
    subgraph Bench["STM32F407 / motor tezgâhı"]
        M["DC motor<br/>JGB37-520"]
        D["BTS7960<br/>sürücü"]
        S["ADXL345 · INA226<br/>NTC · BME280<br/>enkoder arayüzü"]
        F["FreeRTOS firmware"]
        M --- D
        D --- F
        S --- F
    end

    U["UART v1.1<br/>115200 8N1 · COBS + CRC32"]
    P["PC veri hattı<br/>DeviceClient → transport → gateway"]
    DB[("SQLite 3<br/>samples · messages<br/>streams · installations")]
    AI["Anomali motoru<br/>medyan/MAD + robust z<br/>+ fizik kuralları"]
    API["FastAPI sunucusu<br/>PIN'li kontrol · ölü adam"]
    UI["Flutter<br/>web + Android"]

    F --> U --> P --> DB
    P --> API
    DB --> AI
    AI --> API
    API --> UI
```

**Veri akışı:** sensör → UART → `DeviceClient` → `gateway` → SQLite → AI değerlendirmesi →
`/api/live` → Flutter. Motor komutları PIN ister; durdurma ve acil durdurma PIN istemez.

## Donanım

| İşlev | Bağlantı | Not |
|---|---|---|
| MCU | STM32F407VG, 168 MHz | STM32F4 Discovery |
| İşletim sistemi | FreeRTOS | 5 statik görev |
| Motor | JGB37-520, 12 V, 110 rpm | BTS7960 sürücü |
| PC UART | USART2 PA2/PA3, 115200 8N1 | Harici USB–UART |
| ADXL345 | I2C1 PB6/PB9, 0x53 | Fiziksel sensör söküldü; güncel demoda sanal ADXL kullanılır |
| INA226 | I2C1, 0x40 | 12 V hattı; akım/gerilim/güç |
| NTC | ADC1_IN0, PA0 | 10 kΩ, Beta3950 varsayımı |
| BME280 | I2C1, 0x76 | Ortam sıcaklığı, basınç, nem |
| Enkoder | TIM3 PC6/PB5 | Devrede kırık; hız titreşimden sanal takometreyle tahmin edilir |
| Motor PWM | TIM1 PE9/PE11 | RPWM/LPWM, 20 kHz |
| Sürücü enable | PB0/PB1 | R_EN/L_EN |

**Güvenlik sınırları:** Motor açılışta durur; hareket için ayrı ARM/DUTY gerekir.
Heartbeat kesilirse firmware 500 ms içinde motoru durdurur. Fiziksel E-stop yoktur.
INA226 ölçümü ~800 mA üzerinde doyabilir.

## Yazılım bileşenleri

| Katman | Yer | Görev |
|---|---|---|
| Firmware | `App/Inc`, `App/Src`, `Components/`, `Core/` | Sensör sürücüleri, FreeRTOS görevleri, UART protokolü, motor güvenliği |
| PC/SDK | `App/PC/` | `DeviceClient`, transport, gateway, protokol ve kabul araçları |
| Sunucu | `App/Server/` | FastAPI, UART sahibi, SQLite, PIN'li kontrol, sanal ADXL |
| AI | `App/AI/fazd_v3/`, `App/AI/` | Aktif v3.1 hibrit anomali motoru |
| Arayüz | `Apps/motorscope_app/` | Flutter web + Android |
| Testler | `Tests/` | Firmware sürücüleri, server, E2E, AI ve sanal ADXL testleri |

## AI yaklaşımı

MotorScope'un aktif karar yolu **açıklanabilir bir istatistiksel model + fizik kurallarıdır**;
üretimde derin öğrenme veya sinir ağı ağırlığı kullanılmaz.

- Hız başına medyan/MAD, sağlıklı sürüklenmeden öğrenilmiş σ/τ prior'ı, robust z-skoru.
- 3 tick (1,5 s) kalıcılık; sıcaklık ve sıvı gibi tek yönlü toleranslar.
- Fizik kuralları: aşırı yük, dengesizlik, ani ısınma, besleme düşmesi, sensör/I2C arızası, gevşek montaj.
- 17 tanımlı / 16 aktif özellik; aktif model parametreleri JSON istatistikleridir.
- Model yalnızca sağlıklı referanslardan öğrenilir; arıza etiketi eğitimde kullanılmaz.

Ayrıntılar: [docs/ai.md](docs/ai.md).

## Sonuçlar

| Değerlendirme | Sonuç | Not |
|---|---:|---|
| Sentetik arıza enjeksiyonu | 112/112 | Sentetik enjeksiyon; doğruluk oranı değil |
| Gerçek arıza kayıtları | 6/6 | Overload ve imbalance oturumları |
| Mekanik hedefler | 20/36 | 41 kayıttaki hedef değerlendirmesi |
| Sağlıklı izleme | 6 çiftin 4'ü sıfır alarm | Healthy-09 bilinen enkoder kopması; healthy-03 açıklanamayan akım artışı |
| Veri arşivi | 4.590.081 örnek, 70 boot | Yaklaşık 894 MB; depoya dahil edilmedi |

> Bu sayılar laboratuvar verisi içindir; farklı motor, montaj veya ortamda tekrar kalibrasyon
> gerekir. Sentetik sonuçlar gerçek saha doğruluğu olarak sunulmaz.

## Ekran görüntüleri

| Canlı izleme | Normal davranış referansı | Akım/sıcaklık grafikleri |
|---|---|---|
| ![Canlı izleme](docs/assets/demo-overview.jpg) | ![Referans](docs/assets/demo-references.jpg) | ![Grafikler](docs/assets/demo-charts.jpg) |

Görseller demo videosundan alınmıştır: [GitHub video](https://github.com/user-attachments/assets/c69176d2-84b0-4b4a-ae65-a31e81934766).

## Hızlı başlangıç

### 1. Python ortamı

Python **3.14** ile test edildi.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Sunucu

```bash
# Gerçek kart (/dev/ttyUSB0)
python3 -m App.Server --port 8815

# Kayıtlı oturumla, kart olmadan (App/Data/bench-history.sqlite gerekir)
python3 -m App.Server --replay healthy-10 --port 8815

# Sanal ADXL; motor kilitli
python3 -m App.Server --virtual-adxl --port 8815
```

Web arayüzü: `http://localhost:8815/` · ADXL paneli: `http://localhost:8815/adxl`.

### 3. Flutter web / Android

```bash
cd Apps/motorscope_app
flutter pub get
flutter build web        # FastAPI bu çıktıyı Apps/motorscope_app/build/web altından sunar
flutter build apk --release
```

Tarayıcıda geliştirme: `flutter run -d chrome`.

### 4. Firmware

```bash
python3 App/build_firmware.py
```

Çıktı `Firmware/STM32_Motor_Monitoring.elf` olarak üretilir. Yükleme STM32CubeIDE veya
ST-Link ile yapılır; depodaki betikler otomatik flash yapmaz.

### 5. Testler

```bash
PYTHONPATH=.:Tests/Application python3 -m unittest discover -s Tests/Application -p 'test_*.py'
```

Firmware tarafı C testleri için `Tests/README.md` ve `sh Tests/*/run.sh` komutlarına bakın.

## Depo yapısı

```text
MotorScope/
├── App/
│   ├── Inc/, Src/          STM32 uygulama firmware'i
│   ├── Server/             FastAPI + UART sahibi sunucu
│   ├── PC/                 DeviceClient, gateway, SDK
│   ├── AI/                 Aktif v3.1 hibrit AI kodu ve çalışma ayarları
│   ├── API_V1.*            UART API sözleşmesi
│   └── Evidence/           Gerçek kart kabul raporları
├── Apps/motorscope_app/    Flutter web + Android
├── Components/, Core/      Sürücüler, CubeMX/board dosyaları
├── Drivers/, Middlewares/  STM32 HAL/CMSIS, FreeRTOS, USB
├── Tests/                  Host, firmware, server ve AI testleri
├── tools/                  Başlatma, emülatör, derleme yardımcıları
├── docs/                   Mimari, donanım, AI, veri, kurulum ve sınırlar
├── requirements.txt
├── LICENSE
└── THIRD_PARTY_NOTICES.md
```

## Dokümantasyon

- [docs/architecture.md](docs/architecture.md) — sistem mimarisi ve güvenlik
- [docs/hardware.md](docs/hardware.md) — bağlantılar, sensörler, sınırlar
- [docs/ai.md](docs/ai.md) — aktif AI modeli, özellikler ve sonuçlar
- [docs/data-and-database.md](docs/data-and-database.md) — SQLite şeması, bayraklar, satırlar
- [docs/protocol.md](docs/protocol.md) — UART v1.1, ACK, spool, API
- [docs/setup.md](docs/setup.md) — kurulum, çalıştırma, test
- [docs/limitations.md](docs/limitations.md) — bilinen açıklar ve üretim öncesi işler
- [docs/README.md](docs/README.md) — doküman dizini

## Depoya dahil olmayanlar

- Ölçüm veritabanları (`App/Data/bench-history.sqlite`, canlı DB'ler) — büyük boyut ve cihaz verisi.
- Ham sensör arşivi (4,59 milyon satır) depoda yoktur; etiketli 10 s özellik veri seti (`App/AI/work/faz-c-veri-v1/dataset.jsonl`, 1.936 pencere) testleri tekrarlanabilir kılmak için depodadır.
- PIN dosyaları (`*.pin`) — kontrol erişimi.
- Derleme çıktıları (`Debug/`, `Firmware/`, Flutter `build/`, `.dart_tool/`, APK).
- Deneysel araştırma çıktıları ve eğitilmiş deney modelleri.

Örnek sanal ADXL kalibrasyonu `App/Data/server-virtual-adxl/calibration.json` içinde
küçük bir referans olarak tutulur; farklı donanımda yeniden kalibrasyon gerekir.

## Lisans

MotorScope uygulama kodu ve dokümantasyonu **MIT** lisansıyla yayımlanır. STM32 HAL/CMSIS,
FreeRTOS, USB kütüphanesi ve diğer üçüncü taraf bileşenler kendi lisanslarına tabidir:
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## Geliştirici

**Rıdvan Akyürek** · [YouTube](https://www.youtube.com/@R%C4%B1dvan2101)

Demo: [MotorScope — STM32 Tabanlı Yapay Zekâ Destekli Motor İzleme ve Anomali Tespiti](https://github.com/user-attachments/assets/c69176d2-84b0-4b4a-ae65-a31e81934766)

# Veri ve SQLite

SQLite 3 kullanılır; gömülü ve dosya tabanlı. Docker, PostgreSQL veya ayrı bir veritabanı
sunucusu yoktur. Python standart `sqlite3` modülüyle doğrudan yazılır.

## Tablolar

| Tablo | Görev |
|---|---|
| `installations` | Cihaz-motor-profil eşlemesi |
| `samples` | Ham sensör örnekleri (asıl veri) |
| `streams` | Boot başına SQLite'a yazılan son record numarası |
| `messages` | INFO / HEALTH / RESULT gibi ölçüm dışı mesajlar |

Şema `App/PC/gateway.py` içinde `CREATE TABLE IF NOT EXISTS` ile oluşturulur.

### `samples`

Bir satır = bir sensörden gelen tek örnek.

| Sütun | Anlam |
|---|---|
| `device` | Kart kimliği |
| `boot` | Boot oturumu |
| `record` | Firmware'in artan kayıt numarası |
| `installation` | Kurulum kimliği |
| `sensor` | 1 ADXL, 2 INA226, 3 NTC, 4 BME280, 5 enkoder |
| `flags` | 1 zaman tahmini, 2 GAP, 4 kalibre değil, 8 sanal ADXL |
| `timestamp_us` | Boot'tan itibaren zaman (µs) |
| `sensor_sequence` | Sensörün kendi sıra numarası |
| `status` | 0 geçerli; negatif hata |
| `v0`, `v1`, `v2` | Sensöre özel üç değer |
| `raw` | Ham paket |
| `received_utc_ns` | PC'nin kabul ettiği UTC zamanı (ns) |

Birincil anahtar: `(device, boot, record)`.

**v0/v1/v2 birimleri:**

| Sensör | v0 | v1 | v2 |
|---|---|---|---|
| ADXL345 | X | Y | Z |
| INA226 | µA | mV | mW |
| NTC | m°C | ADC kodu | Ω |
| BME280 | m°C | Pa | m%RH |
| Enkoder | m rpm | pozisyon | — |

### `messages`

| Sütun | Anlam |
|---|---|
| `device`, `boot` | Kaynak kart ve açılış |
| `kind` | 1 COMMAND, 2 STORED, 128 INFO, 129 RESULT, 130 SAMPLE, 131 HEALTH, 132 BATCH, 133 API_RESULT |
| `raw` | Ham mesaj |
| `received_utc_ns` | PC kabul zamanı |

### `streams`

| Sütun | Anlam |
|---|---|
| `device`, `boot` | Kart ve açılış |
| `committed` | Bu boot için güvenle yazılan son record |

### `installations`

| Sütun | Anlam |
|---|---|
| `installation` | Kurulum kimliği |
| `device` | Kart kimliği |
| `motor` | Motor kimliği |
| `profile` | Profil |

## Veri hacmi

Arşivde **4.590.081** örnek, **365.484** mesaj, **70** boot bulunur (yaklaşık 894 MB).
Veritabanları ve PIN dosyaları boyut/gizlilik nedeniyle depoya dahil edilmez.

## Yazma ve güvenilirlik

- Her örnek ayrı transaction ile yazılır; ardından karta `STORED_ACK` gider.
- Kart spool'u ACK gelmeden boşalmaz.
- `streams.committed` son güvenli kaydı tutar.
- `status != 0` olan satırlar geçersizdir; analizde filtrelenir.
- Sınıf etiketleri DB'de yoktur; oturum etiketleri `sessions.json` içindedir.

## Kalibrasyon ve AI parametreleri

- `App/AI/work/faz-d-v3/hybrid_prior.json` — aktif σ/τ prior'ı.
- `App/Data/server-virtual-adxl/calibration.json` — örnek sanal ADXL kalibrasyonu.
- `App/AI/work/virtual-speed/model.json` — sanal hız polinomu.

## Depoda bulunan veri

Etiketli 10 s özellik veri seti `App/AI/work/faz-c-veri-v1/dataset.jsonl` (1.936 pencere, yaklaşık 28 MB) depodadır. Ham 894 MB arşiv ve canlı DB kopyaları depoda yoktur.

# Protokol ve API

Tam tel sözleşmesi: [`App/API_V1.md`](../App/API_V1.md) · makine sözlüğü:
[`App/API_V1.json`](../App/API_V1.json)

## UART v1.1

- Fiziksel katman: 115200, 8N1; harici USB–UART.
- Çerçeveleme: COBS + CRC32.
- Güvenilirlik: ACK, pencere 8, 250 ms tekrar, 32 kayıtlık spool.
- Paketleme: 40 ms'de en fazla 6 kayıt; üst sınır 150 kayıt/saniye.
- `STORED_ACK`: PC örneği SQLite'a yazdıktan sonra karta döner.
- PC tarafı Go-back-N pencere yönetimi kullanır.

### Kayıt türleri

| `kind` | Anlam |
|---:|---|
| 1 | COMMAND |
| 2 | STORED |
| 128 | INFO |
| 129 | RESULT |
| 130 | SAMPLE |
| 131 | HEALTH |
| 132 | BATCH |
| 133 | API_RESULT |

Sensör örneklerinde `status` 0 değilse ölçüm geçersizdir. `flags` bitleri:
1 zaman tahmini, 2 GAP, 4 kalibre değil, 8 sanal ADXL.

## HTTP API

Sunucu FastAPI ile çalışır. Temel uçlar:

| Uç | Görev |
|---|---|
| `GET /api/info` | Mod, senaryolar, sürüm bilgisi |
| `GET /api/live` | Anlık sensör/karar verisi (500 ms) |
| `GET /api/alarms` | Alarm listesi (3 s) |
| `POST /api/login` | PIN ile kontrol token'ı |
| `POST /api/control` | `start`, `speed`, `calibrate` |
| `POST /api/stop` | Normal durdurma |
| `POST /api/estop` | Acil durdurma (PIN gerekmez) |
| `GET /adxl` | Sanal ADXL paneli |

Kontrol token'ı ölü adam mekanizmasıyla ilişkilidir; istemci poll etmeyi bırakırsa motor
güvenli biçimde durdurulur. Durdurma ve acil durdurma PIN istemez.

## Tek sahip kuralı

Kartın UART portu aynı anda yalnızca bir süreç tarafından açılabilir. Sunucu, canlı
araç, replay ve emülatör aynı kartı paylaşamaz.

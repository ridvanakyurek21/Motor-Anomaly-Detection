# PC uygulaması ve UART API v1.1

Bu rehber, masaüstü/backend uygulamasını mevcut STM32 firmware'ine bağlamak içindir.
**Wire sürümü 1, API major/minor 1.1, örnek şeması 1** sabittir.
Bayt düzenleri, tüm sonuç alanları ve uyumluluk kuralları [API_V1.md](../API_V1.md),
sayısal sözlük [API_V1.json](../API_V1.json) içindedir. Yeni uygulamada
`DeviceClient` kullanılması önerilir; protokolü yeniden uygulamak zorunlu değildir.

## Motora özel referans toplama

Motor referans testi ve kayıt rehberi bu sürüme dahil edilmemiştir.
`python3 -m App.PC.motor_reference` yalnız planı gösterir;
`--run` eklenince yaklaşık20 dakikalık fiziksel motor testi başlar.
Başka UART bağlantısını kapatın. Veriler `App/Data/motor-reference/` altında
saklanır; sağlıklı onayı ve model güncellemesi otomatik yapılmaz.

## Kurulum ve bağlantı

Python 3.11+ ve `requirements.txt` içindeki pyserial gerekir. Komutları proje kökünde
çalıştırın; `from App.PC import ...` bu kökten import edilir. UART2 PA2 TX → adaptör RX,
PA3 RX ← adaptör TX, ortak GND; 115200 baud, 8N1. UART seviyeleri STM32 ile uyumlu
olmalıdır. Aynı portu tek süreç açmalıdır. SWV logları ayrı debug kanalındadır.

```sh
python3 -m pip install -r requirements.txt
python3 App/PC/console.py /dev/ttyUSB0
```

Linux'ta port izni yoksa kullanıcıyı `dialout` grubuna ekleyip oturumu yenileyin.
Port adı değişebilir. `python3 -m serial.tools.list_ports` ile bulun.

## Paket mi, tek ölçüm mü?

UART ASCII komut veya JSON taşımaz. Konsoldaki `duty 89` yazısı PC'de ikili komuta
çevrilir. Cihaz ölçümleri tek kayıt veya en fazla **6 kayıtlık batch** halinde yollar.
Her ölçüm kendi kimliğini, zamanını, kalitesini ve üç i32 değerini korur. Paketler
COBS ile çerçevelenir, `0x00` ile ayrılır; CRC32 bozulmayı algılar. Little-endian
başlık; en fazla 256 bayt payload ve 8 bekleyen paket vardır.

Üç ayrı sonuç karıştırılmamalıdır:

1. Link ACK: paket alıcı RAM kuyruğuna alındı.
2. RESULT/API_RESULT: komut yürütüldü veya hata sonucu verildi.
3. STORED_ACK: ölçümler PC'de SQLite'a kalıcı olarak commit edildi.

CRC kimlik doğrulama sağlamaz. UART'a uzaktan erişim açan uygulama yetkilendirmeyi
kendi katmanında uygulamalıdır.

## SDK ile sensör verisi okuma

Aşağıdaki örnek motoru ARM etmez. DB dosyasını yeniden bağlantılarda koruyun.

```python
from App.PC import DeviceClient, CommandError

with DeviceClient(
    "/dev/ttyUSB0",
    "measurements.sqlite",
    installation_id="bench-1",
    motor_id="jgb37-520-1",
    profile_id="default-v1",
) as device:
    caps = device.capabilities()
    print(caps)
    device.request("start")
    boot, record = device.boot, 0
    try:
        while True:
            device.poll(0.05)
            if device.boot != boot:
                boot, record = device.boot, 0
                # Yeniden başlatma: yetenekleri/ayarları yeniden öğrenin.
                device.capabilities()
                device.request("start")
            for sample in device.samples_after(record):
                record = sample["record"]
                if sample["valid"]:
                    print(sample["sensor_name"], sample["values"])
                else:
                    print("sensor error", sample["sensor"], sample["status"])
    except KeyboardInterrupt:
        pass
```

Constructor keşif, STATUS, güvenli STOP ve CAPABILITIES sorgusu yapar. Başka bir
kontrolcünün ARM durumunu devralmaz. Otomatik ARM/CLEAR yoktur. Context kapanışı
STOP ve STOP_ACQ dener; iletişim hatası kapanışta da istisna üretebilir.

`poll()` uygulamanın olay döngüsünde **en geç 100 ms aralıkla** çağrılmalıdır.
Arka plan thread'i yoktur; tek sahip/thread kullanın. Uzun UI işlemi, dosya analizi
veya ağ çağrısını UART döngüsünü durduracak şekilde çalıştırmayın. SDK yalnız kendi
açık ARM isteğinden sonra otomatik heartbeat gönderir. Firmware heartbeat sınırı
500 ms'dir; işletim sistemi zamanlaması gerçek zaman garantisi vermez.

## SDK metotları

| Çağrı | Sonuç / davranış |
|---|---|
| `poll(seconds=0)` | UART, ACK, retransmission, DB ve heartbeat servisi |
| `request(op, arg=0, timeout=3)` | Op adı veya numarası; başarıda sonuç dict, hatada istisna |
| `status()` | Legacy RESULT dict; state, duty, faults, token, device_ms |
| `capabilities()` | Çözümlenmiş yetenek dict'i; resetten sonra yeniden sorgulayın |
| `configuration()` | API sonuç dict'i içinde `configuration` |
| `configure(key, value)` | Anahtar adı/numarası ve integer değer; API sonuç dict'i |
| `diagnostics(sensor=0)` | Çözümlenmiş sistem/sensör tanı dict'i |
| `sensor_descriptor(sensor)` | ID 1..5 için birim, bölen, hız ve bayraklar |
| `extended_status()` | Çözümlenmiş geniş durum dict'i |
| `samples_after(record=0, limit=512)` | Mevcut boot için commit edilmiş örnek listesi; limit 1..1024 |
| `close()` | STOP/STOP_ACQ denemesi, DB ve port kapatma |

`CommandError.reply` hata sonucunu taşır. `TimeoutError` komutun çalışmadığını
kanıtlamaz: önce STATUS ile gerçek durumu uzlaştırın; körlemesine hareketi tekrarlamayın.
`ConnectionError` işlem sırasında reset görüldüğünü, `ValueError` geçersiz veya
ilan edilmemiş argümanı, `RuntimeError` SDK önkoşulunun sağlanmadığını gösterebilir.
Her komut istek ID'si ile sonuçla eşleşir. Tekrar gönderilen paket ile yeni
uygulama isteği farklıdır; SDK dışından ID/token üretmeyin.

## Komutlar ve motor kontrolü

| Op | Ad | Argüman ve etki |
|---:|---|---|
| 1 | `status` | 0; durum |
| 2 | `arm` | 0; DISARMED → ARMED, PWM başlatmaz |
| 3 | `duty` | −10000..10000; yüzde ×100; örn. 89% = 8900 |
| 4 | `stop` | 0; sıfır PWM, token silinir, fault kilidi korunur |
| 5 | `disarm` | 0; mevcut sürümde STOP ile aynı coast/disarm |
| 6 | `estop` | 0; motor durur, ESTOP fault kilitlenir |
| 7 | `clear` | 0; fault temizleme; motor DISARMED kalır |
| 8 | `heartbeat` | 0; geçerli ARM tokenı gerekir; SDK otomatik servis eder |
| 9 | `start` | 0; sensör toplama; motor çalıştırmaz |
| 10 | `stopacq` | 0; yeni ölçüm durur, eski kuyruk boşalabilir |
| 11 | `caps` | 0; yetenekler |
| 12 | `config` | 0; RAM ayarları |
| 13 | `set` | SDK'da `configure(key, value)` kullanın |
| 14 | `diag` | 0 sistem, 1..5 sensör |
| 15 | `sensor` | 1..5 descriptor |
| 16 | `defaults` | 0; RAM ayarlarını varsayılana döndürür |
| 17 | `statusx` | 0; geniş durum |

Konsolda `duty 89` yazılır; SDK'da **`request("duty", 8900)`** kullanılır.
DUTY bir PWM yüzdesidir; hedef RPM değildir. Ara değerler sabit 20 ile sınırlı
değildir. Pozitif/negatif işaret iki yönü seçer; encoder işareti mekanik bağlantıya
bağlıdır. Yön değiştirmede WAIT alınırsa çıkış sıfırlanır ve yeni istek gerekebilir.

Hareket örneği yalnız motor ve mekanik düzenek hazırken çalıştırılır:

```python
import time
from App.PC import DeviceClient

with DeviceClient("/dev/ttyUSB0", "measurements.sqlite", "bench-1",
                  "jgb37-520-1", "default-v1") as device:
    if device.status()["faults"]:
        raise RuntimeError("Önce fault nedenini inceleyin")
    device.request("arm")
    try:
        device.request("duty", 2000)  # +20%; ARM + DUTY ayrı işlemlerdir.
        until = time.monotonic() + 1
        while time.monotonic() < until:
            device.poll(0.05)
    finally:
        device.request("stop")
```

STOP/ESTOP/heartbeat sonrası eski token ile hareket edilmez. CLEAR bir kullanıcı
kararı olmalı; otomatik arıza silip yeniden çalıştırma yapılmamalıdır. ESTOP UART
üzerinden yazılım komutudur; bağımsız fiziksel acil durdurma yerine geçmez.

## Ayarlar

Ayarlar yalnız **motor DISARMED, acquisition kapalı, sensörler idle ve kuyruklar
boşken** uygulanır. STOP → STOP_ACQ → STATUSX/diagnostics ile boşalmayı bekle → SET.
BUSY sonucunda aynı ID'yi sonsuz tekrar etmek yerine yeni uygulama isteğiyle sınırlı
tekrar yapın. İlan edilen değerler dışında tahmin yürütmeyin.

| Anahtar | Varsayılan | İzin verilen değer |
|---|---:|---|
| sensor_mask | 31 | 1..31, bit(sensor_id−1) |
| adxl_hz | 100 | 25, 50, 100 |
| ina_hz | 10 | 1, 2, 5, 10 |
| ntc_hz | 5 | 1, 2, 5 |
| bme_hz | 1 | 1 |
| encoder_hz | 20 | 5, 10, 20 |
| encoder_cpr | 3960 | 1..1000000, x4 count/çıkış turu |
| ntc_beta_k | 3950 | 2000..6000 K |
| ntc_r0_ohm | 10000 | 100..1000000 Ω, 25°C |
| ntc_series_ohm | 10000 | 100..1000000 Ω |
| ina_shunt_uohm | 100000 | 1000..1000000 µΩ; R100=100000 |
| ina_max_ma | 800 | 1..10000; shunt_uohm × max_ma ≤ 80000000 |

`device.configure("adxl_hz", 50)` örnek çağrıdır. Ayarlar RAM'dedir; resetle
varsayılana döner. Başarısız işlem ayarları değiştirmez, değişmeyen değer revision'ı
artırmaz. INA ölçüm aralığı ayarı bağımsız donanım akım sınırlayıcısı değildir.

## Ölçüm alanları, kalite ve birimler

Her `samples_after()` öğesi `boot`, `record`, `sensor`, `sensor_name`,
`timestamp_us`, `sequence`, `status`, `flags`, `valid`, `values`, `raw_values`,
`time_estimated`, `gap`, `uncalibrated_or_range_warning` içerir.

| ID | Sensör | SDK `values` alanları |
|---:|---|---|
| 1 | ADXL345 | x_raw, y_raw, z_raw; ham sayım, g değil |
| 2 | INA226 | current_a [A], voltage_v [V], power_w [W] |
| 3 | NTC | temperature_c [°C], adc_code, resistance_ohm [Ω] |
| 4 | BME280 | temperature_c [°C], pressure_pa [Pa], humidity_percent [%RH] |
| 5 | ENCODER | rpm [RPM], position_counts [işaretli 64 bit count] |

`status != 0` olduğunda `valid=False`, `values=None`; ham tamsayılar teşhis için
korunur. Sıfır değer hatayla karıştırılmaz. flags bit0 zaman tahmini, bit1 boşluk,
bit2 kalibrasyon/aralık uyarısıdır. `timestamp_us` cihaz uptime'ıdır, UTC değildir;
çözünürlük 1000 µs'dir. PC alım zamanı ayrıca DB'de saklanır. Encoder pozisyonunun
iki i32 parçası SDK'da işaretli i64 olarak birleştirilir.

Kayıt anahtarı `(device_uid, boot, record)`; sensör sequence ayrı sayaçtır.
`(boot, last_record)` cursor'ını saklayın; resetle record cursor'ını sıfırlayın.
DB'den gelen örnek geçmiş olabilir: tazelik için cihaz zamanı, boot, sequence,
gap ve hata kodlarını birlikte inceleyin. Tek son değer sensörün çalıştığını kanıtlamaz.

## Kalıcı kayıt ve yeniden bağlantı

DB dosyasının bulunduğu dizin önceden mevcut olmalıdır. Installation/motor/profile
kimlikleri aynı cihaz için sabit tutulur; mevcut eşleme sessizce değiştirilemez.
SQLite WAL ve FULL synchronous kullanılır. Cihaz yalnız kesintisiz commit edilmiş
record sınırına kadar STORED_ACK alır; aradaki kayıp kayıtlar atlanarak onaylanmaz.
DB commit hatasında başarılı kayıt onayı gönderilmez.

Yeniden bağlanırken aynı DB'yi kullanın. Yeni boş DB ile aynı boot'un ortasından
başlamak önceki record'lar yoksa spool'u tıkayabilir. Test araçları eski geçmişi
`../Data/bench-history.sqlite` üzerinden birleştirir; normal SDK DB'sini otomatik
birleştirmez. Gerçek uygulamanın DB yedekleme/retention politikası bu sürekliliği
korumalıdır. STM32 spool'u RAM'dir; enerji kaybında kalıcılık vaadi yoktur.

## Sonuç ve sürüm yönetimi

Durumlar: 0 DISARMED, 1 ARMED, 2 RUNNING, 3 FAULTED. Sonuçlar:
0 OK, 1 BAD_COMMAND, 2 STALE, 3 DENIED, 4 NOT_ARMED, 5 DRIVER_ERROR,
6 WAIT, 7 REPLAY, 8 BUSY. Fault bitleri ve tüm ikili alanlar ana sözleşmededir.

Önce CAPABILITIES, sonra command_mask/feature/sensor descriptor kontrolü yapılır.
Bilinmeyen major sürümde hareket açılmaz. Minor eklemeler mevcut alanları yeniden
anlamlandırmaz. Reset sonrası yetenek ve ayarları yeniden okuyun; eski ARM tokenını
ve bekleyen komut sonucunu geçerli saymayın.

## Araçlar ve kabul

| Dosya | Kullanım |
|---|---|
| `console.py` | Etkileşimli komutlar; `hb on/off` ve `quit` PC yerel işlemleridir |
| `probe.py` | Kimlik keşfi |
| `gateway.py` | UART→SQLite servisi |
| `hardware_test.py` | Sensör/heartbeat/motor profilleri |
| `motor_reference.py` | Etiketli, çok aşamalı motor referans/veri toplama oturumu |
| `api_acceptance.py` | API sözleşmesi ve kart kabulü |
| `qualification.py` | Yazılım, uzun akış ve rehberli fiziksel doğrulama |

[Tests/README.md](../../Tests/README.md) yazılım kontrollerini,
[RUN_TR.md](../RUN_TR.md) gerçek kart komutlarını açıklar. Normal kabul çalışması
motor testi istemedikçe hareket başlatmaz. `--final-3min` motoru hareket ettirir ve
RAM ayarlarını varsayılana hazırlayabilir. Başarı yalnız raporlanan koşullar için
geçerlidir; fiziksel kalibrasyon ve açık I2C konusu [Evidence](../Evidence/README.md).

## Motor koşul/veri toplama oturumu

`motor_reference.py` firmware'i değiştirmez ve varsayılan olarak **yalnızca plan**
gösterir. PWM seviyelerinde yükselen/azalan sıralı ölçüm, tekrarlı doğrulama,
yeniden başlatma, ısınma ve soğuma aşamaları içerir. Bekletme süreleri ayarlanabilir;
her birinin 15–3600 saniye olması gerekir. Varsayılan PWM üst sınırı %70'tir.

Önce hareket etmeden planı inceleyin:

```sh
python3 App/PC/motor_reference.py \
  --max-pwm 70 --hold-seconds 60 --warm-seconds 180 --cooling-seconds 120 \
  --load-label "sabit-yuksuz-duzenek" \
  --mounting-label "tezgah-A" --environment-label "oda-22C"
```

Gerçek kartta çalıştırma yalnız motorun etiket değerleri, besleme, sürücü,
mekanik sabitleme, kablo ve fiziksel acil durdurma kontrol edildikten sonra
operatör gözetiminde yapılmalıdır. Akım/sıcaklık/PWM kesme değerlerini motorun ve
donanımın izin verilen sınırlarının altına ayarlayın; yazılım sınırları sertifikalı
koruma veya fiziksel acil durdurma değildir. Motoru kilitleyerek, kablo/sensör
hatası oluşturarak veya tehlikeli yük bindirerek arıza verisi üretmeyin.

```sh
python3 App/PC/motor_reference.py --run --port /dev/ttyUSB0 \
  --max-pwm 70 --max-current-a 0.5 --max-temp-c 40 \
  --load-label "sabit-yuksuz-duzenek" \
  --mounting-label "tezgah-A" --environment-label "oda-22C"
```

Yük/montaj koşulunu değiştirecekseniz her koşulu ayrı oturumda toplayıp etiketi
değiştirin; bu araç mekanik yükü otomatik değiştirmez. BME280/NTC çevresel ve motor
sıcaklıklarını ölçer. Aynı UART'ı kullanan konsolu kapatın ve test sırasında motorun
başında kalın. Reset, sensör/veri tazeliği, akım veya sıcaklık sınırı görülürse
oturum durur; otomatik fault temizleme veya tekrar başlatma yapılmaz.

Her oturum `App/Validation/motor-reference-*` altında saklanır: `session.sqlite`
ham kayıtları, `samples.csv` ölçüm değerleriyle beraber sensör/kalite bayrakları,
PWM, faz, yük, montaj ve ortam etiketlerini; `events.jsonl` komut/geçiş zamanlarını;
`session.json`, `plan.json`, `summary.json`, `REPORT_TR.md`, `review.json` ve
`SHA256.json` ise oturum bilgisi, özet, insan incelemesi ve dosya hash'lerini içerir.
`review.json` varsayılan olarak onaysızdır. Ölçümlerin kaydedilmesi motorun sağlıklı
olduğunu kanıtlamaz; anomali/arıza etiketi veya model eğitimi için operatör incelemesi
gerekir. Var olan oturumu tekrar özetlemek için:

```sh
python3 App/PC/motor_reference.py --summarize App/Validation/motor-reference-...Z
```

# STM32 Motor Monitoring API v1.1 — kabul edilmiş UART sözleşmesi

Durum: UART komut/paket sözleşmesi **v1.1** gerçek kart kabulünden geçti.
Firmware hâlen **1.0.0-rc1**: önceki reset/I2C hatasının kök nedeni ve otomatik
kurtarma davranışı ayrıca incelenecek. Kabul, bütün donanımın kusursuz olduğu
veya tüm fiziksel kalibrasyonların yapıldığı anlamına gelmez.

Kanıt: `Evidence/api-v1-acceptance.json`.
Karar: `Evidence/API_ACCEPTANCE_TR.md`.
Makine tarafından okunabilir sözlük: `API_V1.json`.
Mevcut komut, alan, birim ve anlamlar uygulama entegrasyonu için sabittir;
geride uyumlu eklemeler ve dahili firmware düzeltmeleri mümkündür.

## Uyumluluk kuralları

- Komutlar 1–10, RESULT/INFO/HEALTH/SAMPLE/BATCH boyutları, birimleri ve anlamları
  korunur. Eski konsol yeni firmware ile çalışabilir.
- Wire sürümü 1'dir. Yeni sorgular ayrı kind=133 yanıtı kullanır; bu yanıt yalnız
  ilgili yeni komut gönderildiğinde üretilir. Eski firmware yeni komutları
  desteklemeyebilir: timeout, destek bulunduğu anlamına gelmez.
- Uygulama önce CAPABILITIES okur; major=1, gerekli command/feature bitleri ve
  sensör tanımlarını kontrol eder. API minor artışı ekleme içindir. Mevcut alan,
  komut numarası, birim veya anlam başka amaç için kullanılmaz.
- Yeni yanıtlardaki ilk tanımlı kelimeler sabittir. Minor sürümle sona kelime
  eklenebilir; istemci bilmediği son kelimeleri saklayıp atlar. En çok 48 kelime.
- API major değişikliği yeni uygulama desteği veya eski sürüm uyumluluk katmanı
  gerektirir. Desteklenmeyen komuta BAD_COMMAND verilir; hatalı CRC/COBS, bozuk
  başlık veya yanlış uzunluk sessiz reddedilebilir.

## Taşıma

UART2 PA2/PA3, 115200 baud, 8N1, ortak GND. RX circular DMA; TX DMA. Tek PC
bağlantı sahibi olmalıdır. Binary format little-endian; C struct doğrudan
gönderilmez. JSON/metin UART protokolü değildir.

Wire: `00 | COBS(raw) | 00`. Raw:

| Offset | Tür | Alan |
|---:|---|---|
| 0 | u8 | Wire sürümü = 1 |
| 1 | u8 | DATA=1, ACK=2, DISCOVERY=3 |
| 2 | u32 | Oturum kimliği |
| 6 | u32 | Paket sırası; DATA 1..0xfffffffe, discovery 0 |
| 10 | u16 | Payload uzunluğu, 0..256 |
| 12 | byte[n] | Uygulama payload'u |
| 12+n | u32 | Önceki raw baytlarının CRC32/ISO-HDLC değeri |

CRC polinomu ters gösterim 0xedb88320, başlangıç 0xffffffff, sonuç terslenir.
En çok sekiz bekleyen protokol paketi bulunur. Link ACK, alıcı kuyruğuna kabulü
bildirir; komut yürütme veya kalıcı veri kaydı onayı değildir. Retransmission
ve duplicate ayıklama vardır; CRC kimlik doğrulama/şifreleme sağlamaz.

STM32 DISCOVERY INFO'yu yaklaşık saniyede bir yayınlar. UID üç u32'nin sırayla
sekizer hex hane yazılmasıdır. PC oturumu `boot XOR 0xa5a5a5a5` olur. INFO son
üç kelimesindeki next-rx, next-tx ve son command-id yeniden bağlantı içindir;
eski açılışa ait ARM tokenı yeni açılışta kullanılamaz.

## Komut ve sonuç

Her komut 24 bayttır:

| Offset | Tür | Anlam |
|---:|---|---|
| 0..3 | u8[4] | Uygulama sürümü 1, kind=1, opcode, reserved=0 |
| 4 | u32 | Beklenen boot |
| 8 | u32 | Sıfır olmayan istek ID |
| 12 | u32 | Cihaz ms saatine göre deadline |
| 16 | i32 | Argüman; SET_CONFIG için u32 bit düzeni |
| 20 | u32 | ARM tokenı |

SDK deadline'ı tahmini cihaz zamanından 1000 ms ileri koyar. Motoru
etkinleştirebilen komutlarda deadline kalan süresi 1..2000 ms olmalıdır.
STATUS ve durdurma komutları bu deadline kuralından muaftır; doğru boot yine
gereklidir. Deadline modüler u32 saatle karşılaştırılır. STOP/DISARM/ESTOP,
eski istek ID ile de durdurabilmelidir. Diğer eski istekler REPLAY; yalnız son
komutun aynı ID ve aynı içerikle tekrarı önceki sonucu döndürür. Yeni işlem için
yeni ID gerekir. BUSY yanıtını aynı ID ile yeniden denemeyin.

Legacy RESULT 32 bayttır: ilk dört bayt `1,129,opcode,result_code`; sonra
`boot:u32, request:u32, state:u32, duty:i32, faults:u32, token:u32, device_ms:u32`.
Yeni op 11–17 aynı ilk 32 baytı kind=133 ile kullanır; devamında
`selector:u32, word_count:u32, words:u32[word_count]` vardır. Hata yanıtında
word_count=0. Sonuç ID ile eşleştirilir. Legacy sonuç boyutu değişmez.

| Kod | Ad | Anlam |
|---:|---|---|
| 0 | OK | Komut işlendi; fiziksel sonuç ayrıca ölçülür |
| 1 | BAD_COMMAND | Desteklenmeyen işlem/argüman |
| 2 | STALE | Eski oturum, süre veya iptal edilmiş kuyruk dönemi |
| 3 | DENIED | Mevcut durumda izin yok veya ARM tokenı yanlış |
| 4 | NOT_ARMED | DUTY için ARM/RUNNING durumu yok |
| 5 | DRIVER_ERROR | İşlem sürücü/uygulama katmanında başarısız |
| 6 | WAIT | Yön değişimi beklemesi; sıfır PWM, yeni istekle tekrar gerekebilir |
| 7 | REPLAY | Eski ID veya aynı ID ile farklı içerik |
| 8 | BUSY | Kuyruk/ayar değiştirme koşulları henüz hazır değil |

State: DISARMED=0, ARMED=1, RUNNING=2, FAULTED=3.
Fault bitleri: ESTOP=1, LINK/heartbeat=2, MOTOR_DRIVER=4, TASK=8.
Komut sonucu yürütme anının görüntüsüdür; tekrar edilen cached yanıt canlı
durum değildir. Güncel durum için STATUS/STATUS_EXT sorgulanır. Timeout,
komutun hiç yürütülmediğinin kanıtı değildir; STATUS ile uzlaştırılır.

## Komut tablosu

| Op | Konsol | Argüman ve davranış |
|---:|---|---|
| 1 | status | 0; durum sorgusu |
| 2 | arm | 0; yalnız DISARMED, motor hazır; PWM başlatmaz |
| 3 | duty P | -10000..10000; yüzde*100, geçerli ARM tokenı gerekir |
| 4 | stop | 0; PWM=0, token=0, disarm; latched fault'u temizlemez |
| 5 | disarm | 0; mevcut sürümde STOP ile aynı coast/disarm davranışı |
| 6 | estop | 0; PWM=0, token=0, latched ESTOP |
| 7 | clear | 0; sürücü kabul ederse fault temizlenir, motor disarmed kalır |
| 8 | heartbeat | 0 ve ARM tokenı; ARM/RUNNING'de 500 ms kesinti fault |
| 9 | start | 0; sensör veri toplama açık; motor başlatmaz |
| 10 | stopacq | 0; yeni okuma durur; önceden kuyruklanmış kayıtlar boşalabilir |
| 11 | caps | 0; sürüm, özellik ve komut yetenekleri |
| 12 | config | 0; etkin oturumluk ayarlar |
| 13 | set KEY VALUE | `(key<<24) | unsigned_value24`; aşağıdaki koşullar geçerli |
| 14 | diag [ID] | 0 sistem, 1..5 sensör sayaçları |
| 15 | sensor ID | 1..5; birim, ölçek ve desteklenen hızlar |
| 16 | defaults | 0; oturumluk ayarları varsayılana döndürür |
| 17 | statusx | 0; acquisition/config bilgileri dahil geniş durum |

`hb on/off`, `help`, `quit` yerel konsol işlemleridir; ayrı STM32 opcode'u
değildir. Duty yüzde PWM'dir; RPM hedefi değildir. Duty=0 ARMED kalır, STOP
tokenı kaldırır. STOP donanımsal enerji kesme/acil durdurma rölesi değildir.
Yön değişiminde sürücünün bekleme yanıtı uygulama tarafından ele alınır.

## Yeni yanıtların kelime sırası

CAPABILITIES (16 kelime): api_major=1, api_minor=1, schema=1,
firmware_version=0x00010000, firmware_rc=1, features=0x1f,
command_mask=0x3fffe, sensor_mask=31, max_payload=256, batch_count=6,
heartbeat_ms=500, pwm_hz=20000, config_keys=12, persistent_settings=0,
time_quantum_us=1000, sensor_trip_policy=0. Command mask'ta bit N opcode N'dir.
Features bit 0 capabilities, bit 1 config, bit 2 diagnostics, bit 3 sensor
descriptor, bit 4 extended status. Firmware numarası tek başına flash içeriği
kanıtı değildir; yüklenen ELF ayrıca karşılaştırılır.

CONFIG/SET/DEFAULTS (26 kelime): revision, persistent=0 ve artan anahtar sırasıyla
12 adet `(key,value)` çifti. Başlangıç revision=1; etkili değişiklikte bir artar,
aynı değer yazılırsa artmaz. Başarılı SET selector=0 ve tam ayar görüntüsü
döndürür. Revision taşacaksa BUSY; otomatik sıfırlanmaz.

SENSOR_DESCRIPTOR (17 kelime): sensor_id, wire_value_count=3, current_rate_hz,
rate_option_count, rate_option[4], unit_code[3], divisor[3], time_quantum_us,
baseline_flags, enabled. Kullanılmayan hız yerleri sıfırdır. ID'ler:
ADXL345=1, INA226=2, NTC=3, BME280=4, ENCODER=5.

Unit code: raw_count=1, A=2, V=3, W=4, degC=5, ADC_code=6, ohm=7, Pa=8,
percent_RH=9, RPM=10, position_i64_low=11, position_i64_high=12.
Fiziksel değer = wire integer / divisor. Encoder low/high birlikte signed64'tür.

STATUS_EXT (10 kelime): device_ms, state, duty(i32 bitleri), faults, acquiring,
token, config_revision, sensor_mask, motor_ready, heartbeat_age_ms.
Heartbeat uygulanmayan durumda age=0xffffffff. `motor_ready`, PWM sürücüsünün
başlatıldığını gösterir; motor beslemesi, kablolama veya hareket kanıtı değildir.

DIAGNOSTICS selector=0 (16 kelime): reset_flags, fast_pauses, slow_pauses,
rejected, retransmits, invalid_frames, rx_overflows, io_errors, spool_count,
committed_record, protocol_tx_pending, outstanding_commands, rx_backpressure,
minimum_stack_words, sensor_idle_mask, queued_samples. Reset flags STM32 RCC_CSR
bitleridir. minimum_stack_words beş görevde şimdiye kadarki en düşük boş stack
kelime sayısıdır. Idle mask bit0 fast, bit1 slow task boşta demektir.

DIAGNOSTICS selector=1..5 (8 kelime): sensor_id, emitted_samples, error_samples,
last_status(i32), last_sample_ms, init_status(i32), enabled, has_sample.
has_sample=0 iken last_status=0 sağlık kanıtı değildir. Bu sayaçlar boot boyunca
tutulur; sensor sample/error sayaçları 0xffffffff'de doyar, sıfırlanmaz.
Geçmiş hata sayısı sıfır değilken son durum başarılı olabilir.

## Oturumluk yapılandırma

SET/DEFAULTS yalnız DISARMED, acquisition kapalı ve eski ölçüm kuyrukları ile
storage-ACK tamponu boşken uygulanır. Hazır değilse DENIED veya BUSY; motor
çalışırken ayar değişmez. İstemci önce STOP, STOP_ACQ, boşalmasını bekleme ve
yeni ID ile SET sırasını kullanır. Reddedilen güncelleme önceki değerleri ve
revision'ı değiştirmez. Değişiklikler tek anahtar için atomiktir; çoklu anahtar
işlemi atomik değildir. INA shunt değiştirirken önce düşük max_ma, sonra shunt,
sonra yeni max_ma sırası gerekebilir.

| Key | Ad | Varsayılan | Kabul edilen |
|---:|---|---:|---|
| 1 | sensor_mask | 31 | 1..31; bit(sensor_id-1) |
| 2 | adxl_hz | 100 | 25, 50, 100 |
| 3 | ina_hz | 10 | 1, 2, 5, 10 |
| 4 | ntc_hz | 5 | 1, 2, 5 |
| 5 | bme_hz | 1 | 1 |
| 6 | encoder_hz | 20 | 5, 10, 20 |
| 7 | encoder_cpr | 3960 | 1..1000000 x4 count / çıkış mili turu |
| 8 | ntc_beta_k | 3950 | 2000..6000 K |
| 9 | ntc_r0_ohm | 10000 | 100..1000000 ohm, 25 C'deki R0 |
| 10 | ntc_series_ohm | 10000 | 100..1000000 ohm |
| 11 | ina_shunt_uohm | 100000 | 1000..1000000 microohm; R100=100000 |
| 12 | ina_max_ma | 800 | 1..10000 mA; shunt_uohm*max_ma <=80000000 |

Hızlar hedef yayın hızlarıdır; scheduler/I2C nedeniyle kesin periyot garantisi
yoktur. ADXL fiziksel örneklemesi 100 Hz kalır; 25/50 Hz seçiminde decimation
uygulanır, anti-alias filtresi eklenmez. Daha düşük yayın hızını yüksek frekans
vibrasyon analizi için kullanmayın. Disabled ADXL FIFO taşmasını önlemek için
arka planda boşaltılabilir. Encoder takip servisi 20 ms'de bir çalışır; yayın
hızı düşse bile konum takibi sürer. CPR değişimi position_counts'u sıfırlamaz;
RPM ölçeğini değiştirir. NTC devresi low-side, aynı VDDA/bölücü beslemesi
varsayımı ve sabit 25 C referansı bu kart profilinin parçasıdır.

INA ayarı kabulü, doğrulanmış parametrelerin saklandığını gösterir; acquisition
yeniden başladığında sensör bu ayarla yeniden başlatılır. I2C donanım doğrulaması
sonraki geçerli örnek/status ve diagnostics ile görülür; SET OK donanım testi
anlamına gelmez. Max_ma bir ölçüm ölçeği/beklenen aralıktır; akım kesici değildir.

Ayarlar flash'a yazılmaz; reset/güç kesintisinde tümü varsayılana döner.
Uygulama motor profiline ait ayarları PC'de saklar, her yeni boot sonrası okur,
gerekirse güvenli durma koşullarında uygular. Kalibrasyon parametresi yazmak
fiziksel kalibrasyon sertifikası değildir; NTC/encoder UNCALIBRATED bayrağı
korunur. Kalıcı flash ayarı/firmware güncellemesi bu sürümde desteklenmez.

## Ölçümler ve kayıt dayanıklılığı

SAMPLE 40 bayt: `version:u8=1,kind:u8=130,sensor:u8,flags:u8,boot:u32,
record:u32,timestamp_us:u64,sensor_sequence:u32,status:i32,v0:i32,v1:i32,v2:i32`.

| Sensör | v0 | v1 | v2 |
|---|---|---|---|
| ADXL345 | Ham X | Ham Y | Ham Z |
| INA226 | microampere | millivolt | milliwatt, unsigned donanım güç büyüklüğü |
| NTC | milli-Celsius | ADC kodu | ohm |
| BME280 | milli-Celsius | Pa | milli-yüzde bağıl nem |
| Encoder | milli-RPM, işaretli | Position signed64 alt32 | Position signed64 üst32 |

status != 0 ise değerler geçersizdir; sıfırları gerçek ölçüm saymayın. Negatif
durum kodları sensörün kendi sürücü sözlüğündedir; tüm sensörler için tek
negatif-kod anlamı yoktur. Flags: 1 TIME_ESTIMATED; 2 GAP; 4 UNCALIBRATED veya
INA226 için range/warning. Bilinmeyen bayrak bitleri korunur. İlk acquisition
örneklerinde GAP beklenebilir. NTC/encoder 4 bayrağı parametre doğruluğu henüz
fiziksel olarak kanıtlanmadığını anlatır.

Timestamp açılıştan itibaren u64 mikro­saniye birimindedir; kaynağı ms HAL tick
olduğu için çözünürlük 1000 us'tur. ADXL FIFO zamanı geriye tahmin edilir;
kanallar eşzamanlı örneklenmiş kabul edilmez. U32 ms saat ve sensör sıra sayacı
modüler taşabilir; bağlantı/komut sayaçları tükenirse yeni oturum gerekir.

BATCH: `1,132,count:u8,reserved=0,boot:u32` + 1..6 SAMPLE; maksimum 248 bayt.
Yaklaşık 40 ms'de bir, mevcut kayıtlarla gönderilir; her sensörden bir örnek
garantisi yoktur. Varsayılan toplam hedef 136 sample/s'dir. 115200 baud 8N1
teorik 11520 byte/s taşır; örnek başına 40 bayt ve çerçeve yükü bu kapasiteyi
tüketir. Daha yüksek hızlar destek bildirimi olmadan varsayılmaz.

STORED payload'u 12 bayt: `1,2,0,0,boot:u32,contiguous_record:u32`.
SQLite transaction commit başarıyla bittikten sonra gönderilir. Kayıt kimliği
`UID+boot+record`'dur; tekrar kayıt aynı içerikteyse idempotenttir, farklı
içerikteyse collision hatasıdır. Yalnız kesintisiz kayıt aralığı ACK edilir.
STM32'de en çok 32 storage-ACK bekleyen kayıt, ayrıca sınırlı görev kuyrukları
vardır. RAM tutulur; reset/güç kesilmesi bekleyen veriyi kaybettirebilir.
Uzun bağlantı kesintisinde kuyruklar dolar, acquisition bekler ve GAP/pauses
oluşabilir. Sınırsız veya güç kesilmesine dayanıklı kayıt garantisi yoktur.

INFO 76 ve HEALTH 52 baytlık eski yerleşimler korunur. INFO offset24'teki
legacy application-profile=2 API major değildir. INFO hız alanları etkin
ayarları bildirir; gerçek yetenekler CAPABILITIES/DESCRIPTOR ile sorgulanır.
HEALTH saniyelik telemetri olup canlı sample yerine geçmez.

Her ikisinin ilk dört baytı `1,kind,0,0`; offset4 boot'tur. INFO devamındaki u32
alanlar: offset8/12/16 UIDw0/w1/w2, 20 device_ms, 24 legacy_profile=2,
28 motor_ready, 32/36/40/44/48 ADXL/INA/NTC/BME/encoder hedef Hz,
52 spool_capacity=32, 56 sample_bytes=40, 60 heartbeat_ms=500,
64 next incoming DATA sequence, 68 oldest unacknowledged outgoing DATA sequence
(yoksa next outgoing), 72 last application request ID.

HEALTH devamındaki u32 alanlar: offset8 device_ms, 12 spool_count,
16 committed_record, 20 fast_pauses, 24 slow_pauses, 28 rejected,
32 retransmits, 36 invalid_frames, 40 state, 44 faults, 48 duty(i32 bitleri).
Discovery, reliable DATA sırasını tüketmez ve kendi başına oturum sahipliğini
veya bir komutun yürütüldüğünü kanıtlamaz.

Sensör durum kodlarının sabit sözlüğü `API_V1.json` içindeki
`sensor_status_codes` alanındadır. Örneğin -5, INA/ADXL/BME için I2C hatası,
NTC için short circuit, encoder için overflow anlamındadır. Bilinmeyen negatif
kod yine geçersiz ölçüm olarak ele alınır; başarıya dönüştürülmez.

## Güvenlik kapsamı ve uygulama bağlantısı

Boot'ta motor disarmed; ARM+DUTY olmadan hareket başlatılmaz. PC SDK ARMED veya
RUNNING'de 100 ms aralıkla heartbeat gönderir; uygulama en az her 100 ms'de
`poll()` çağırmalıdır. Arka plan thread yoktur. PC süreci durursa firmware'deki
500 ms watchdog motoru fault'a geçirir. CLEAR otomatik ARM yapmaz.

Bu firmware sürümünde sensör-akım/sıcaklık/stall eşiklerine bağlı bağımsız
otomatik koruma politikası YOKTUR (capability sensor_trip_policy=0).
`hardware_test.py`'nin sensör hatasında ESTOP göndermesi PC test korumasıdır.
Motor sürücü hata dönüşü, task-health ve heartbeat korumaları ayrı işler.
Sensör hata kodu yayınlamak tek başına motoru durdurmak değildir. Bu API
donanımsal akım sınırlayıcı, güvenlik PLC'si veya acil enerji kesme devresi yerine
kullanılmaz. Ağ üzerinden kontrol için kimlik doğrulama/yetkilendirme gateway
servisinde ayrıca tasarlanır; UART CRC/token saldırganı engellemez.

Uygulama için `PC/device_client.py` tek bağlantı sahibidir. Bağlanırken STATUS,
STOP ve CAPABILITIES sorgular; önceki istemcinin ARM yetkisini devralmaz.
Heartbeat yalnız bu istemcinin açıkça yaptığı ARM sonrasında gönderilir.
Asenkron uygulama
kendi döngüsünden poll yapar veya SDK'yı ayrı bir işçi süreçte çalıştırır;
SQLite/serial nesnelerini rastgele thread'lerde paylaşmaz. Örnekler mevcut
SQLite `samples` tablosundadır; uygulama ayrı read-only bağlantıdan okuyabilir.
SDK'nın `samples_after(record, limit=512)` metodu bu boot'taki commit edilmiş
ölçümleri artan kayıt numarasıyla, anlamlı birimler ve alan adlarıyla döndürür.
Uygulama `(boot,last_record)` cursor'u tutar; yeni boot'ta cursor'u sıfırlar.
status!=0 ise `values=None`; ham değerler yalnız tanılama için ayrıca kalır.
İşaretli encoder konumu low/high'dan signed64 olarak birleştirilir. Bu metot
en son kayıtlı veriyi sunar; acquisition durmuşken eski veriyi taze ilan etmez.

```python
from App.PC import DeviceClient

with DeviceClient('/dev/ttyUSB0', 'device.sqlite', 'installation-1', 'motor-1', 'profile-v1') as device:
    print(device.capabilities())
    print(device.configuration())
    print(device.sensor_descriptor(2))
    print(device.diagnostics())
    # Bu örnek motoru ARM etmez veya çalıştırmaz.
```

SDK istekleri ID ile eşleştirir; ret durumunda `CommandError.reply` ayrıntıyı
taşır. Device resetinde `ConnectionError`/yeni oturum ve configuration yeniden
uzlaştırılır. API major uyumsuzsa sessiz varsayılanla motor çalıştırılmaz.
İstemcinin kapanışı STOP ve STOP_ACQ denemesini yapar; başarısızlık gizlenmez.

## Donanım kabulü

Yeni `Debug/STM32_Motor_Monitoring.elf` yüklenip çalıştırıldıktan sonra:

```sh
python3 App/PC/api_acceptance.py /dev/ttyUSB0 --motor-test
```

Diğer UART konsolları kapalı olmalıdır. Bu komut eski ve yeni API'yi, geçersiz
ayar reddini, dört sensörde değişen yayın hızını, sensör seçimini, varsayılana
dönüşü, ARMED sırasında ayar reddini ve kısa +/-20% motor/STOP/ESTOP/heartbeat
testlerini yürütür. İlk ayarlar varsayılan değilse testi iptal eder; sonunda
varsayılan ayarları ve durmayı doğrular. Motorsuz API denetimi için bayrağı
çıkarın; bu durumda motor/ARM bölümü NOT_RUN olur.

`App/Validation/api-v1-hardware-*/report.json` gerçek kart kabul kanıtıdır.
Host/simülasyon raporu bunun yerine geçmez. Eski bir saatlik test eski firmware
için kanıttır; yeni firmware'in otomatik kabulü sayılmaz. Fiziksel kalibrasyon,
yük/ısınma, PWM osiloskop ölçümü ve güç kesintisi testleri ayrıca gerekir.

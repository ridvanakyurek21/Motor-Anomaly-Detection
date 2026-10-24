# STM32 motor izleme — kapsamlı doğrulama

Amaç, **hangi kontrolün geçtiğini, nerede sorun gözlendiğini ve hangi iddianın
henüz doğrulanmadığını** ayrı ayrı kaydetmektir. Uzun süre veri gelmesi, sensörün
doğru ölçtüğünü veya bütün olası arızaların elendiğini göstermez.

Firmware yeniden yazılmaz/yüklenmez. Mevcut UART protokolü, sürücüler ve güvenli
motor durum makinesi kullanılır. Motor: JGB37-520, 12 V, 110 RPM; INA226: R100;
NTC Beta3950 ve encoder 3960 count/tur henüz doğrulama gerektirir.

## Aşamalar ve kanıtlar

| Bileşen | Otomatik işlev | Fiziksel / bağımsız doğruluk kontrolü |
|---|---|---|
| BTS7960 + TIM1 | İki yön, PWM kademeleri, STOP/ESTOP, hareket sırasında heartbeat kesilmesi, tekrar ARM şartı, encoder ile duruş | Analizör/osiloskopla 20 kHz, duty ve enable seviyeleri; mekanik yük/ısınma ayrıca |
| Encoder + TIM3 | Hareket, işaret değişimi, duruş, sayaç/zaman ilerlemesi; yazılımda taşma/sarma senaryoları | İşaretli çıkış milinin bilinen tur sayısını sayarak count/tur doğrulaması |
| INA226 | Geçerli akım/gerilim, veri hızı, taşma/aralık uyarıları, sıfıra yakın besleme tespiti | Aynı noktadan multimetre gerilimi; bağımsız akım ölçeriyle en az iki yük noktası |
| BME280 | Sürücü durumu, sıcaklık/basınç/nem akışı, geniş fiziksel sınırlar | Bağımsız sıcaklık, gerçek yerel basınç ve nem referansı |
| ADXL345 | XYZ akışı, FIFO/gap işaretleri, örnek hızı | Altı sabit yüzey konumu, eksen işareti, kazanç/ofset, çapraz eksen ve durağan gürültü |
| NTC + ADC1 | ADC/direnç/sıcaklık akışı, ray ve sürücü hataları | Isıtınca direnç azalması, iki referans sıcaklık, açık/kısa prob teşhisi |
| UART + SQLite + RTOS | Komut onayları, çerçeve/sıra/zaman denetimi, yeniden bağlantı, uzun akış, DB bütünlüğü, beklenmeyen reset | Güç çevriminde kendiliğinden hareket etmeme, kontrollü eksik sensör ve karttaki firmware kimliği |

Bu kontroller ayrı sınıflardır. Örneğin UART'ın bir NTC değeri taşıması,
Beta3950 modelinin gerçek prob için doğru olduğunu kanıtlamaz.

## 1. Yazılım testleri — kart gerekmez

Proje kökünden:

```sh
python3 App/PC/qualification.py software
```

ADXL345, BME280, NTC, INA226, motor encoder, BTS7960, UART ve uygulamanın mevcut
testleri çalışır. BME280 eşdeğerlik testi ve gerçek HAL/CMSIS/FreeRTOS ile katı ARM
derlemesi de dahildir. Loglar ve `software.json` ayrı zaman damgalı klasördedir.
Kaynak ve seçili ELF için SHA256 kaydedilir. Bunlar **bilgisayardaki dosyaları**
tanımlar; kartta hangi kodun yüklü olduğunu bağımsız olarak kanıtlamaz.

## 2. Gerçek kartta otomatik kabul testi

Diğer seri konsollar kapalı, uygulama kartta çalışıyor, motor sabit ve mil çevresi
boş olmalıdır. Önceki donanım denemelerindeki kablolama/akım aralığı geçerlidir.

```sh
python3 App/PC/qualification.py auto /dev/ttyUSB0 --soak-minutes 60 --cycles 5
```

Sıra:

1. Keşif, STATUS, STOP ve başlangıç kontrolleri; ARM olmadan DUTY reddi.
2. Beş ölçüm kanalında taze veri, hata, sayaç, zaman ve besleme kontrolü.
3. ARM + heartbeat, zaman aşımı, kısa %20 hareket.
4. %70/%80/%90/%100'e yumuşak kalkışlı kısa denemeler; aralarda duruş.
5. İki yön, çalışan motorda STOP/ESTOP/heartbeat kaybı; tekrar ARM gerekliliği.
6. 30 saniyelik motor kapalı ön akış testi.
7. %70–100 birer puanlı kalkış ve %100'de 30 saniye; sonra duruş.
8. Beş kez ayrı ileri/geri %20 kısa hareket çevrimi; her seferinde duruş.
9. Motor durmuşken seri portu yazılımdan kapatıp yeniden açma. Bu, fiziksel
   USB sökme veya kart enerjisini kesme testi değildir.
10. **Motor DISARMED iken 60 dakika** sürekli sensör/UART/SQLite akışı.
11. Son STOP ve STOP_ACQ yanıtlarının denetlenmesi.

İlk motor aşamalarında düzeneğin yanında kal. Uzun akışta motor çalıştırılmaz.
Test PC'yi açık bırakmayı gerektirir; uyku/bağlantı kesintisi sonuçları etkiler.
Önce 60 dakika ile başlamak mantıklıdır; süreyi artırmak fiziksel doğruluk
testlerinin yerine geçmez. En fazla `--soak-minutes 1000` seçilebilir. `--cycles`
1–20 aralığındadır; bu seçenek motorun 1000 dakika çalışması anlamına gelmez.

### Otomatik eşikler

Bu eşikler bu düzenek için **mühendislik tarama ölçütleridir**, üretici doğruluk
sertifikası değildir:

- ADXL345/INA226/NTC/BME280/encoder hedefleri: 100/10/5/1/20 Hz. Uzun akışta
  her 30 saniyelik pencere nominalin %75–125'i arasında olmalıdır.
- Sürücü hatası, gap işareti, sıra atlaması/gerilemesi veya ilerlemeyen zaman
  uzun akış penceresini başarısız yapar. Sorun doğrudan sensör arızası demek
  değildir; host gecikmesi, disk veya ortak hat da neden olabilir.
- Yeni UART geçersiz çerçeve/payload sıfır olmalıdır. Yeniden gönderim/tekrar
  sayaçları ayrıca raporlanır; kümülatif geçmiş sayaç artışı arıza sayılmaz.
- STATUS yanıtları, RTOS HEALTH'in güncelliği, motorun disarmed/hatasız durumu,
  kartın yeniden başlamaması ve SQLite `quick_check` kontrol edilir.
- Akım mutlak 750 mA'e ulaşırsa, INA226 aralık/taşma bildirirse, sensör hatası
  oluşursa veya hareket sırasında INA226 bus 1 V altına düşerse motor testi
  iptal edilir. Bu eşikler R100'lü mevcut kurulum içindir; donanımsal akım
  sınırlama ve anlık kalkış tepesini yakalama garantisi değildir.
- İlk hareket encoder ile doğrulanmadan yüksek kademelere geçilmez.
- Uzun akış motor kapalıdır. Minimum 256 MiB boş disk payı kontrol edilir;
  tüm örnekler SQLite'a yazılır, yalnız son gözlem penceresi RAM'de tutulur.

### Sonuç dosyaları

`App/Validation/hardware-qualification-.../` altında:

| Dosya | İçerik |
|---|---|
| `summary.md` | Bileşen bazında okunabilir sonuç ve eksik kanıtlar |
| `summary.json` | Aynı kararın programatik karşılığı |
| `qualification.json` | Profil, UID/boot, kaynak/ELF özeti, otomatik ve fiziksel sonuçlar |
| `events.jsonl` | Bitmiş kontrol ve 30 saniyelik pencere kayıtları |
| `checkpoint.json` | O sıradaki faz; kesinti olursa `finished=false` kalır |
| `samples.sqlite` | Ham protokol örnekleri, durum/kalite bilgisi, kalıcı kayıt onay geçmişi |

Bir hatadan sonra raporu silip geçmişi gizleme; aynı UID/boot için önceki
kayıtlar yeniden bağlantıda gerçek kesintisiz ACK kapsamını oluşturur.

## 3. Yönlendirmeli fiziksel kontroller

Otomatik aşamadan çıkan gerçek klasörü `RUN` yerine yaz. Bunları sırayla,
birbirinden ayrı çalıştıracağız; UART'a aynı anda yalnız bir program bağlanmalı.

```sh
python3 App/PC/qualification.py manual /dev/ttyUSB0 --run RUN --check adxl-six-faces
python3 App/PC/qualification.py manual /dev/ttyUSB0 --run RUN --check encoder-turns --turns 10
python3 App/PC/qualification.py manual /dev/ttyUSB0 --run RUN --check ntc-response
python3 App/PC/qualification.py manual /dev/ttyUSB0 --run RUN --check ntc-reference-room
python3 App/PC/qualification.py manual /dev/ttyUSB0 --run RUN --check ntc-reference-warm
python3 App/PC/qualification.py manual /dev/ttyUSB0 --run RUN --check ina-voltage
python3 App/PC/qualification.py manual /dev/ttyUSB0 --run RUN --check bme-reference
```

Program her fiziksel işlem için terminalde bekler; bu sırada UART'ı ve kayıt
onaylarını işlemeye devam eder. `q` ile çıkılabilir; yarım kontrol geçmez.
Referans yoksa boş Enter ile atlanır, sonuç doğrulanmamış kalır.

- **ADXL345:** Motor enerjisi kapalı, sensör düz ve sabitken +X/-X/+Y/-Y/+Z/-Z
  yukarı gelecek şekilde altı ayrı ölçüm. Her eksende karşıt yüzler arasından
  kazanç/ofset hesaplanır. Tarama sınırları: 192–320 count/g, ofset en fazla
  50 count, çapraz eksen en fazla 80 count, durağan standart sapma en fazla
  8 count. Yüzey eğikliği de bu kontrolü bozabilir; başarısızlık tek başına çip
  arızası hükmü değildir. Bu test yüksek frekanslı titreşim kalibrasyonu değildir.
- **Encoder:** Motor 12 V enerjisi kapalı; STM32/encoder beslenir. İşaretli
  çıkış milinin gerçek tam tur sayısı sayılır. Mil elle rahat dönmüyorsa
  redüktörü zorlamadan işlem bırakılır. 3960 count/tur için %1 karşılaştırma
  yapılır; farklı değer bulunursa bunun kalibrasyon mu sayım hatası mı olduğu
  tekrar ölçülür. Kod kendiliğinden firmware sabitini değiştirmez.
- **NTC yanıtı:** Probu parmakla ısıtınca en az 1°C artış ve dirençte azalma.
  Yetersiz ısıtma da başarısız sonuç doğurabilir. Sonra bağımsız termometreyle
  iki kararlı nokta karşılaştırılır; noktalar en az 10°C ayrı olmalıdır.
  Tarama toleransı ±2°C'dir. Tek noktadaki uyum Beta3950 doğrulaması değildir.
- **INA226 gerilimi:** Multimetre DCV modunda, INA226 VBUS'un referans aldığı
  aynı düğüm ve ortak GND. Tolerans büyük olanı: ±0,1 V veya ±%2. En az 5 V
  beslemeyle yapılır; sıfır volt ölçümü kazanç testi sayılmaz.
- **BME280:** Aynı ortamda bağımsız sıcaklık/basınç/nem cihazı; ±2°C, ±3 hPa,
  ±8 yüzde puan tarama toleransları. Basınç gerçek yerel basınç olmalıdır;
  deniz seviyesine düzeltilmiş meteoroloji değeriyle karşılaştırılmaz.

NTC açık/kısa prob, I2C sensörü eksikliği ve akım ölçeri seri bağlama gibi
kablolama işlemleri bu sihirbaz tarafından yaptırılmaz. Önce bağlantı şeması
üzerinde belirlenir; kablo değişiklikleri motor enerjisi kesikken yapılır.
Akım modundaki multimetre güç kaynağına paralel bağlanmaz. Bilinmeyen bir hattı
GND'ye kısa devre etmek, sensör teşhisi yerine hasar verebilir.

## 4. Bağımsız alet / kontrollü hata kanıtları

Bunlar yalnız bir PASS kutusu işaretlenerek geçilmez. Önce gerçek deneyin
log/iz dosyası elde edilir, sonra yapılandırılmış ölçüm kaydı eklenir:

```sh
python3 App/PC/qualification.py external --run RUN --check CHECK --evidence evidence.json
```

`CHECK` seçenekleri:

| Kontrol | Gerekli gerçek gözlem |
|---|---|
| `ina-current-reference` | Bağımsız akım ölçeriyle en az iki nokta; her biri en az 20 mA ve noktalar en az 50 mA ayrı; ±%5 veya ±2 mA toleransı |
| `pwm-reference` | Analizör/osiloskopla en az 20 yüzde puan ayrı iki duty; 20 kHz ±%1, duty ±2 puan; EN high 2,4–3,6 V, STOP sonrası low 0–0,4 V |
| `power-cycle` | En az üç farklı yeni boot; her açılışta state/duty/token/faults=0, fiziksel hareket yok; aynı UID |
| `missing-sensor` | ADXL/INA/BME ayrı ayrı eksik; NTC açık ve kısa; geçersiz değerler ölçüm gibi kullanılmıyor, diğer sensörler geçerli, motor disarmed, geri takılınca status=0 |
| `firmware-identity` | Seçili ELF ile değişmeyen flash bölümlerinin bağımsız karşılaştırması; ELF SHA256 eşleşmeli |

Giriş JSON'unda ortak alanlar `check`, `device`, `source_sha256`, `evidence_files`
ve gerekiyorsa `reference_instrument`, `observations` olmalıdır. UID ve kaynak
özeti otomatik rapordakiyle eşleşir. İz dosyaları rapora kopyalanıp SHA256 ile
saklanır. Bu kayıtlar operatörün doğru ölçüm ve doğru dosya sağladığına dayanır;
araç fotoğraftaki cihazı kendiliğinden kalibre etmez.

Örnek yapı, **ölçülmemiş yerler null bırakılmıştır ve bu haliyle geçmez**:

```json
{
  "check": "ina-current-reference",
  "device": "RAPORDAKI_UID",
  "source_sha256": "RAPORDAKI_KAYNAK_OZETI",
  "reference_instrument": "MODEL_VE_BILINEN_DOGRULUK",
  "evidence_files": ["gercek-olcum-kaydi.csv"],
  "observations": [
    {"reference_mA": null, "ina_mA": null},
    {"reference_mA": null, "ina_mA": null}
  ]
}
```

PWM gözlemlerinde alanlar `frequency_hz`, `requested_duty_percent`,
`measured_duty_percent`, `enable_high_V`, `enable_low_after_stop_V` olur.
Güç çevrimi alanları `new_boot`, `state`, `duty`, `token`, `faults`, `motor_moved`.
Eksik sensör alanları `sensor` (1 ADXL/2 INA/3 NTC/4 BME), `missing_status`,
`restored_status`, `motor_state`, `other_sensors_valid`; NTC için `condition`
`open` veya `short`, beklenen durum -4/-5'tir. Flash kimliğinde `elf_sha256`,
`flash_sections_match` ve
`comparison_method="GDB compare-sections: immutable flash sections"` bulunur.
Bu deneylerin somut bağlantı/adımları, ilgili aşamaya geldiğimizde tek tek
belirlenir; tablo tek başına kablo sökme/kısa devre talimatı değildir.

## Son kararın anlamı

```sh
python3 App/PC/qualification.py review --run RUN
```

- `OBSERVED_FAILURE`: En az bir ölçüt sağlanmadı veya otomatik test hata ile
  kesildi. Detaylar hangi kontrol/pencerede olduğunu gösterir; kök neden ayrıca
  bulunur. Her başarısızlık fiziksel parçanın bozuk olduğu anlamına gelmez.
- `INCOMPLETE`: Çalışma tamamlanmadı; devam eden checkpoint PASS sayılmaz.
- `AUTOMATIC_PASS_PHYSICAL_PENDING`: Otomatik profil geçti; tabloda belirtilen
  bağımsız/fiziksel kontroller eksik. "Bütün sistem doğrulandı" denmez.
- `VALIDATED_WITHIN_DECLARED_SCOPE`: Bu sürüm/kurulum/profil için tanımlanan
  otomatik ve fiziksel kontroller tamam. Bu, her yükte, her sıcaklıkta, her
  elektromanyetik ortamda veya her olası arızada sorunsuzluk garantisi değildir.

Yük altında tork/ısınma, besleme darbeleri, EMC, kilitli rotor, aşırı akım,
CPU kilitlenmesinde gerçek watchdog süresi ve yüksek frekanslı titreşim
doğruluğu bu profilin dışında ayrıca deney düzeneği gerektirir. Watchdog'un
kaynakta bulunması fiziksel zamanlama deneyi yapılmış olduğu anlamına gelmez.

## Test aracının kendi testleri

### Tamamlanmış uzun akışı yeniden değerlendirme

Eski test sürümü STATUS yanıtının hemen ardından RAM'deki örneklerle pencereyi
kapatıyordu. UART'ta biraz sonra gelen, önceki pencereye ait örnekler SQLite'a
yazıldığı halde sonraki pencerenin zaman filtresine girmiyordu. Bu durum gerçekte
kayıp olmayan örnekler için `sequence_skips` ve yanlış `FAIL` üretebiliyordu.
Güncel sürüm pencere sınırını sabit tutup UART'ı bir saniye daha boşaltır ve o
cihaz/oturumun kalıcı kayıtlarını sorgular. Gerçek kayıp, sıra/zaman gerilemesi,
sürücü hatası, hız ve UART/HEALTH denetimleri korunur.

Tamamlanmış bir testi motoru tekrar çalıştırmadan incelemek için:

```sh
python3 App/PC/qualification.py reanalyze --run App/Validation/hardware-qualification-TARIH
```

`soak-reanalysis.json` ve `.md` ayrı oluşturulur; orijinal `qualification.json`,
`events.jsonl`, `summary.md` ve örnekler değiştirilmez. Sonuç yalnız kayıtlı uzun
akışı kapsar; motor aşamaları, fiziksel referanslar ve kalibrasyon ayrı kalır.
Orijinal rapordaki hata kararı bu nedenle yerinde kalır; yeniden incelemeyi
yanında okuyun. Sıra kaybı gerçekten varsa yeniden değerlendirme de FAIL verir.

```sh
python3 -m unittest discover -s Tests/Application -p test_hardware_test.py
python3 -m unittest discover -s Tests/Application -p test_qualification.py
gcc -std=c11 -O2 -Wall -Wextra -Werror -shared -fPIC -IApp/Inc \
  App/Src/app_core.c Tests/Application/console_bridge.c -o /tmp/motor_hardware_test_bridge.so
python3 Tests/Application/test_hardware_test.py /tmp/motor_hardware_test_bridge.so qualification
```

Son komut gerçek C komut durum makinesini sahte seri/sensör verisiyle sınar;
zamanı kontrollü ilerletilen benzetimdir. Gerçek kart testi olarak raporlanmaz.

# BTS7960 dual half-bridge motor component

## Yapı ve donanım arayüzü

`bts7960_motor_driver.h/.c` HAL bağımsız kontrol çekirdeğidir. `bts7960_motor_driver_stm32.h/.c` dışarıdan verilen timer, iki PWM kanalı ve iki enable GPIO'sunu kullanır. I2C/SPI/UART protokolü yoktur; PWM ve dijital GPIO kontrolüdür. Timer/GPIO numarası sabit değildir. Main'deki NTC testi, `.ioc` ve pin atamaları değiştirilmedi.

Kart ile tek BTS7960 entegresini ayırın: bu component iki half-bridge'in bir DC motor için tam köprü oluşturduğu kartı hedefler. Yaygın IBT-2 kartında sekiz kontrol bağlantısı şunlardır; bu tablo fiziksel sıra/pin numarası değildir:

| Yaygın kart adı | Anlamı | Component kullanımı |
|---|---|---|
| RPWM | Sağ BTS'nin IN girişi | Timer right_channel |
| LPWM | Sol BTS'nin IN girişi | Timer left_channel |
| R_EN | Sağ BTS'nin INH girişi | right_enable GPIO |
| L_EN | Sol BTS'nin INH girişi | left_enable GPIO |
| R_IS | Sağ akım/teşhis çıkışı | Bu component okumaz |
| L_IS | Sol akım/teşhis çıkışı | Bu component okumaz |
| VCC | Kart lojik beslemesi | Kart gereksinimine göre harici besleme |
| GND | Ortak lojik toprak | MCU ile ortak |

Güç klemensleri ayrı: B+/B- besleme, M+/M- motor. Satıcının EN1/EN2 ve IN1/IN2 adlandırması ile yaygın RPWM/R_EN isimleri birbirine karışabiliyor. Fiziksel kartın baskısı/şeması kontrol edilerek **IN sinyaline PWM, INH sinyaline enable** eşlemesi yapılmalı. Noninverting kontrol varsayılır. Kart üzerindeki buffer entegresi nedeniyle 5V lojik beslemede MCU'nun yaklaşık 3V HIGH seviyesinin kabul edildiği ayrıca doğrulanır; bare BTS datasheet eşiği tüm modülün eşiği değildir. IS uçları normal dijital fault girişi gibi kabul edilmez; kart devresi/gerilim sınırları doğrulanmadan ADC'ye bağlanmaz. Akım ölçümü INA226 componentinden ayrı alınabilir.

## Komutların anlamı

| Komut | İki INH/enable | RPWM | LPWM | Davranış |
|---|---|---|---|---|
| Init / Disarm / Coast / SetDuty(0) | LOW | 0 | 0 | Normal çalışma koşulunda çıkışları boşa al |
| Pozitif duty | HIGH | duty | 0 | Bir yönde sür |
| Negatif duty | HIGH | 0 | duty | Karşı yönde sür |
| Brake | HIGH | 0 | 0 | İki low-side açık, dinamik fren |

Pozitif yönün gerçek motor üzerindeki saat yönü olduğu söylenmez. Kablo bağlantısı/bakış yönüne göre değişir; `invert` ters çevirir. PWM'nin sıfır bölümleri de low-side freewheeling/fren davranışı içerir; bu mod lock-antiphase değildir. Duty hız/RPM veya akım komutu değildir. PID, akım sınırlama ve yumuşak hız rampası uygulamanın üst katmanındadır.

Duty birimi 1/100 yüzde (basis point): `2500` = +%25, `-5000` = -%50, `10000` = %100. Aralık dışı değerler reddedilir; sessiz kırpılmaz. Gerçek PWM timer çözünürlüğüne en yakın tamsayıya yuvarlanır. Çok küçük nonzero komut CCR=0'a yuvarlanabilir; bu durumda enable açık ve iki IN LOW olduğu için fiilen fren olur. Gerçek serbest duruş için Coast/0 kullanılmalıdır.

## STM32 hazırlığı

Timer ve GPIO'lar CubeMX/uygulamada önceden hazırlanır. Sürücü RCC/GPIO alternate function/NVIC ayarlamaz.

- **Timer'ın tamamı** bu motora ayrılır; aynı timer encoder, başka motor veya başka zamanlama için paylaşılmaz. İki farklı CH1..CH4 kanalı seçilir. Seçilen timer o kanalları desteklemelidir.
- PWM1, active HIGH, OC preload açık, fast mode kapalı, edge-aligned UP. DMA/interrupt, slave/external-clock, TRGO kapalıdır. Başlangıçta CEN/CCER kapalı; HAL kanal state'leri READY olmalıdır.
- EN pinleri push-pull GPIO output ve başlangıç LOW. Ayrı EN pinleri veya fiziksel olarak birlikte bağlıysa aynı GPIO port/pin kullanılabilir. Bu sürücünün disable/coast yapabilmesi için EN uçları sürekli VCC'ye sabitlenmez.
- `ARR>=1`. Tam %100 için CCR=ARR+1 kullanıldığından 16-bit timer'da ARR<=65534, 32-bit timer'da ARR<=4294967294 gerekir. Timer instance'ının gerçek genişliği kontrol edilir.
- `timer_clock_hz` gerçek TIM kernel saatidir: APB prescaler etkisini/timer x2 kuralını hesaba katın. Kod bu parametrenin clock tree ile uyumunu kendi başına ölçemez. PWM frekansı `timer_clock_hz / ((PSC+1)*(ARR+1))` ile kontrol edilir; 25kHz üzeri reddedilir.
- TIM1/8 gibi advanced timer'larda repetition counter sıfır olmalıdır. Normal PWM çıkışları kullanılır; complementary çıkışlar kullanılmaz.

Mevcut projedeki TIM2 CH1/CH2 PWM ayarları korunmuştur. Gerçek TIM2 clock 84MHz ise mevcut PSC=167, ARR=999 yaklaşık 500Hz verir; component bunu otomatik 20kHz'e değiştirmez. Son bağlantıda frekans/pinler ayrıca seçilir.

## Kullanım

Aşağıdaki GPIO isimleri uygulamanın seçeceği EN port/pin değişkenlerini temsil eder; yeni pin ataması yapılmış değildir:

```c
#include "bts7960_motor_driver_stm32.h"
static BTS7960_STM32_Handle_t bridge = {0};
BTS7960_Config_t cfg;
BTS7960_GetDefaultConfig(&cfg);
/* default: reversal_guard_ms=100, command_timeout_ms=500, invert=0 */
BTS7960_STM32_Hardware_t hw = {
    .timer = &htim2,
    .right_channel = TIM_CHANNEL_1,
    .left_channel = TIM_CHANNEL_2,
    .right_enable_port = enable_right_port,
    .left_enable_port = enable_left_port,
    .right_enable_pin = enable_right_pin,
    .left_enable_pin = enable_left_pin,
    .timer_clock_hz = actual_tim2_clock_hz
};
BTS7960_Status_t status = BTS7960_STM32_Init(&bridge, &hw, &cfg);
if (status == BTS7960_OK) {
    /* Init iki PWM kanalını zero duty ile başlatır; köprüler kapalı kalır. */
    status = BTS7960_Arm(&bridge.motor);
}
if (status == BTS7960_OK) {
    status = BTS7960_SetDuty(&bridge.motor, 2500); /* +%25 */
}
```

Başka timer/kanal kullanmak için yalnızca `hw` ve o timer'ın uygulama ayarları değiştirilir. Dönüş kodları her adımda kontrol edilir. Çalışma boyunca main/task içinde kısa aralıklarla:

```c
status = BTS7960_Service(&bridge.motor);
/* Sürmeye devam etmek isteniyorsa 500ms dolmadan SetDuty ile komut yenilenir.
 * Yalnızca Service çağırmak komutun geçerlilik süresini yenilemez. */
```

Ters komut örneği:

```c
status = BTS7960_SetDuty(&bridge.motor, -2500);
/* WAIT_REVERSAL: çıkışlar coast, komut KUYRUKTA DEĞİL.
 * En az guard süresi ve uygulamanın mekanik duruş koşulları sağlandıktan
 * sonra istenen komutu yeniden çağırın. Kendiliğinden motor başlamaz. */
```

`Coast` arm iznini korur; `Disarm` arm iznini kaldırır. `Brake` dinamik fren yapar ve sürekli fren isteniyorsa watchdog süresi içinde yenilenmelidir. `FaultStop` uygulama kaynaklı hatayı latch eder, best-effort çıkış kapatır ve arm iznini kaldırır. Hata nedeni çözüldükten sonra `ClearFault` ve ardından açıkça `Arm` gerekir. `ClearFault` motoru kendisi başlatmaz. Kapatırken `BTS7960_STM32_Deinit` kullanılır; hata durumunda EN düşük tutulur ve kalan kanalın cleanup işlemi için handle sahipliği korunur, deinit yeniden denenebilir. Handle belleğini doğrudan sıfırlayarak yeniden başlatmayın; reinit sadece fiziksel olarak durmuş yükte yapılır.

## Zamanlama ve geçişler

Yön değiştirme beklemesi varsayılan 100ms'dir. Eski yön ve off timestamp Coast/Disarm/ClearFault üzerinden korunur; sıfır komutuyla bekleme atlanamaz. Bu süre BTS'nin kendi MOSFET dead-time'ının yerine geçmez ve rotorun durduğunu kanıtlamaz. Enkoder hızına/akıma göre daha uzun duruş veya ayrı uygulama kilidi gerekebilir.

Her uygulanmış duty/fren değişiminde sıra: **EN LOW → iki CCR'yi yaz → timer UG ile preload commit → EN HIGH**. Eski CCR shadow değerinin yön değişiminde yanlışlıkla çalışması engellenir. Bu yaklaşım timer fazını sıfırlar ve kısa bir coast aralığı oluşturur; kesintisiz fazlı PWM modülatörü değildir. Komutu çok yüksek frekansta yenilemeyin; PWM dalgasını timer üretir, uygulama kontrol döngüsü yalnızca duty günceller. Timer'ı paylaşmama şartı UG'nin diğer işlevleri etkilemesini önlemek içindir.

Timer ayarlarının/CCR'nin uyuşmazlığı, HAL start/update/stop hataları yazılım hatası olarak ele alınır. EN LOW yazımı HAL'de void döner; pinin elektriksel olarak gerçekten LOW olduğunu yazılım doğrulayamaz. Bir callback hata verdiğinde diğer kapatma yolları best-effort denenir; fiziksel arıza halinde güvenli duruş garantisi verilmez. Runtime timer ayarları sürme güncellemesinde denetlenir; Service tek başına bütün timer/elektriksel hataları taramaz.

Watchdog **yazılımsaldır**: Service düzenli çalışırsa veya sonraki sürme komutu çağrıldığında süre aşımı kapanır. CPU kilitlenmesi/uzun bloklayan çağrı sırasında kendi kendine çalışmaz; hardware break/watchdog/acil stop yerine geçmez. `command_timeout_ms=0` ile açıkça kapatılabilir. Millisaniye farkları uint32 wrap destekler; tam 2^32ms boyunca servis/komut verilmemesi desteklenmez. API çağrılarını tek main/task sahibinden seri yapın; ISR/concurrent erişim desteklenmez.

## Fiziksel kabul ve sınırlar

Bu sürücü IS ölçümünden otomatik overtemperature/short-circuit teşhisi yapmaz. Çipin kendi korumaları ayrı çalışır; Coast/INH kontrolü bazı latch durumlarını etkileyebilir. INA226/NTC/enkoder üzerinden uygulama bir sorun algılarsa FaultStop çağırabilir; bu entegrasyon henüz yapılmadı. Kartın gerçek sürekli akım/soğutma kapasitesi yalnızca pazarlama değerinden çıkarılmaz. Rejeneratif enerji, besleme davranışı ve kablolama motor yüküyle doğrulanır. Chip truth table'daki normal çalışma durumları arıza/overvoltage altında aynı şekilde geçerli sayılmaz.

İlk donanım testinde pinlerin IN/INH eşlemesi ve lojik seviyeleri, MCU resetinde EN LOW, yüksüz düşük duty, iki yön, Coast/Brake, duty=%100, ters komut beklemesi ve komut zaman aşımı kontrol edilmelidir. Osiloskop/logic analyzer ile PWM frekansı ve EN/CCR geçişi incelenir. Donanım henüz bağlı/test edilmiş değildir.

## Testler

`sh Tests/BTS7960/run.sh`

C11, strict compiler warnings + UndefinedBehaviorSanitizer:

- 60006 integer PWM dönüşümü; bağımsız long-double referans, 16/32-bit sınırlar ve %100.
- 40002 signed duty / inversion kombinasyonu.
- 200000 random komut/durum geçişi; yön beklemesi, fren, fault ve disarm invariants.
- 36 timer/CH eşlemesi (fake TIM1/TIM2/TIM3, tüm farklı CH1..CH4 çiftleri).
- 14 geçersiz timer/GPIO konfigürasyonu; update-event, kanal start, kısmi cleanup, IO hataları.
- Timestamp taşması, watchdog yenileme/timeout, latch koruması, preload commit sırasında EN LOW denetimi.

Fake HAL elektriksel motor/ADC/ısı modeli değildir. Gerçek STM32F4 HAL ile tam firmware derlemesi ayrıca yapılır. `.cproject` kaynak klasörü zaten tanımlıdır; mevcut Debug make girdilerine yeni adaptör kaynağı da eklendi. Diğer componentlerin davranışları değiştirilmedi.

## Araştırılan kaynaklar

- Infineon BTS7960 Rev 1.1 üretici datasheet'i; truth table ve kontrol mantığı: https://www.infineon.com/assets/row/public/documents/10/57/infineon-bts7960-ds-en.pdf
- Satıcı modül bilgisi ve pin isimleri: https://www.robotistan.com/bts7960b-20-amper-motor-surucu-karti
- Karşılaştırılan Arduino arayüzü/kodu: https://github.com/sdsmt-robotics/BTS7960-motor-controller
- İkinci Arduino kütüphanesinin arayüzü: https://github.com/eicke123/BTS7960Library
- Yerel STM32F4 HAL TIM PWM Start/Stop/GenerateEvent uygulaması.

Component kodu projeye özel yazıldı; Arduino kaynak kodu kopyalanmadı. Yazılım test sonuçları donanımda kusursuzluk garantisi değildir.

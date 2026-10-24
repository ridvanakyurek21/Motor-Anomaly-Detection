# Motor Encoder — STM32F407

## Yapı

- `motor_encoder.h/.c`: HAL bağımsız sayaç izleme, signed 64-bit konum, RPM, tur, yön ve 0..360° göreli açı.
- `motor_encoder_stm32.h/.c`: önceden hazırlanmış encoder timer'ını HAL ile başlatma/durdurma ve tutarlı sayaç/zaman örnekleme.

Main, NTC testi ve `.ioc` değiştirilmedi. Donanım bağlanmadığı için yeni GPIO veya timer etkinleştirilmedi. Projedeki TIM2 halen PWM içindir; adaptör mevcut ayarını reddeder. Başka bir timer'ın CH1/CH2 pinleri, mevcut pin kullanımı kontrol edilerek seçilmelidir.

## Timer hazırlığı

CubeMX/HAL tarafında uygun ve yalnızca enkodere ayrılmış timer:

- Encoder Mode TI1 and TI2 (`TIM_ENCODERMODE_TI12`, x4).
- PSC = 0; input prescalers DIV1; CH1/CH2 Direct TI; iki giriş noninverted/rising polarity. Bu ayarda donanım iki sinyalin tüm kenarlarını sayar; BOTHEDGE seçmeyin.
- TIM1/3/4/8 için ARR=65535; TIM2/5 için ARR=4294967295.
- CounterMode UP, OnePulse ve center-aligned kapalı. Interrupt/DMA kapalı. HAL_TIM_Encoder_Init tamamlanmış, timer/channels henüz başlatılmamış olmalı.
- GPIO alternate function, RCC ve giriş filtrelerini uygulama ayarlar. Filtrenin örnekleme frekansı/gecikmesi beklenen en hızlı A/B sinyalini geçirmeli; fiziksel kablo ve timer saatine göre doğrulanmalı.

Adaptör çalışma sırasında temel ayarların ve CEN/CH1E/CH2E'nin korunduğunu denetler. PWM/base timer'ını kendisi encoder'a dönüştürmez; GPIO, clock veya NVIC ayarı değiştirmez. Aynı timer üzerinde başka kullanıcı, DMA veya kesme bulunmamalı. Bir timer için tek adaptör kullanın.

## Kullanım

Aşağıdaki kod, uygun timer `htim_encoder` uygulamada yukarıdaki gibi hazırlanmış olduğunda kullanılır:

```c
#include "motor_encoder_stm32.h"
static ME_STM32_Handle encoder = {0};
static ME_Data result;
ME_Config cfg = {
    .counter_max = UINT16_MAX,  /* TIM3/4 vb.; TIM2/5 için UINT32_MAX */
    .counts_per_turn = 3960U,   /* nominal, gerçek mil turuyla doğrulanacak */
    .max_counts_per_second = 20000U,
    .max_gap_ms = 1000U,
    .invert = 0U
};
/* Donanım hazır olunca bir kez: */
ME_Status status = ME_STM32_Start(&encoder, &htim_encoder, &cfg);
/* status mutlaka denetlenmeli. Ardından örneğin her 10..100 ms'de: */
status = ME_STM32_Read(&encoder, &result);
if (status == ME_OK) {
    /* result.position_counts, rpm, turns, angle_deg, direction */
}
/* ME_NO_TIME: yeni örnek yok, eski result'u yeni veri olarak kullanmayın.
 * ME_TRACKING_LOST / ME_OVERFLOW: konum güvenilirliğini kaybetti.
 * ME_HARDWARE: timer/HAL sorunu; önce nedeni düzeltin.
 * Açıkça yeni sıfır oluşturmak için ME_STM32_Rebase(&encoder).
 * Kullanım bitince ME_STM32_Stop(&encoder); dönüş kodunu denetleyin. */
```

Tüm API çağrıları main/task içinde seri yapılmalı; ISR veya eşzamanlı task çağrıları desteklenmez. Handle ilk kullanımda sıfırlanmalı; çalışırken Init/handle reset yapılmamalı. Start başlangıç hareketinin çok kısa bir kısmını sıfır referansına dahil edebilir: başlangıç örneği start sonrasında alınır. Rebase geçmiş konumu kurtarmaz; sıfırı yeniden tanımlar. Hatalı Read sonuç yapısını değiştirmez. Start sonrası örnekleme sorunu ve başarısız cleanup durumunda `running` açık kalır; timer'ı sahiplenmeye devam ederek Stop'u tekrar deneyin.

## Doğruluk ve sınırlar

Konum sayımı integer olarak saklanır; taşma kontrol edilir. `turns`/`rpm` double gösterimlerdir; çok büyük 64-bit konumları double'a çevirmek alt basamakları kaybedebilir. Açı önce integer mod alınarak hesaplanır. Yön, son aralığın net yer değiştirmesinin işaretidir; aralık içindeki ileri-geri hareket geçmişini veya toplam gidilen yolu vermez. RPM de net ortalamadır; sıfır net sayım fiziksel duruş veya kopuk kablo kanıtı değildir.

İki örnek arasında hareket mutlak olarak sayaç aralığının yarısından az kalmalıdır. Bu yalnızca yazılımla mutlak biçimde doğrulanamaz: aşırı hızlı veya gürültülü sinyal, birden fazla taşmayı geçerli küçük delta gibi gösterebilir. `max_counts_per_second`, gerçek hareketin/sayımın muhafazakâr üst sınırı olmalı; hedef RPM değildir. Ayar şu koşulla kabul edilir:

`max_counts_per_second * (max_gap_ms + 1) < (ARR + 1) / 2 * 1000`

Örnekteki 20000 count/s yaklaşık 303 çıkış RPM'ine karşılık gelir; gerçek üst hıza göre doğrulanmalı. Zaman kuantizasyonu için +1 ms pay kullanılır. Gecikme, yarım-sayaç belirsizliği veya gözlenen hız sınırı aşımı izleme kaybını kilitler. Sınırdan hızlı gerçek sinyallerin tamamını yakalama garantisi yoktur. HAL tick çalışmalı, çağrılar arasında tam bir 2^32 ms dolanımı olmamalıdır. Örnek alma anında preemption/tick geçişi saptanırsa üç denemeden sonra örnek verilmez; sonraki çağrı gecikme sınırını denetler.

RPM = delta * 60000 / (counts_per_turn * elapsed_ms). 3960 count/tur için 10 ms aralıkta bir count yaklaşık 1.515 RPM, 100 ms'de 0.1515 RPM eder. Çok düşük hızda daha uzun hız penceresi veya uygulama tarafında filtre gerekebilir. Tek örneğin sıfır olması motorun durduğunu göstermez. Okumaları sık tutup ekranı daha seyrek güncelleyebilirsiniz. Millisaniye zaman tabanının kuantizasyonu RPM'e hata ekler; hassas düşük aralıklı hız ölçümü için mikro-saniye zaman kaynağı veya capture tabanlı yöntem gerekir.

## Motor ve fiziksel kabul

Satıcı datasheet'inin 110 RPM satırındaki 90:1 oran ve motor turu başına 11 darbe yorumuyla nominal x4 değer 3960 count/çıkış turudur. Yazılım bunu sabit varsaymaz; `counts_per_turn` ayarlanır. Gerçek ürün varyantı ve datasheet darbe tanımı, çıkış milinin işaretli bir turunda sayılarak doğrulanmalıdır. Pozitif yönün fiziksel saat yönü olduğu garanti değildir; A/B sırası ve bakış yönüne bağlıdır. `invert` yönü ters çevirir.

Enkoder beslemesi motorun 12V beslemesinden ayrıdır. A/B gerilim seviyeleri, ortak GND, pin eşlemesi ve gerekirse seviye dönüştürme donanım bağlanmadan kontrol edilmelidir. Bu yazılım, pin/gerilim hatasını veya bağlantı kopmasını kesin teşhis edemez. İlk kabul: elle bir tur ve tersi, düşük motor hızında yön/RPM, gerçek üst hız, motor gürültüsü altında sayım, uzun çalışma ve bilinçli örnekleme gecikmesi. Bunlar henüz yapılmadı.

## Testleri çalıştırma

`sh Tests/Motor_Encoder/run.sh`

GCC strict warnings + UndefinedBehaviorSanitizer ile 400000 bağımsız aritmetik/reference örneği ve 200000 ardışık random yürüyüş adımı; 16/32-bit taşma, ters yön, uint32 zaman taşması, integer overflow, gecikme kilidi, hatada çıktı koruması ve fake-HAL yaşam döngüsü/hata senaryoları. Fake HAL gerçek giriş filtrelerini, elektriksel sinyalleri veya timer'ın fiziksel quadrature decode davranışını simüle etmez. Gerçek STM32 HAL başlıklarıyla ARM derlemesi ayrıca yapılır.

Debug kaynak klasörü zaten `.cproject` içinde tanımlı; CubeIDE yeni adaptör `.c` dosyasını kaynak taramasında görür. Mevcut Debug make girdileri de iki kaynağı derleyecek şekilde güncellendi; CubeIDE yeniden üretirse kaynak klasörünü koruyun. Testler firmware kaynak klasörlerine eklenmedi.

## Kaynaklar

- ST RM0090, Encoder interface mode: https://www.st.com/resource/en/reference_manual/rm0090-stm32f405415-stm32f407417-stm32f427437-and-stm32f429439-advanced-armbased-32bit-mcus-stmicroelectronics.pdf
- ST AN4013, encoder x2/x4 ve filtreleme: https://www.st.com/resource/en/application_note/an4013-introduction-to-timers-for-stm32-mcus-stmicroelectronics.pdf
- Projedeki `Drivers/STM32F4xx_HAL_Driver/Src/stm32f4xx_hal_tim.c`, HAL_TIM_Encoder_Init/Start/Stop.
- Satıcı datasheet: https://pdf.direnc.net/upload/jgb37-520-datasheet.pdf

Donanım testi yapılmadı; yazılım testlerinin geçmesi fiziksel bağlantıda sorunsuzluk veya gerçek RPM doğruluğu garantisi değildir.

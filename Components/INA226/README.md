# INA226 component

## Dosyalar ve kapsam

- `ina226.h/.c`: HAL bağımsız I2C register işlemleri, konfigürasyon, kalibrasyon, ölçüm ve hata yönetimi.
- `ina226_stm32.h/.c`: dışarıdan verilen STM32F4 HAL I2C handle'ı ve HAL zaman hizmetleri.

I2C1/2/3 seçimini uygulama yapar. GPIO, RCC, NVIC veya I2C ayarlarını sürücü değiştirmez. Başka MCU'da `INA226_InitWithBus` callback'lerini uygulamak yeterlidir. I2C 7-bit adres parametresi 0x40..0x4F aralığındadır; STM32 adaptörü HAL için sola kaydırmayı kendisi yapar. Register transferleri iki byte, MSB önce; her register ayrı adreslenir, registerlar arasında otomatik artış varsayılmaz.

Bu sürüm ölçüm tutarlılığı için shunt+bus **triggered** ölçüm kullanır. Init/Configure sonrasında cihaz shutdown'dadır; her yeni Start/ReadData tek bir ortalamalı çevrim başlatır. Sonuçlar conversion-ready sonrasında okunur ve yeni trigger gelene kadar sabittir. Bus/shunt ADC'leri fiziksel olarak ardışık ölçer; triggered mod onları eşzamanlı örnekleyen ADC'lere dönüştürmez. Continuous veya yalnızca bir ADC modu bu API'de sunulmaz.

## R100 varsayılanı ve R010'a geçiş

```c
#include "ina226_stm32.h"
static INA226_Handle_t ina = {0};
static INA226_Data_t data;
INA226_Config_t cfg;
INA226_GetDefaultConfig(&cfg);
/* Varsayılan: */
/* cfg.shunt_ohms = 0.1;                 R100 */
/* cfg.max_expected_current_a = 0.8;     beklenen akım büyüklüğü */
/* cfg.averaging = INA226_AVG_16; */
/* cfg.bus_time = cfg.shunt_time = INA226_CT_1100US; */
INA226_Status_t status = INA226_STM32_Init(&ina, &hi2c1, 0x40, &cfg);
/* Önceden initialize edilmiş I2C2 kullanmak için &hi2c2 verilir. */
```

Fiziksel şönt R010 ile değiştirildikten sonra iki ayar yeterlidir:

```c
cfg.shunt_ohms = 0.01;
cfg.max_expected_current_a = 8.0;
status = INA226_Configure(&ina, &cfg);
/* İlk açılışta doğrudan bu cfg ile Init de kullanılabilir. */
```

İşlem sırasında pending ölçüm varsa önce tamamlayın veya `INA226_Cancel` çağırın. Bu değerler elektriksel akım/güç dayanımı onayı değildir: şöntün watt değeri, PCB yolları, bağlantılar ve motor kalkış/sıkışma akımı ayrıca doğrulanır. Max expected parametresi güvenlik kesmesi değildir; current register ölçeğini belirler. Sadece yazılımda 0.01 yazmak fiziksel R100'ü R010 yapmaz. Şönt toleransı/ısınması gerçek doğruluğu etkiler; ölçülmüş direnç değeri ayar olarak verilebilir.

Kalibrasyon integer register değerine dönüştürüldükten sonra dönüşüm ölçeği **gerçek yazılmış CAL** üzerinden yeniden hesaplanır. Böylece CAL yuvarlama hatası LSB ölçeğinde göz ardı edilmez. Positive full scale için 32767 tabanı kullanılır; daha küçük beklenen akımda kalibrasyon donanımın 15-bit üst sınırına doyurulur. Bu durum fiziksel ADC çözünürlüğünü artırmaz. `ina.scaling` üzerinden CAL, current/power LSB, nominal çevrim süresi ve timeout incelenebilir; handle alanlarını değiştirmeyin.

## Bloklayan ölçüm

Init başarılı olduktan sonra main/task içinde:

```c
status = INA226_ReadData(&ina, &data);
if (status == INA226_OK) {
    /* data.bus_voltage_v: V
       data.shunt_voltage_v: V
       data.current_a: signed A
       data.power_w: unsigned cihaz POWER register karşılığı W
       data.signed_vi_w: Vavg * Iavg, signed W
       data.raw: ham değerler ve biriktirilmiş durum bayrakları
       data.warnings / within_measurement_range: aralık/rail teşhisi */
    if (!data.within_measurement_range) {
        /* Ham değerleri teşhis için göster; nicel sonucu geçerli kabul etme. */
    }
} else {
    /* INA226_StatusString(status) okunabilir hata metni verir.
       Önceki data yeni ölçüm değildir; hatada output değiştirilmez.
       initialized==0 ise Init yeniden gerekli.
       Transient I2C hatasında pending==1 kalabilir: PollRead ile tekrar dene
       veya Cancel ile iptal et. Her çağrının sonucunu kontrol et. */
}
```

ReadData kendi conversion'ını başlatır; zaten pending varsa BUSY döner. Varsayılan nominal süre 35.2ms, dönüşüm timeout'u 46ms'dir. Bu toplam API gecikmesi değildir: her I2C aktarımının ayrı 100ms timeout'u vardır; I2C trafiği ve scheduler gecikmeleri ayrıca eklenir. En yüksek ortalama/ADC süreleri nominal olarak yaklaşık 16.9 saniyeye ulaşır; ayarlar uygulamanın örnekleme gereksinimine uygun seçilmelidir.

## Dönüşüm beklerken uygulamayı çalıştırmak

```c
status = INA226_StartConversion(&ina);
/* status==OK ise daha sonraki main/task turlarında: */
status = INA226_PollRead(&ina, &data);
/* NOT_READY: beklemeye devam et. OK: yeni ölçüm geldi.
   Diğer hata: logla, gerekirse retry/Cancel/Init uygula. */
```

PollRead conversion beklemek için döngüye girmez; I2C işlemleri yine bloklar. HAL tick çalışmalı; HAL_Delay'i ISR içinde kullanmayın. Paylaşılan I2C ve aynı handle erişimi uygulama tarafından seri hale getirilmelidir. Callback'ler senkron çalışmalı, verilen transfer timeout'una uymalıdır. Bus context ve HAL handle sürücünün ömrü boyunca geçerli kalmalıdır. Handle ilk kullanımda sıfırlanır; her fiziksel sensör için ayrı handle kullanılır. Eşzamanlı register yazan başka sürücü/I2C master kullanılmaz.

## Hata ve teşhis davranışı

- Init TI manufacturer ID ve INA226 die ID ailesini denetler; ardından CONFIG/CAL/LIMIT/MASK yazar ve readback ile doğrular. Soft-reset göndermez.
- Geçersiz argümanlarda mevcut durum değişmez. Geçerli Init/Configure girişimi sırasında IO/readback hatası olursa handle geçersiz kalır; yarım ayarın eski LSB ile kullanılması önlenir. Otomatik rollback yoktur; yeniden Init gerekir.
- Başlatmadan önce ve sonuç okurken CONFIG/CAL doğrulanır; reset/ayar değişikliği uyuşmazlığı handle'ı geçersiz kılar. Tüm olası asenkron arıza/resetleri tespit etme garantisi yoktur.
- CVRF conversion tamamlanınca tüketilir. Ready alındıktan sonraki data okuması başarısızsa ready bilgisi saklanır; PollRead retry mümkündür. MASK okumasının kendisi sensörde tamamlanıp haberleşme hata bildirirse CVRF tüketilmiş olabilir; retry timeout ile sonuçlanabilir. Cancel/yeniden trigger uygulanabilir.
- Math overflow tamamlanmış çevrimde hata döndürür ve pending'i temizler. Yeni çevrim tamamlanmadan önce kalan eski OVF ile yanlış alarm üretilmez.
- Timeout wrapping uint32 ms farkıyla denetlenir. Tam bir 2^32ms dolanımı arası beklenmez. NOT_READY ve hata dönüşlerinde eski output korunur.
- Şönt/current kodunun uç değeri, bus geriliminin belirtilen aralık dışında olması ve beklenen akımın aşılması ayrı warning bitleridir. Ham değerler korunur. Uç değer tek başına gerçek doyumu kanıtlamaz; ihtiyatlı aralık uyarısıdır. Doyuma ulaşıp sonra ortalanmış bir transient her zaman fark edilemeyebilir.
- `power_w` unsigned donanım register değeridir; ters akımda signed güç diye yorumlanmaz. `signed_vi_w` ortalama gerilim ile ortalama akımın çarpımıdır; değişken/PWM yükte anlık güçlerin ortalamasına eşit olmak zorunda değildir.

## ALERT

Config içinde tek bir threshold fonksiyonu, conversion-ready, polarity ve latch seçilebilir. SHUNT over/under için `alert_limit` volt (negatif olabilir); BUS için volt; POWER için unsigned watt'tır. Threshold en yakın register koduna yuvarlanır; bir LSB civarında eşik farkı beklenir. İstenirse tam kod `ina.scaling.alert_limit_register` üzerinden incelenir.

```c
cfg.alert = INA226_ALERT_SHUNT_OVER;
cfg.alert_limit = 0.06; /* R100 için nominal +0.6A karşılığı */
cfg.alert_latched = 1;
cfg.alert_conversion_ready = 0;
status = INA226_Configure(&ina, &cfg);
```

Varsayılanda tüm alert fonksiyonları kapalıdır. Pin açık-drain'dir; pull-up/GPIO/EXTI uygulamaya aittir. MASK okuması CVRF ve latch durumunu etkiler; driver dışından bu register'ı okumayın. PollRead gördüğü AFF bayrağını çevrim boyunca biriktirip sonuçtaki `raw.mask` içine taşır. Triggered modda yeni ölçüm yapılmayan aralıklar izlenmez: ALERT sürekli çalışan bir motor koruma sistemi yerine geçmez, motoru kendiliğinden kesmez.

## Doğrulama

`sh Tests/INA226/run.sh`

GCC C11 strict warnings (`-Werror -Wconversion -Wshadow -pedantic`) ve UndefinedBehaviorSanitizer/float-cast-overflow ile:

- R100/R010 için 131072 ham kod senaryosu; tüm signed 16-bit şönt/current kodları, bağımsız long-double sayısal referans.
- 40000 direnç/beklenen akım kombinasyonunda kalibrasyon ve gerçek LSB kontrolü.
- 512 ADC süresi/ortalama kombinasyonu; alert kodlama ve geçersiz parametreler.
- 103 aktarım/readback hata enjeksiyonu: init/configure/start/poll/cancel, HAL error/busy/timeout.
- Adres kaydırma, MSB sırası, tüm 16 adres, 100/400kHz adaptör, reset uyuşmazlığı, CVRF latch retry, eski OVF, timestamp taşması, çıktı koruması, çalışma sırasında R100→R010 ayarı.

Fake HAL register davranışını test için modeller; gerçek analog ADC, I2C elektriksel davranışı veya ADC zamanlamasını doğrulamaz. Firmware ayrıca gerçek STM32F4 HAL başlıklarıyla derlenir. Main'deki NTC testi ve `.ioc` değiştirilmedi. Debug source folder `.cproject` içinde zaten var; mevcut make girdilerine yeni adaptör kaynağı da eklendi. Donanım testi henüz yapılmadı.

## Başvuru

Texas Instruments INA226, SBOS547C: https://www.ti.com/lit/ds/symlink/ina226.pdf

Register/kalibrasyon/triggered conversion davranışı üretici dokümanından kontrol edildi; fiziksel şönt ve referans ampermetre ile mutlak ölçüm doğruluğu ayrıca onaylanmalıdır.

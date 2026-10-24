# UART_Link — PC ↔ STM32, çift yönlü DMA ve güvenilir paketler

Bu bileşen USB–UART dönüştürücü üzerinden UART haberleşmesi içindir. Native USB
CDC sürücüsü değildir. Projedeki USB_HOST CDC kodundan bağımsızdır.

## Dosyalar ve sahiplik

- `uart_link.h/.c`: HAL bağımsız RX bayt FIFO, TX paket FIFO, DMA tampon sahipliği,
  hata kilidi ve TX zaman aşımı. Dinamik bellek kullanmaz.
- `uart_protocol.h/.c`: HAL bağımsız COBS çerçeveleme, CRC32, 8 paketlik kayan
  pencere, kümülatif ACK, sıra kontrolü, tekrar gönderme ve alıcı kuyruğu.
- `uart_link_stm32.h/.c`: STM32F4 HAL UART adaptörü. UART handle dışarıdan verilir;
  USART1/USART2 seçimi çekirdekte sabit değildir. F407 SRAM yerleşimi denetlenir.
- `../../App/Src/app_uart.c`: üretimde kullanılan USART2 DMA/IRQ bağlantısı.
- `../../App/PC/transport.py`: aynı protokolün Python PC ucu; gerçek UART için pyserial gerekir.

Bileşen CubeIDE kaynak listesinde bulunur. Aktif FreeRTOS uygulaması
`App/Src/app_uart.c` kart bağlantısını kullanır. Uygulama API'si ve SDK entegrasyonu
[PC README](../../App/PC/README.md) ve [tel sözleşmesinde](../../App/API_V1.md) açıklanır.

## Kapasite ve akış

Varsayılan sabitler:

| Bölüm | Kapasite / davranış |
|---|---|
| RX DMA | 1024 bayt, circular; HT + TC + UART IDLE açık |
| RX yazılım FIFO | 4096 bayt |
| TX DMA kuyruğu | 8 × en fazla 280 bayt; normal DMA |
| Protokol payload | 0–256 bayt; uygulama kendi veri tipini payload'a koyar |
| Onay bekleyen TX | 8 paket; ACK gelmeden serbest bırakılmaz |
| Alıcı uygulama kuyruğu | 8 paket; dolunca yeni sıra kabul edilmez/ACK ilerlemez |
| Örnek tekrar süresi | 250 ms; ölçülen PC gecikmesi ve baud'a göre ayarlanır |
| Örnek TX zaman aşımı | 1000 ms; CTS beklemesi/baud da hesaba katılmalıdır |

`UP_Send()` başarıda verinin kopyasını alır; çağıranın tamponu hemen tekrar
kullanılabilir. `UL_WOULD_BLOCK` dönerse paket kabul EDİLMEMİŞTİR: üretici aynı
veriyi saklayıp daha sonra tekrar denemeli veya örneklemeyi yavaşlatmalıdır.
Hiçbir kuyruk dolunca eski veri üzerine yazılmaz. `UP_Send` başarısı PC'ye teslim
anlamına gelmez; `tx_count` onay bekleyen paketleri içerir. RX ACK, uygulamanın
alıcı RAM kuyruğuna kabul anlamındadır; komutun çalıştırıldığını veya diske
kaydedildiğini ifade etmez. Komut sonucu gerekiyorsa ayrı cevap payload'ı gönderin.

RX FIFO taşarsa `UL_OVERFLOW` kilitlenir; kısmen bozulmuş akış uygulamaya sessizce
verilmez. UART/DMA hatası veya TX timeout da kilitlenir. Tamponlar başarılı abort
doğrulanmadan tekrar kullanılmaz. HAL_BUSY, adaptörde UART sahiplik ihlalidir;
aynı handle üzerinde başka HAL UART alım/gönderim veya printf kullanmayın.

DMA tamamlanması PC onayı değildir. TX tamponu HAL UART TxCplt callback'ine
kadar değişmez. Bu callback ardından ana döngü `UL_Service` ile yeni DMA'yı
başlatır. Kesmede parser, motor komutu veya kullanıcı callback'i çalıştırılmaz.
En yüksek hız için servis sık çağrılmalıdır; her paket arasına servis gecikmesi
kadar boşluk eklenebilir.

## Uygulama bağlantısı

Üretimdeki bağlantı `App/Src/app_uart.c` ve `App/Inc/app_uart.h` içindedir.
Başlatma/servis/receive/send/recover işlemlerini tek UART task'ı yürütür;
uygulama task'ları doğrudan aynı endpoint üzerinde paralel işlem yapmaz.
`App/Src/app_runtime.c` mevcut sahiplik ve hata aktarımının referansıdır.

USART2 RX = DMA1 Stream5 Channel4 (circular), TX = DMA1 Stream6 Channel4
(normal), byte alignment, memory increment açık; peripheral increment ve FIFO
kapalıdır. Bu ayarlar `.ioc` ile uyumlu tutulur. USART2/RX DMA/TX DMA IRQ'ları
aynı preemption priority'dedir; RX HT kesmesi kapatılmaz. USART IRQ, IDLE ve
hatalara ek olarak TX'nin son TC aşaması için de gereklidir. UART adaptörü DMA
stream/channel eşlemesini otomatik tahmin etmez.

`PC_Link_Recover()` başarılı abort + RX restart sonrasında bekleyen protokol
paketlerini tekrar gönderime hazırlar; session/sıra ve teslim edilmiş RX kuyruğu
korunur. Çalışan DMA üzerinde `UL_ResetStopped` çağrılmaz. `UL_STM32_Stop`
sahipliği tutar; `UL_STM32_Deinit` başarılı abort sonrası serbest bırakır.
Yapılar ilk kullanımdan önce sıfırlanır ve DMA çalışırken yaşam süreleri bitmez.

Gerçek firmware ile PC bağlantısı için:

```sh
python3 App/PC/console.py /dev/ttyUSB0
```

`App/PC/transport.py` alt katman protokolünü içerir. `SerialPump` kısmi/boş yazmanın
kalanını kuyrukta tutar. Firmware keşfi ve SQLite onayı `gateway.py`, sürümlü
uygulama arayüzü `device_client.py` tarafından yönetilir. Sabit örnek session
numaraları gerçek firmware oturumunun yerine kullanılmaz.

## Wire protokolü v1

Her çerçeve `00 | COBS(raw) | 00` biçiminde. Başlangıçtaki delimiter, yarım kalan
çerçeve sonrasında yeniden eşzamanlanmayı sağlar. Çok baytlı alanlar little-endian.

| Raw offset | Boy | Anlam |
|---|---|---|
| 0 | 1 | sürüm = 1 |
| 1 | 1 | tür: DATA=1, ACK=2, DISCOVERY=3 (seq0, uygulama keşfi) |
| 2 | 4 | DATA gönderenin session ID'si; ACK onayladığı session |
| 6 | 4 | DATA sıra numarası; ACK son kesintisiz kabul edilmiş sıra |
| 10 | 2 | payload bayt uzunluğu; ACK için 0 |
| 12 | N | payload |
| 12+N | 4 | önceki tüm raw baytların CRC32/ISO-HDLC değeri |

CRC reflected polynomial 0xEDB88320, init/xorout 0xFFFFFFFF;
`123456789` kontrol değeri 0xCBF43926. Session 1..0xFFFFFFFF. DATA sıra
1..0xFFFFFFFE; ACK=0 henüz kabul yok anlamındadır. Sıra taşmasına izin verilmez:
`UL_EXHAUSTED` yeni session gerektirir. Paketler sıra ile alınır; ilerideki sıra
bekletilmeden reddedilir, gönderici timeout sonrası tekrarlar. Daha önce alınmış
sıra tekrar uygulamaya teslim edilmez, kümülatif ACK yenilenir. Bu, sınırlı pencere
ile Go-Back-N benzeri davranıştır; paket başına retry zamanı tutulur.

Session çiftleri haricen anlaşılır. Bu sürüm otomatik bağlantı/session pazarlığı
veya flash'a kalıcı teslim günlüğü içermez. Çalışan session boyunca tekrar komut
çalıştırmayı önler; reset/güç kaybı boyunca exactly-once garantisi vermez. Reset
sonrası iki taraf birlikte yeni ve eski akışla çakışmayan session çifti seçmeli,
eski port tamponlarını boşaltmalı, hangi uygulama kayıtlarının teslim edildiğini
uzlaştırmalıdır. Sabit session ID'lerini her reboot'ta tekrar kullanmak eski ACK
ve DATA'ya karşı korumayı kaldırır. CRC kriptografik kimlik doğrulama değildir;
çok düşük de olsa CRC çakışması mümkündür. Güvenilmeyen komut kaynağı varsa ayrıca
yetkilendirme/MAC gerekir.

## Zamanlama ve kayıpsızlık sınırları

DMA hat hızını artırmaz. 8N1'de `baud/10` bayt/s üst sınırdır; framing/CRC/ACK de
kapasite kullanır. Mevcut UART 115200 baud → 11520 wire bayt/s. 256 bayt payload
çerçevesi en fazla 276 bayt tutar. Küçük ölçümleri tek payload'da gruplamak
verimliliği artırır. Sürekli üretim hat kapasitesini aşarsa sonlu RAM yetmez.

1024 bayt RX DMA'da en kötü kesme gecikmesi + kopyalama süresi, yarım tampon dolma
süresinden KÜÇÜK olmalı: `512*10/baud` saniye. 115200'de 44.4 ms, 1 Mbaud'da
5.12 ms. HT/TC/IDLE işlenirken güncel NDTR okunur; eski callback Size değeriyle
bayt tekrarı üretilmez. Ancak DMA tam bir turu görünmeden atladıysa yalnız NDTR ile
kaç tur geçtiği ölçülemez. Bu fiziksel sınırı hiçbir yazılım testi kaldırmaz.
Protokol ACK/CRC/sequence ile eksik/bozuk çerçevenin tekrarını ister; sender ACK
alıncaya kadar paketini tutmalıdır.

4096 bayt yazılım FIFO için de main/task tüketim aralığı ve gelen wire hızı
hesaplanmalıdır. ISR süreleri kısa tutulur; kilit içinde en fazla bir RX DMA
parçası kopyalanır. Tek main/task protokol sahibidir; ISR ile FIFO erişimleri
önceki PRIMASK'ı koruyan kısa kritik bölgelerle seri hale gelir. RTOS'ta birden
fazla task doğrudan protokole girmemeli. Callback'ler yeniden girmez; protokol
API'leri ISR'dan çağrılmaz. `UL_Read` için çok büyük budget seçmek kesmeleri
uzun engelleyebilir; protokol 64 baytlık parçalar okur.

STM32F407 DMA tamponları 0x20000000..0x2001FFFF SRAM içinde olmalı; CCMRAM uygun
değildir. Adaptör Link/port nesnelerinde bunu denetler. F4 dışı/cache'li işlemciye
port ederken DMA erişimi ve cache bakımını platform adaptörüne ekleyin.
Tick/servis zaman farkları uint32 modulo hesaplanır. Normal kısa taşma desteklenir;
servisi 2^32 ms boyunca hiç çağırmamak desteklenmez. UART timeout, ISR dışından
servis çağrısıyla fark edilir; CPU donmasını kendiliğinden gidermez.

Kablo sonsuza kadar çıkıkken kesintisiz örnekleme ve sonlu RAM ile sıfır veri kaybı
vaat edilemez. Üretici backpressure'a uymalı veya tanımlı kesinti süresine yetecek
kalıcı kayıt kullanmalıdır. Aynı şart PC tarafı için de geçerlidir.

## Doğrulama

`Tests/UART_Link/run.sh`: strict warnings + AddressSanitizer/UBSan, 1.950.000
model/rastgele adım; bağımsız FIFO modeli, TX tampon sahipliği, iki uçlu paket
kaybı/CRC bozulması/yarım paket/tekrar/gecikme, receiver backpressure, tick taşması,
DMA toparlanması, malformed parser fuzz, her wire bitinin tek tek bozulması,
sıra sınırları, fake HAL hataları ve 100.000 DMA cursor olayı. C ve Python arasında
10.000 wire eşitlik vektörü, 30.000 çift yönlü kayıplı trafik adımı ve PC'nin
kısmi/sıfır yazma testleri de çalışır. Sayılar bağımsız bir milyon farklı test
fonksiyonu değil, model adımıdır; assertion sayısı ayrıca raporlanır.

LSan bu çalıştırma ortamındaki ptrace kısıtı nedeniyle varsayılan kapalıdır;
AddressSanitizer bellek sınırı kontrolleri ve UBSan açıktır. C modülünde malloc yok.
`Tests/UART_Link/check_arm.sh` gerçek HAL/CMSIS ile modülü ve kart örneğini ARM
hedefinde strict warnings ile derler. Bunlar fiziksel UART/DMA zamanlaması testi
veya bütün olası yürütmelerin matematiksel ispatı değildir. Donanım geldiğinde
baud doğruluğu, en kötü IRQ gecikmesi, elektriksel bağlantı, uzun süreli trafik,
PC kapanması/kablo çıkarma ve reset/session uzlaştırması ayrıca doğrulanmalıdır.

Kaynaklar: projedeki `Drivers/STM32F4xx_HAL_Driver/Src/stm32f4xx_hal_uart.c`
(ReceiveToIdle, UART_DMATransmitCplt/TC, Abort yolları) ve ST RM0090 DMA mapping:
https://www.st.com/resource/en/reference_manual/dm00031020-stm32f405-415-stm32f407-417-stm32f427-437-and-stm32f429-439-advanced-arm-based-32-bit-mcus-stmicroelectronics.pdf

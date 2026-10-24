# NTC sürücüsü

`ntc.c/.h` ADC kodunu direnç ve Beta denklemiyle sıcaklığa çevirir;
`ntc_stm32.c/.h` ADC HAL adaptörüdür. Uygulama PA0 ADC1_IN0, 12 bit ADC,
10 kΩ seri direnç, 25°C'de 10 kΩ NTC ve Beta3950 varsayımı kullanır.
NTC low-side bağlıdır; besleme/referans varsayımları kart devresiyle eşleşmelidir.

Varsayılan örnekleme 5 Hz, desteklenen hızlar 1/2/5 Hz'dir. API sıcaklığı
milli°C, ham ADC kodunu ve direnci ohm olarak taşır; SDK °C'ye çevirir.
ADC ray değerleri ve geçersiz parametreler hata olarak değerlendirilir.
Beta/R0/seri direnç referansla doğrulanana kadar kalibrasyon uyarısı korunur.

Host regresyonu: `sh Tests/NTC/run.sh` (proje kökünde).
Fiziksel sıcaklık karşılaştırması: [QUALIFICATION_TR.md](../../App/QUALIFICATION_TR.md).
PC veri alanları: [API rehberi](../../App/PC/README.md).

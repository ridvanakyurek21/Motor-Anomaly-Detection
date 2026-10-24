# ADXL345 sürücüsü

`adxl345.c/.h` taşınabilir register/ölçüm mantığını, `adxl345_stm32.c/.h`
HAL I2C adaptörünü içerir. Uygulama I2C1 PB6/PB9 ortak hattını dışarıdan mutex ile
korur; sürücü kendi FreeRTOS task'ını oluşturmaz.

Kartta adres 0x53 (alternatif 0x1D), varsayılan okuma 100 Hz'dir. Desteklenen
uygulama hızları 25/50/100 Hz; ölçümler işaretli ham X/Y/Z sayımlarıdır.
Ham sayımları doğrudan m/s² veya g olarak etiketlemeyin; ölçek ve fiziksel
kalibrasyon ayrıca doğrulanmalıdır.

Host regresyonu: `sh Tests/ADXL345/run.sh` (proje kökünde).
Fiziksel altı yüz kontrolü: [QUALIFICATION_TR.md](../../App/QUALIFICATION_TR.md).
PC veri alanları: [API rehberi](../../App/PC/README.md).

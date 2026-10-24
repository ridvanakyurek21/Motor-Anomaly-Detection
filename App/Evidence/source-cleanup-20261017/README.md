# Kaynak temizliği — 17 Ekim 2026

## Değişiklikler

- Core/Tests yedekleri, kullanılmayan UART örnekleri, eski launch ve tekrarlı test arşivleri kaldırıldı.
- PC protokolü `Examples/UART_Link/pc_link.py` yerine `App/PC/transport.py` altında; üretim ve test import yolları güncellendi.
- 584174 ölçüm tek `App/Data/bench-history.sqlite` içinde korunuyor; integrity_check `ok`.
- Eski arşiv/yedeklerden 823814049 bayt, ara derleme çıktılarından 128663934 bayt kaldırıldı. Yeni birleşik DB 113770496 bayt; net tasarruf yaklaşık 839 MB.
- Kendi C/H/Python kaynaklarımız tutarlı biçimlendirildi; durum makinesindeki bazı yerel adlar açıklayıcı hale getirildi; sahiplik/güvenlik noktalarına yorum eklendi.
- Ana README, firmware, çalıştırma, PC API/SDK, testler ve eksik bileşen belgeleri düzenlendi.
- Format/dependency/ignore ayarları eklendi. Üretici lisansları, HAL/CMSIS/FreeRTOS ve gerekli CubeMX kaynakları korundu.
- CubeMX restorasyon script'i `.cproject` fileVersion bilgisini koruyor.

## Doğrulama

| Kontrol | Sonuç |
|---|---|
| Sensör/motor/encoder/UART/uygulama + API/SDK dahil 10 yazılım grubu | PASS; [software.json](software.json) |
| Qualification karar/veri doğrulama testleri | 10/10; [qualification.log](qualification.log) |
| Hardware harness regresyonu + sanal tam qualification | 6/6 + PASS; [harness.log](harness.log) |
| Gerçek C durum makinesiyle PTY konsol entegrasyonu | PASS; [console.log](console.log) |
| Gerçek HAL/CMSIS/FreeRTOS ile strict ARM derleme, commissioned 0 ve 1 | PASS; [arm.log](arm.log) |
| Aktif USART2 DMA adaptörü strict ARM derleme | PASS; [uart-arm.log](uart-arm.log) |
| CubeMX restorasyonu iki tekrar; XML/FreeRTOS include kontrolü | PASS |
| CubeIDE Debug temiz derleme | PASS; text=108232, data=164, bss=59336 |
| Bağımsız Firmware derleme | PASS; text=71748, data=164, bss=59336 |
| Eski/yeni ELF `.text`, `.data`, `.rodata`, `.isr_vector` karşılaştırması | İki derlemede de birebir aynı; [binary-equivalence.json](binary-equivalence.json) |
| API_V1.json sayısal sözleşmesi | Aynı; yalnız kabul raporunun dosya yolu güncellendi |
| README bağlantıları ve launch ELF yolu | PASS |

Kendi uygulama kodunda strict warning hatası yoktur. Bağımsız derlemede üretici USB
kaynaklarında önceden bulunan kullanılmayan parametre uyarıları vardır. Ara nesne,
bağımlılık ve analiz dosyaları test/derlemeden sonra kaldırılmıştır; sonraki build
bunları yeniden üretir. Güncel Debug/Firmware ELF'leri ve Debug makefile'ları kalır.

Donanıma yükleme veya yeni fiziksel test yapılmadı. Kod/veri bölümlerinin aynı olması
bu düzenlemenin firmware davranışını değiştirmediğine dair güçlü kontroldür;
kalibrasyon ve açık I2C kurtarma konusu için [önceki kabul notları](../README.md).

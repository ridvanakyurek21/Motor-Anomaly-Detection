# Bilinen sınırlar

Bu proje çalışan bir laboratuvar prototipidir; üretim veya saha sertifikası değildir.

## Donanım

- Fiziksel acil durdurma (E-stop) yoktur; `estop` yazılım komutudur.
- Hall enkoder kırıktır; RPM değeri sanal takometre tahminidir.
- Fiziksel ADXL345 söküldü; güncel testte sanal ADXL kullanılır. Sanal ADXL gerçek
  titreşim ölçümü değildir.
- INA226 ölçümü yaklaşık 800 mA üzerinde doyabilir.
- NTC/enkoder ölçekleri bağımsız referansla kalibre edilmemiştir.
- I2C hattı motordan kaynaklanan EMI/kablo sorunlarına açıktır.

## Veri ve model

- 28 oturum, tek motor ve sınırlı koşul çeşitliliği; bağımsız motor testi yoktur.
- 41 kayıtta 20/36 mekanik hedef; bazı arıza tipleri ayırt edilemiyor.
- 6 çiftin 4'ünde sıfır alarm; healthy-09 bilinen enkoder kopması, healthy-03 açıklanamayan
  akım artışı.
- Gevşek montaj yalnız simülatörde doğrulandı; gerçek gevşek-montaj kaydı yok.
- Taguchi L9 ham verisi var; etiketli 10 s pencereleri eğitimde kullanılmadı.
- Kalibrasyon ortamı değişince (sıcaklık, basınç, montaj) geçersiz olabilir.
- Sentetik enjeksiyon sonuçları gerçek doğruluk olarak sunulmaz.

## Yazılım süreci

- Web ve Android aynı Flutter kod tabanından derlenir; mağaza yayını yoktur.
- Android APK ve web derlemesi depoda tutulmaz; `tools/app_build.sh` veya Flutter ile üretilir.
- Veritabanları, ham veri arşivi ve PIN dosyaları depoya dahil edilmez.
- Depo, üretim yolunu (istatistiksel model + fizik) içerir; akademik deneme amaçlı
  araştırma çıktıları ve deney modelleri bu sürüme dahil edilmemiştir.

## Üretimden önce yapılması gerekenler

1. Fiziksel E-stop ve güvenlik rölesi eklemek.
2. Enkoderi onarmak; gerçek RPM ve tork ölçümü doğrulamak.
3. Gerçek ADXL345 ile farklı gün/motorlarda bağımsız veri toplamak.
4. Taguchi L9 etiketli pencereleri ve gerçek gevşek-montaj kayıtlarını eklemek.
5. INA226 akım sınırını ve besleme korumasını doğrulamak.
6. Saha kabul testi ve tekrarlanabilirlik raporu üretmek.

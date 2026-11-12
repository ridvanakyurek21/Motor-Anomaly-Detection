# Mevcut kod ile hedef tasarım arasındaki boşluklar

[Doküman haritasına dön](../README.md) · 18 Ekim 2026

Bu liste kod okunarak çıkarıldı; bu belge çalışmasında aşağıdaki değişiklikler uygulanmadı. Önceki pilotun çalışması hedef sistemin hazır olduğu anlamına gelmez.

| Mevcut davranış | Hedef için gereken değişiklik | Kabul testi |
|---|---|---|
| `model.lowrate()` yaklaşık 100 Hz tam katlarını ve giriş FIR için en az 200 Hz'i bekliyor | Zaten 100 Hz telefon/STM32 girdisi için ayrı doğrulanmış yol; 25/50 Hz için destek kararı | 100 Hz kaydı mevcut fonksiyona körlemesine verip hata almak yerine uygun adapter; zaman/bant ve batch/chunk eşliği |
| `features()` yalnız üç ön ivme özelliği döndürüyor | Elektrik, termal ve başka titreşim özellikleri ayrı şema/modül | Eski model yeni özellik sırasını kabul etmez; birim/ölçek testleri |
| `applicability()` aile, tüm channel listesi ve conditions sözlüğünü tam karşılaştırıyor | Dalın gerçekten gerekli kanallarına ve sürümlü koşul kapsamına dayalı yönlendirme | Gereksiz kanal eksikliğiyle tüm AI kapanmaz; gerekli kanal yoksa ilgili dal kapanır |
| `validate_split()` her dosya hash'inin ve run_id'nin bir kez görülmesini istiyor | File→çok run/çok kanal ilişkisini destekleyen şema; dosya tekrarı ile semantik kayıt tekrarı ayrımı | Tek SQLite içindeki farklı sensör/run kayıtları aynı container hash'ini paylaşabilir; aynı ham ölçüm iki split'e geçemez |
| Split yalnız asset_group üzerinden | İddiaya göre motor/oturum/kusur/eşdeğerlik bağımlılıkları | Paylaşılan rulman ve MAT/CSV kopyası sızıntı testleri |
| `SQLiteReader` asset_group olarak cihaz UID kullanıyor | Zaman aralığına bağlı fiziksel motor ve montaj eşlemesi | Aynı karta motor değişince kayıt doğru kurulum revizyonuna bağlanır |
| SQLite kanalları yer/kalibrasyon açısından unknown/unverified | Kanıtlı kalibrasyon ve montaj metadata'sını zamanla eşle | Geçmiş kayda bugünkü kalibrasyon sessizce uygulanmaz |
| `fit_reference()` en az üç pencereyi smoke test için kabul ediyor | Bağımsız süre/oturum/koşul ve kabul gereksinimi kapısı | Üç komşu pencere ürün referansı kabul edilmez |
| `profiles.readiness()` kalite bozuksa sensor_fault diyor | Ölçüm güvenilirliği ile kesin sensör teşhisini ayrı ifade et | Kalite sorunu UI'da kesin fiziksel arıza diye sunulmaz |
| `evaluate_run()` run'ı tek epizot kabul ediyor | Gerçek interval/onset anotasyonları varsa olay eşlemesi | Onset yoksa gecikme null kalır; kayıt başlangıcıyla karıştırılmaz |
| Model `deployment_approved` bayrağına bakıyor | Bayrağın yanında kabul raporu, paket hash ve destek matrisi doğrulaması | Elle true yazmak yayımlama kanıtı sayılmaz |
| Pilot kaynak kanalları tipik ölçek ve kaynak dönüşümleri kullanıyor | Her genişletilen kayıtta ayar/sürüm tutarlılığı | Aynı sensör adı farklı range/scale ise sessizce birleştirmez |

## Uygulama sırası
Önce container/record kimliği ve schema migration; sonra 100 Hz doğal giriş yolu; ardından split bağımlılık doğrulaması; sonra özellik ve profil dalları. Mevcut pilotun sonuç dosyaları regresyon kanıtı olarak korunur. Yeni şema/model sürümü ayrı çıktıya yazılır.

## Test tasarımı
Adapter ve fiziksel hesap testleri küçük fixture'larla; sızıntı testleri bağımlı kayıt grafikleriyle; çıkarım eşliği gerçek kayıt replay'iyle; ürün başarısı ayrı kilitli gerçek verilerle sınanır. İlk üçü geçse bile sonuncusu yapılmış sayılmaz. Bu ayrım CI test raporunda da korunur.

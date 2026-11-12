# Başlangıç, kapsam ve kanıt durumu

[Doküman haritasına dön](../README.md) · Plan sürümü 1 · 18 Ekim 2026

## Bu planın anlamı
Bu doküman seti 18 Ekim 2026 tarihinde yerel kod, envanter ve kanıtlar okunarak hazırlanmıştır. Bir uygulama ve araştırma planıdır; eğitim yapılmış veya ürün başarısı kanıtlanmış değildir. Her gelecek çıktı **planlanan** anlamındadır. Sayısal başlangıç ayarları deney önerisidir; evrensel fizik yasası veya kazanılmış kabul sonucu değildir.

İlk teslim: mevcut STM32 ölçüm sistemiyle, belirtilmiş motor/kurulum/çalışma koşullarında veri kalitesini kontrol eden, doğrulanmış sağlıklı referansa göre değişimi gösteren, gerekçeli uyarı üreten PC yazılımı. Yeni motor aileleri aynı yazılım mimarisine ayrı doğrulanmış modüller olarak eklenir. Kesin arıza teşhisi, kalan ömür, bütün motorlarda çalışma ve otomatik koruma ilk teslimin vaadi değildir.

## Bugün gerçekten var olanlar
- `App/AI/model.py`: ön ivmenin üç özet özelliği, medyan/MAD referansı, ayrı eşik kalibrasyonu, iki ardışık pozitif pencere alarmı. Sinir ağı değil; öğrenilen istatistiklere dayanan bir anomali modeli.
- `readers.py`: OpenBLDC CSV ve salt okunur SQLite okuyucu. Her kaynak için genel okuyucu yok.
- `schema.py`: Record/Channel/Point; dosya ve run tekrar kontrolü; asset_group tabanlı ayrım. Çok kaynaklı deney grafiği, semantik tekrar tespiti ve tüm kusur bileşeni gruplaması henüz yok.
- `profiles.py`: köken bilgili profil değerleri ve kullanılabilirlik kararı. Tam mobil profil ekranı ve öğrenen kişiselleştirme henüz yok.
- Altı CSV ile pilot: normal test 220 saniyede alarm yok; front_ball kaydında alarm var; misalignment kaçırılmış. Fiziksel motor kimlikleri kesinleşmemiş. Bunlar ürün doğruluk oranı değildir.
- SQLite geçmişi 584174 ölçüm içeriyor; sağlık etiketi bilinmiyor. Sağlıklı eğitim havuzu diye kullanılamaz.
- 16:18 UTC envanter anlık görüntüsü: 41.314695412 GB son dosya, 1.751512228 GB yarım dosya, 45 kaynak. GB=10^9 bayt. Tamamlanmış dosya, doğrulanmış ölçüm veya benzersiz deney demek değildir.

## Belgeler arası öncelik
Güncel yazılım davranışı için kod ve API sözleşmesi; ölçülmüş başarı için tarihli sonuç raporu; dosya varlığı için güncel envanter; gelecekte yapılacak iş için bu plan esas alınır. Çelişki olduğunda sessizce birini seçmek yerine karar kaydına yazılır. Eski ROADMAP ve SOURCES belgeleri tarihsel araştırma kanıtı olarak korunmuştur.

## Başlangıçta öğrenilecek kavramlar
Örnek: bir sensörün tek ölçümü. Kayıt/oturum: aynı fiziksel deneyin sürekliliği. Pencere: örneğin dört saniyelik ölçüm grubu. Özellik: pencerenin RMS gibi özeti. Eğitim: normal davranış parametrelerini öğrenme. Kalibrasyon: ayrı veride alarm eşiğini belirleme. Test: kararlar kilitlendikten sonra performansı ölçme. Çıkarım: yeni pencereye öğrenilmiş modeli uygulama. Anomali: referanstan sapma; otomatik olarak belirli bir arıza değildir.

## Okuma sırası ve yürütme
Önce 01 aşamalar, 02 veri düzeni, 03 kaynak kararları, 04 sözleşme, 05 kalite ve 06 ayrım. Sonra 07 sinyal, 08 model, 09 profil, 10 saha, 11 ölçüm, 12 entegrasyon, 13 senaryolar, 14 sürüm ve 15 görevler. 16 şablonlar her aşamada doldurulur. 17 kanıtlar belirsizlikleri izler.

Bir aşamanın bittiği, metninin yazılmış olmasından anlaşılmaz. Üretilen kanıt dosyası, kontrol sonucu ve kabul kararı birlikte gerekir. Tek kişi çalışırken de geliştirme ve test incelemesini ayrı oturumlarda yapmak faydalıdır; bu bağımsız insan denetimi yerine geçmez.

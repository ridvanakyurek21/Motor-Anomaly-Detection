# İlk dış veri deneyi — 18 Ekim 2026

Durum: çalışan araştırma deneyi. Ürün doğrulaması, bağımsız fiziksel motor veya
yeni kusur örneğine genelleme kanıtı değildir. Sonuçtan sonra eşik ayarlanmadı.

Kaynak: Robertas Ūselis, OpenBLDCData (2026), CC BY 4.0,
commit `1ce35456f83be8f36aec183ab19d6e6e46603023`.
Altı CSV toplam 63.789.844 bayt; kaynak Git blob hash'leri, SHA256 ve boyutları
doğrulandı. CSV dosyaları değiştirilmedi; analizde ön rulman üç ekseni tipik
ölçekle g'ye çevrildi, causal FIR/100 Hz ve dört saniyelik özellikler üretildi.
Elektrik kanalları okuyucuda var; bu modelde kullanılmadı.

## Sabit deney düzeni

- Sağlıklı `healthy11`: referans eğitimi, 19 pencere.
- Sağlıklı `healthy20`: eşik kalibrasyonu, 65 pencere.
- `healthy30`, `misalignment30`, `front_ball30`: test, sırasıyla 55/19/20 pencere.
- `misalignment10_SF`: sensör arızası etiketli karantina; eğitime veya motor
  anomali başarısına katılmadı. Bu etiketin varlığı, kalite algoritmasının drift'i
  otomatik bulduğunun kanıtı değildir.

Motor grup prefix'leri iki tarafa karışmadı; kimlik açıklaması tutarsız olduğu
için bu düzen "provisional prefix holdout" olarak raporlandı. Fiziksel motor
eşlemesi kesinleştirilmeden yeni motor başarı oranı verilmeyecek.

Tüm model kayıtları 500 RPM setpoint, 19 mA fren ayarı ve laboratuvar beslemesi.
19 mA motor akımı değildir. Gerçek örnekleme medyanı 1000 Hz; kaynak sensör
ayarındaki 2 kHz ODR dosyanın gerçek kayıt hızı olarak kullanılmadı.

## Gözlenen sonuçlar

| Test kaydı | Karar verilen süre | Coverage | Alarm olayları | Yorum |
|---|---:|---:|---:|---|
| healthy30 | 220 s / 222.798 s | 0.9874 | 0 | Çok kısa normal gözlem; uzun süreli yanlış alarm kanıtı değil. |
| misalignment30 | 76 s / 79.949 s | 0.9506 | 0 | Kaynakta hizasızlık etiketli kayıtta bu baseline alarm üretmedi. |
| front_ball30 | 80 s / 83.906 s | 0.9534 | 1 | Kaynakta ön rulman kusuru etiketli kayıtta alarm üretti; kesin teşhis değil. |

Normal karar süresi 0.06111 saat; bu kısa sürede gözlenen yanlış alarm/saat 0.
İki anomalili kayıt epizodundan birinde alarm var. Bunlar bağımsız iki gerçek
arıza başlangıcı değildir; recall yüzdesi olarak raporlanmaz.

`fault_onset_recall`, onset gecikmesi P50/P95 alanları `null`: dosyalarda gerçek
başlangıç zamanı yok. Kayıt başından ilk uyarı süresi ayrı alandır ve fiziksel
arızanın oluşmasından itibaren gecikme diye yorumlanmaz. Filtre ısınması, karar
sürekliliği ve eksik kuyruk pencereleri coverage paydasında korunur.

## Yerel entegrasyon

Mevcut SQLite'dan tutarlı backup snapshot'ı alındı; kaynak salt okunur açıldı.
584174 örnek, 25 sensör/boot akışı ortak Record/Point yapısından geçirildi.
Sağlık etiketi `unknown` kaldı. Bu BLDC modeli yerel kayıtlar için
`unsupported_condition` döndürdü; başka aile/montaj/kalibrasyona otomatik aktarılmadı.
UART portu açılmadı; kaynak DB, commit/ACK sınırları değiştirilmedi.

## Doğrulama

AI sınır testleri: 10 geçti. Mevcut API/SDK host regresyonu: 11 geçti; sahte
cihaz/simülasyon ve portable C kullanıldı, gerçek donanım testi değildi.
Firmware yükleme, ARM veya gerçek motor hareketi yapılmadı.

İki ayrı çıktı dizininde tekrar üretim: kayıt metadata, split, kalite, özellik,
model, evaluation ve reproduction JSON dosyaları birebir aynı hash'e sahip.
Kanıt: `results/openbldc-pilot-v1/verification.json`.

## Sonraki somut kapı

Önce OpenBLDC motor kimliği eşlemesi kesinleşmeli. Bu deneyin test sonuçları
artık görüldüğünden sonraki model seçimi için yeni koşul/oturum dosyaları ayrı
kilitli test olarak seçilmeli. Sonra telefon kaynağından küçük ikinci domain
örneği alınmalı; profil var/yok ve sağlıklı referansla uyarlama ayrı deneyler
olmalı. Hizasızlık kaçırmasını, mevcut testte eşik düşürerek örtmeyeceğiz.

Uygulama: [IMPLEMENTATION_TR.md](IMPLEMENTATION_TR.md).
Kaynak kapıları: [SOURCES_TR.md](SOURCES_TR.md).
Makine çıktısı: [evaluation.json](results/openbldc-pilot-v1/evaluation.json).

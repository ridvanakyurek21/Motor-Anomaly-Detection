# Modelleri nasıl oluşturacağız?

[Doküman haritasına dön](../README.md) · Plan sürümü 1 · 18 Ekim 2026

## Öğrenmenin somut karşılığı
İlk model sağlıklı pencere özelliklerinin merkezini ve değişkenliğini öğrenir. Yeni pencerenin bu dağılımdan sapmasını ölçer. Profil parametreleri bunu yönlendirir; marka ismini okuyup fizik öğrenmez. Hata etiketleri varsa ayrı bir sınıflandırıcı araştırılabilir; aynı iş değildir.

## Deney merdiveni
| Deney | Amaç | Karşılaştırma ve durma koşulu |
|---|---|---|
| E00 | Sadece quality/rejim/coverage | Hatalı ölçümü normal diye göstermiyor mu? |
| E01 | Sabit açıklanabilir özellik eşiği ve pilot medyan/MAD | İlk gerçek referans; diğer modellerin geçmesi gereken taban |
| E02 | Hız/yük koşuluna bağlı robust referans | Aynı alarm bütçesinde E01'den fayda; seyrek koşulda çekimser |
| E03 | Akım veya sıcaklık beklenen değer modeli + artık skoru | Fiziksel anlam ve zaman ufku; gelecek veri kullanılmıyor |
| E04 | Isolation Forest veya uygun tek sınıf yöntem | Ölçekleme ve örnek bağımlılığı kontrollü; skor olasılık değildir |
| E05 | Dal skorlarının kalibre edilmiş geç füzyonu | En iyi tek dala karşı katkı, eksik sensör deneyleri |
| E06 | Yeterli bağımsız veri olursa 1D CNN/autoencoder | Aynı split ve kaynak bütçesinde basit modelden güvenilir üstünlük |
| E07 | Kanıtlı etiketlerle arıza sınıflandırma | Kimlik/arıza karışması yok; bilinmeyen arıza için çekimserlik |

Hepsini uygulamak zorunlu değildir. E02 hedefi karşılıyorsa E06 beklenmeden ilk sürüm biter. Sinir ağı çok dosya var diye gerekli olmaz. Autoencoder anomaliyi de iyi yeniden kurabilir; düşük rekonstrüksiyon hatası sağlıklı garantisi değildir.

## Eğitim işlemi
Sabit manifest/config → eğitim verisinden dönüşümler → normal referans/model → geliştirme kıyası → seçilen modelin bağımsız kalibrasyonu → kilitli test → model kartı. Araştırma modeli dış veride iyi olsa da yerel uyumluluk kapısından geçmeden STM32 skoru üretmez.

Medyan/MAD için robust sapma ölçeği ve sıfır-MAD tabanı açıkça saklanır. 1.4826 katsayısı normal dağılımla ilişkili bir ölçek düzeltmesidir; skorun Gaussian olmasını garanti etmez. Maksimum özellik sapması arttıkça özellik sayısı yanlış alarmı etkiler; eşik önceki üç özellikten yeni özellik kümesine taşınmaz.

Koşullu model hız/yük kutuları veya düşük karmaşıklıklı regresyon olabilir. Kutular az veri içerirse komşu koşulu körlemesine eşdeğer sayma; kapsam dışı. Sağlıklı örnek sayısı kadar bağımsız oturum, motor ve süre sayısı da raporlanır. Deneyde baskın kaynak milyonlarca pencereyle tüm kaybı belirlemesin: source/run ağırlıkları geliştirmede gerekçelendirilir.

## Alarm politikası
Tek yüksek skor, uyarı adayıdır. Süreklilik, açma/kapama eşikleri, yeniden alarm birleşme aralığı ve sensör kaybında sıfırlama sürümlü config'tir. Pilot iki ardışık 4 s pencere kullanıyor; bunu bütün kusurlar için yeterli gecikme diye sunmayacağız. Çok dalın OR birleşimi yanlış alarmı artırabilir, AND birleşimi kaçırabilir; politika ayrı ölçülür.

## Açıklama
“Referansın aynı hız aralığında titreşim RMS artmış” ölçülebilir açıklamadır. “Rulman 3 gün içinde kırılır” bu modelin çıktısı olamaz. 0–100 görsel sapma ölçeği yapılırsa dönüşümü belirtilir; arıza olasılığı veya kalan sağlık yüzdesi adı verilmez. Bir sınıflandırıcının olasılığı da ayrı kalibrasyon ve hedef domain kanıtı ister.

# Sinyal hazırlama ve özellik planı

[Doküman haritasına dön](../README.md) · Plan sürümü 1 · 18 Ekim 2026

## Fiziksel eşdeğerlik
100 Hz kayıt ideal olarak 50 Hz altını temsil eder; gerçek kullanılabilir bant filtre ve edinim sistemiyle daha dardır. Yüksek hızlı dış veriyi alçak geçiren filtreyle 100 Hz'e indirmek ADXL345 montajını, gürültüsünü ve edinim zincirini taklit etmez. ADXL tarafında daha önce oluşmuş aliasing sonradan dijital filtreyle geri alınamaz. Düşük bant benchmark ile gerçek cihaz testi ayrı tutulur.

İlk pilot 35 Hz FIR ve 4 s penceredir. Bu gelecekte tüm sinyallerin zorunlu ayarı değildir. Hedef oran, geçiş bandı, stopband bastırma, gecikme ve ısınma her adapter raporunda ölçülür. `resample_poly` resmi belgeye göre FIR tabanlı yeniden örneklemedir; varsayılan çevrimdışı merkezleme davranışı doğrudan canlı causal yol diye sunulmaz. Canlıda geleceğe erişmeyen eşdeğer dönüşüm veya açıklanmış gecikme gerekir.

## Kanal bazlı iş akışı
| Dal | Başlangıç özellik adayları | Zaman ölçeği / sınır |
|---|---|---|
| Titreşim | Eksen ortalaması çıkarılmış RMS, tepe, fark enerjisi, bant enerjisi, gerekçeli kurtosis | 4 s başlangıç; 2/8 s yalnız geliştirmede kıyas; düşük RPM'de yeterli tur sayısı kontrol |
| Elektrik/hız | Ortalama ve değişkenlik I/V/RPM, hedefe göre hız hatası, koşula bağlı akım artığı | INA 10 Hz: düşük frekanslı davranış; PWM/komütasyon spektrumu vaadi yok |
| Termal | Prob-ortam farkı, robust eğim, çalışma süresi ve güç geçmişiyle beklenen sıcaklık artığı | Dakika ölçeği adayları; gerçek ısıl zaman sabiti veriden belirlenir |
| Füzyon | Her dalın skor, kalite, yaş ve kapsam bilgisi | Aynı fiziksel zaman aralığı; olmayan kanalı sıfırla doldurma yok |

RMS formülü ve birimi özellik sözlüğünde yazılır. Üç eksen enerji toplamı yön değişimine kısmen dayanıklıdır ancak farklı montajın fiziksel transferini ortadan kaldırmaz. Kurtosis küçük pencere ve impuls bozulmasında kararsız olabilir; faydası gösterilmeden zorunlu olmaz. FFT çözünürlüğü yaklaşık 1/pencere_s; pencere fonksiyonu ve enerji normalizasyonu kaydedilir. Hız değişirken sabit FFT çizgisi yorumu sınırlıdır. Order tracking için güvenilir mil açısı/devir ve yeterli örnekleme gerekir; mevcut 20 Hz hız bildirimi tek başına yüksek çözünürlüklü açı değildir.

## Çok hızlı sensörleri birleştirme
1 Hz ortam kanalını 100 Hz'e çoğaltmak 100 yeni ölçüm üretmez. Her özellik kendi doğal zamanında hesaplanır; füzyon kararında son geçerli özellik, yaşı ve izinli tazelik sınırı kullanılır. İleriye bakarak interpolasyon yok. Tazelik sınırı modül config'inde, ölçülen dinamiklere göre belirlenir.

Başlangıç/duruş/yön değişimi ve yük geçişi ayrı rejim etiketidir. İlk ürün yalnız kararlı rejimi destekleyebilir; bu süreler toplam coverage'dan gizlenmez. İleride geçiş modeli eklenirse kendi referansı ve testleri gerekir.

## Özellik kabulü
Sabit sinyal, bilinen sinüs, step, gap ve clipping testleri fiziksel hesap doğruluğunu sınar; sentetik fixture gerçek motor başarısı sayılmaz. Aynı gerçek kayıt batch ve chunk halinde işlenince özellikler açıklanmış sayısal tolerans içinde eşleşmeli. Chunk boyutu sonucu değiştirmemeli; beklenen warmup/tail kayıpları raporlanmalı.

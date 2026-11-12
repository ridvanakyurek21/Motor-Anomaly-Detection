# Eğitim, kalibrasyon ve testin ayrılması

[Doküman haritasına dön](../README.md) · Plan sürümü 1 · 18 Ekim 2026

## Önce iddia, sonra split
Aynı motorun ilerideki oturumu, yeni fiziksel motor, yeni kusurlu parça, yeni hız/yük ve yeni veri kaynağı farklı test sorularıdır. Her deney yalnız sınadığı soruya cevap verir. Bir kaynak holdout'u sensör, laboratuvar ve aile farklarını aynı anda içeriyorsa başarısızlığın tek nedenini açıklamaz.

1. Dosya ve semantik eşdeğer kayıtları grupla.
2. Aynı oturum, fiziksel motor, taşınan kusurlu bileşen ve türetilmiş kayıt bağlantılarından bağımlılık grafiği kur.
3. Sınanacak iddia için bölünmemesi gereken grupları belirle. Yeni kusur iddiasında aynı rulman örneği iki tarafa geçmez.
4. Bağlantılar bütün havuzu tek gruba çökertiyorsa rastgele pencere bölerek çözme. İddiayı aynı kurulumun sonraki oturumuna daralt veya yeni bağımsız veri edin.
5. Raw run listelerini hash'leriyle split manifestine yaz; sonra pencerele. Örtüşen pencereler aynı grupta kalır.

## Roller
| Rol | Kullanım |
|---|---|
| Train | Model merkezi/ölçek/temsil; normal-only modelde doğrulanmış normal kayıtlar |
| Development | Özellik, pencere, algoritma ve politika seçimi; group CV yalnız bu havuz içinde |
| Calibration | Son seçilmiş modelin eşiği ve önceden tanımlı alarm politikasının ayarı |
| Locked test | Tüm kararlar sabitken tek değerlendirme; sonraki ayarlar için kullanılırsa artık geliştirme verisi |
| Adaptation support | Yeni kurulumun açıkça izinli sağlıklı başlangıç oturumları |
| Adaptation query | Aynı yeni kurulumun sonraki ayrılmış değerlendirme oturumları |

Veri azsa beş yapay küçük parça zorlanmaz. Geliştirme havuzunda gruplanmış iç doğrulama ve dış holdout tasarlanır; eşik seçimi ve nihai ölçüm aynı oturumdan yapılmaz. Yeterli bağımsız grup yoksa yalnız keşif sonucu verilir. Sabit %80/20 pencere bölümü uygulanmaz.

## Adaptasyon testi
Yeni motorun destek verisiyle referans kurmak kişiselleştirme protokolünün izinli kısmıdır; “hiç veri görmeden yeni motora genelleme” değildir. Query'den ölçek, eşik, imputasyon veya bant seçimi öğrenilmez. Online geçmiş kullanımı varsa hangi zaman noktasına kadar erişim olduğu replay'de birebir uygulanır.

## Sızıntı kontrolleri
Tüm öğrenilen scaler/PCA/imputer/özellik seçimi yalnız ilgili train fold'unda fit edilir. Testteki toplam kayıt ortalamasıyla normalize etmek canlı geleceği kullanabilir. Filtre durumu train'den test'e taşınmaz. Aynı ölçümün CSV/MAT hali ve pilot/büyük havuz kopyası eşleştirilir. Fiziksel kimliği bilinmeyen dosyalar “yeni motor” testini geçerli kılamaz.

Mevcut pilot testi görülmüştür; misalignment kaydına bakıp eşik düşürdükten sonra aynı testte başarı ilan edilmez. Yeni kapalı test oluşturulur. Test erişim kaydı, experiment_id ve değişiklik nedeni tutulur. Bu disiplin için ayrı sunucu şart değildir; küçük projede kilitli manifest ve disiplinli kayıt yeterli başlangıçtır.

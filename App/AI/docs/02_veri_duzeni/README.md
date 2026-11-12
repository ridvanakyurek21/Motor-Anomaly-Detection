# Dosyalardan eğitim verisine güvenilir düzen

[Doküman haritasına dön](../README.md) · Plan sürümü 1 · 18 Ekim 2026

## Var olan düzen korunacak
`datasheet/datasets/` indirilmiş kaynakların özgün dosya alanıdır. `source_metadata/` sağlayıcı kanıtıdır. `catalog/` indirme envanteridir; eğitim manifesti değildir. `App/Data/` gerçek cihaz kaydıdır. `App/AI/datasets/openbldc/` mevcut pilotun sabit küçük kopyasıdır; büyük OpenBLDC havuzuyla aynı ölçümler olabilir. Bu kopyalar ayrı örnek sayılmaz.

Bu roadmap ham dosyaları yeniden adlandırmaz, açmaz, silmez veya dönüştürmez. Sonraki veri hazırlama işi türetilmiş alanlarda yürütülür. Özgün dosya adları deney anlamı taşıyabilir; güzel isim ihtiyacı manifest alias alanıyla karşılanır.

## Planlanan türetilmiş düzen
| Yol | İçerik ve yeniden üretim |
|---|---|
| `App/AI/work/manifests/` | Kaynak, dosya hash, kayıt, etiket ve bağımlılık tabloları |
| `App/AI/work/extracted/<source>/<archive_sha>/` | Seçilmiş arşiv üyeleri; kaynak hash'e bağlı, tekrar çıkarılabilir |
| `App/AI/work/normalized/<schema>/<source>/<run>/` | Birimleri ve zamanları açıklanmış türetilmiş kayıt |
| `App/AI/work/splits/<split_id>/` | Kilitli train/dev/calibration/test/adaptation listeleri |
| `App/AI/work/features/<feature_schema>/<split_id>/` | Özellikler ve kalite maskeleri; kayıt/pencere kimliği korunur |
| `App/AI/experiments/<experiment_id>/` | Config, ortam, log, metrik, model kartı, kullanılan hash'ler |
| `App/AI/releases/<version>/` | Kabul edilmiş paket; araştırma çıktısından ayrı |
| `App/AI/installations/<installation_id>/` | Sürümlü profil, kalibrasyon ve referans; kimlik bilgileri kontrollü |

Bu dizinler henüz eğitim çıktısıyla doldurulmadı. Şema ve adapter işinde oluşturulacak. Büyük türetilmiş tablolar için Parquet bir adaydır; ilk küçük adapter bağımlılık gerektirmeyen biçimle de doğrulanabilir. Kullanılan kütüphane sürümü sabitlenir. Tek dev CSV veya bütün kaynakları RAM'e yükleme yok.

## Kabul işlemi, dosya başına
1. Kuyruktaki source/version/path ile dosya eşleşmesini kontrol et. `.partial`, HTTP hata JSON'u, HTML, Git LFS pointer ve sıfır bayt dosyayı veri kabul etme.
2. Tam dosya SHA-256 hesapla; varsa sağlayıcı hash'iyle karşılaştır. Kendi hesapladığımız hash gelecek değişimi yakalar, sağlayıcı özgünlüğünü tek başına kanıtlamaz.
3. Arşiv üye listesini çıkar; mutlak yol, `..`, alan dışına link, çakışan ad ve beklenmedik açılım boyutunu reddet. Kaynak içindeki kodu çalıştırma.
4. Seçilecek üyelerde gerçek okuma/CRC kontrolü yap. Tam arşiv taranmadıysa `partial_validation` yaz. Çok parçalı arşivde gerekli tüm parçalar olmadan çıkarma yapma.
5. Baş/orta/son kayıt ve anormal görünen dosyalardan örnekle; alan, birim, zaman, boyut ve etiket eşlemesini doğrula. Örnekleme bütün dosyaların geçerli olduğunu kanıtlamaz.
6. Aynı byte hash'i ve MAT/CSV gibi aynı deney farklı temsilini ayrı düzeylerde saptayıp `equivalence_group` kaydet. Ham kopyayı silmeden eğitimde tek temsil seç.
7. Manifesti geçici dosyaya yaz, doğrula, atomik yeniden adlandır; yarım çıktı için completion işareti yazma.

## Alan, RAM ve kesinti
Çıkarmadan önce arşivde bildirilen toplam açılım boyutu, seçilmiş üye boyutu ve boş alan ölçülür; en büyük geçici işlem + yeni çıktı + ölçülmüş büyüme payı ayrılır. Sıkıştırılmış GB'tan açılmış GB tahmin edilip garanti verilmez. İlk iş tek worker, chunk okuma, CPU/RAM/disk ölçümü; sonra artırılır. Önceki PC donması nedeniyle otomatik 20 worker yok.

Cache anahtarı raw hash + adapter sürümü + şema + filtre/özellik config hash olmalı. Bunlardan biri değişirse eski cache geçersizdir. Silinebilecek cache ile korunacak manifest, etiket ve release açıkça ayrılır. Ham veri ancak doğrulanmış bağımsız yedek ve açık temizlik kararıyla silinir. Sadece yeniden indirilebilir olması yedek değildir.

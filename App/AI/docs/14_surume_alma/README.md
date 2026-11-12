# Tekrar üretim, paketleme ve bakım

[Doküman haritasına dön](../README.md) · Plan sürümü 1 · 18 Ekim 2026

## Deney paketi
Her deney: config.json, environment sürümleri, code hash/commit, manifest hashes, split_id, feature_schema, random seeds, model artifact, metrics.json, exclusions.json, model_card.md ve run log. Git yoksa kullanılan kod dosyalarının hash listesi alınır; var olmayan commit uydurulmaz. Seed tek başına tüm donanımlarda bit düzeyi eşitlik garantisi değildir; toleranslar belirtilir.

Mevcut pilot JSON model kolay denetlenebilir. Gelecek model biçimi güvenilir yerel çıktı olmalı; internetten alınan pickle/joblib dosyasını körlemesine açma. Model paketinde hash ve şema kontrolü, beklenen dosya listesi ve sürüm uyumu gerekir.

## Sürüm ayrımları
source version, normalized schema, feature schema, model version, alarm policy, profile revision, calibration revision ve reference version ayrıdır. Özellik sırası veya birimi değişirse eski model aynı dosya adıyla çalıştırılmaz. Model kartı desteklenen sensörleri ve mevcut sınırları taşır.

## Yayın yolu
Araştırma → replay adayı → gölge çalışma → dar kapsamlı kullanıcı sürümü. Her geçiş kayıtlı kabul raporuyla olur. Gölge çalışma kontrol eylemi üretmez. Yeni paket önce eskiyle aynı kayıt üzerinde karşılaştırılır; canary kurulumda izlenir; geri dönüş paketi korunur. Model downgrade ile reference uyumsuzsa ikisi birlikte uyumlu sürüme alınır.

## İzleme
Günlük/oturum bazında coverage, kalite hata oranı, kapsam dışı süre, skor dağılımı, alarm sayısı, reference yaşı ve işlem gecikmesi. Drift yalnız dağılım değişimi uyarısıdır; otomatik yeni normal değildir. Bakım geri bildirimi anotasyon olarak tutulur; tek kullanıcı “alarm yanlış” demesi tüm benzer alarmları eğitime normal yapmaz.

## Bitiş tanımı
P7 için: scope ve destek tablosu tamam, kabul hedefleri doldurulmuş/geçilmiş, yeniden üretim mümkün, sürümlü profil/reference çalışıyor, UI belirsizliği doğru gösteriyor, replay/canlı ve recovery doğrulanmış, veri kaydı etkilenmiyor, sınırlamalar belgeli. Gerçek arıza kanıtı yoksa ürün adı ve açıklaması sapma izlemeyle sınırlı. Sürekli geliştirme açık olabilir ama bu sınırlı sürümün kabulü nettir.

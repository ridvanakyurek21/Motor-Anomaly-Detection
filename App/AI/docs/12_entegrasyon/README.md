# PC, mobil profil ve canlı AI mimarisi

[Doküman haritasına dön](../README.md) · Plan sürümü 1 · 18 Ekim 2026

## Mevcut sözleşme
STM32 → tek DeviceClient/UART sahibi → SQLite commit → STORED_ACK. AI bu zincirin sahipliğini devralmaz; ikinci seri port açmaz. API v1.1 alan anlamları değişmez. SDK poll en geç 100 ms aralıkla çağrılmalı; heartbeat sınırı 500 ms. Bunlar kullanıcı arayüzü ve eğitimden bağımsız tutulur.

## Planlanan bileşenler
| Bileşen | Sorumluluk |
|---|---|
| Acquisition service | Var olan SDK ve kayıt sürekliliği |
| AI worker | Commit edilmiş örnekleri cursor ile al, kalite/rejim/özellik/çıkarım |
| Profile/reference store | Revizyon, geçerlilik zamanları ve uyumluluk |
| Prediction store | Karar, kanıt penceresi, model/reference/config hash ve neden |
| Backend API | Mobil profil ve sonuç; sürümlü doğrulama |
| Mobil/UI | Kullanıcı girdisi, kanıtlı durum, veri tazeliği; motor kontrolünden ayrı |

Bu servisler henüz tamamlanmış uygulama değildir. İlk canlı sürümde AI ayrı süreçte, salt okunur kısa DB sorguları veya commit sonrası sınırlı kuyrukla çalışabilir. Hangisi seçilirse canlı SQLite kilit ve büyüme etkisi ölçülür. Büyük snapshot işi kayıt döngüsünde yapılmaz.

## Cursor, tazelik ve yeniden başlama
Ham kaydın kimliği device_uid/boot/record; AI çıktısı ayrıca window_id, model_version, reference_version içerir. Cursor yalnız çıkarım ve sonuç yazımı tutarlı tamamlandıktan sonra ilerler. Tekrarlanan işlem idempotent olmalı. Reset yeni filtre durumu ve warmup doğurur. Tarihsel backlog canlı alarm gibi gösterilmez; acquisition time ve processed_at ayrı tutulur.

## Sonuç örneğinin alanları
prediction_id, installation_id, motor_id, profile_revision, model_version, reference_version, schema_version, window_start/end, available_at, produced_at, data_state, applicability, motor_state, raw_score, threshold, reasons, valid_channels, coverage, source_record_range. `confidence` kullanılacaksa neyin güveni olduğu açıklanır; varsayılan rastgele yüzde yok.

## Hata ve yük yönetimi
AI çökerse acquisition devam eder; durum AI unavailable olur. Kuyruk sınırlıdır; dolunca ham veriyi kaybetmeden DB replay veya açıklanmış skip/gap politikası uygulanır. Disk dolduğunda gateway commit yapamazsa başarılı STORED_ACK gönderilmez; AI bunu düzeltmek için sahte ACK üretmez. Uygulama yeniden başlarken stale prediction yeşil gösterilmez.

## UI davranışı
Normal: yalnız desteklenen ve taze veri aralığı için. Sapma: hangi dal, hangi koşula göre, ne kadar süredir. Ölçüm sorunu: veri neden güvenilir değil. Öğrenme/kurulum: hangi koşullar eksik. Desteklenmiyor: aile/kanal/örnekleme nedeni. Kullanıcı profili düzenlediğinde etkili tarih görünür ve eski referans gerektiğinde askıya alınır.

Sohbet modeli eklenirse yalnız sayısal modelin kanıt ve kapsamını açıklar. Metinden arıza etiketi uyduramaz, referansı onaysız güncelleyemez, motor hareket komutu vermez. İlk AI teslimi için sohbet modeli veya internet bağlantısı gerekli değildir.

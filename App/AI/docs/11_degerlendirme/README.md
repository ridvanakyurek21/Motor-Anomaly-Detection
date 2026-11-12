# Başarı ölçümü ve sürüm kabulü

[Doküman haritasına dön](../README.md) · Plan sürümü 1 · 18 Ekim 2026

## Önceden sabitlenecek kabul sözleşmesi
P0/P3'te scope_id bazında şu alanlar doldurulur: false_alarm_events_per_hour_max, coverage_min, supported_regimes, fault_classes_if_claimed, recall_min_if_claimed, delay_limit_if_onset_known, processing_latency_p95_max, memory_max, minimum_independent_sessions/assets. Bu sayılar ölçülmüş kullanım gereksinimi ve yanlış alarm/kaçırma maliyetiyle seçilir. Henüz belirlenmemiş alan `TBD` ise ürün kabulü yapılamaz; rastgele %95 doğruluk hedefi yazılmaz.

## Metrikler
| Ölçüm | Pay/payda ve yorum |
|---|---|
| Yanlış alarm olayı/saat | Önceden tanımlı birleşme politikasıyla alarm olayları / doğrulanmış normal karar saati; toplam normal saati de göster |
| Alarmda geçirilen süre | Normal süreçte alarm aktif saniye / normal değerlendirilmiş saniye |
| Olay yakalama | Etiketi doğrulanmış uygun olaylardan yakalananlar; kaçırmalar ve hariç tutulanlar birlikte |
| Gecikme | Gerçek onset biliniyorsa onset→ilk uyarı; bilinmiyorsa hesaplanmaz |
| Coverage | Karar verilen süre / tüm izlenen süre; ayrıca desteklenen koşul süresi paydası |
| Çekimserlik | Kalite, koşul dışı ve referans eksikliği nedenleri ayrı |
| Kaynak maliyeti | CPU, RAM tepe, disk büyümesi, p50/p95/p99 işlem ve uçtan uca gecikme |
| Sınıflandırma varsa | Sınıf başına precision/recall, confusion matrix, class support; macro özet |

Accuracy dengesiz normal veride yanıltıcıdır. ROC-AUC varsa operasyonel eşik ve olay metriklerinin yerine geçmez. Tek olayın binlerce penceresi binlerce bağımsız başarı değildir. Sıfır alarm görülen kısa sürede yanlış alarm olasılığı sıfır ilan edilmez.

## Belirsizlik ve örnek sayısı
Motor/oturum/kusur bağımsızlığı düzeyinde bootstrap veya uygun güven aralığı planlanır; pencere bootstrap ile yapay kesinlik yok. Az bağımsız grup varsa aralık da güvenilir olmayabilir, ham sayılar ve sınır açık yazılır.

Planlama örneği: sabit Poisson alarm süreci varsayımı altında sıfır olay ve T saat gözlemde tek taraflı yaklaşık %95 üst hız sınırı 2.996/T olur. Bu matematiksel örnek gerçek alarmların bağımsız/sabit hızlı olduğunu kanıtlamaz. 0.1 olay/saat üst sınırı için bu varsayımda yaklaşık 30 saat sıfır olay gerekir; farklı yük/gün/motor kapsama gereği devam eder. Pilotun 220 saniyesi bu kanıtı vermez.

## Zorunlu kıyaslar
Normal sabit yük, normal yük geçişi, yeni hız, farklı ortam, yeni montaj, sensör eksikliği, reset, stale veri, kaynak dışı motor. Her biri aynı sonucu beklemez: kapsam dışına çekimserlik doğru sonuç olabilir. Bunun coverage maliyeti ayrıca görünür.

Profile yok/var; reference yok/var; titreşim tek/elektrik tek/termal tek/füzyon; kaynak içi/yeni kaynak; tam bant/düşük bant. Gereksiz kombinasyon patlaması yok; her deney bir hipotezi sınar. Kayıp model denemeleri de deney günlüğünde tutulur.

## P7 kabul kontrolü
- Tüm iddialar için karşılık gelen kilitli test ve kapsam var.
- Gereksinim metrikleri ve bağımsız kanıt miktarı geçiyor; TBD yok.
- Tüm eleme nedenleri ve kaçırmalar açıklanmış; test sonrası ayar yok.
- Canlı/replay eşliği, reset ve geri dönüş geçiyor; veri kayıt yolu bozulmuyor.
- Sağlık yüzdesi/RUL gibi desteklenmeyen UI iddiası yok.
- Kapsam dışı aileler açıkça desteklenmiyor; araştırma sonuçları ürün kanıtından ayrılıyor.

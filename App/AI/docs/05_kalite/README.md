# Ölçüm kalitesi ve kullanılabilirlik

[Doküman haritasına dön](../README.md) · Plan sürümü 1 · 18 Ekim 2026

## Motor skoru öncesindeki karar
Akışın mevcut olması → kanal anlamının bilinmesi → fiziksel kalibrasyon → zaman/örnek kalitesi → koşul uyumluluğu → yeterli referans → motor skoru. İlk basamakta sorun varken düşük anomali skoru “normal” sayılmaz.

| Kontrol | Nasıl ölçülür | İşlem |
|---|---|---|
| Sensör status/flags | Ham API alanları korunur | Hatalı örnek motor özelliğine girmez; neden raporlanır |
| Gerçek hız | Pozitif zaman farkı dağılımı, sequence boşlukları | Nominal ve ölçülen hız ayrı; jitter toleransı modüle özel |
| Reset/taşma | boot ve sayaç kapsamı | Yeni segment; eski filtre ve pencere sürdürülmez |
| Doygunluk | Bilinen ADC/sensör sınırına yığılma | Ölçüm aralığı sorunu; büyüklük olduğundan küçük görünebilir |
| Sabitlenme | Değişmeyen bit dizisi ve diğer kanallarla bağlam | Tek başına duran motor ile sensör arızasını karıştırma |
| Eksiklik | Süre ve sayı, en uzun gap | Uzun gapte filtre/özellik durumunu sıfırla; karar kapsamını azalt |
| Zaman tahmini | API flag ve alım/cihaz zamanı | Kesin senkron özellikleri kapat veya belirsizliği raporla |
| Kalibrasyon | Tarihli referans ve ayar revizyonu | Geçersizse fiziksel kıyas engellenir |

Pilotun 1.5× örnek aralığı, 30 ms boşluk ve benzeri sabitleri tüm kaynaklar için kabul standardı değildir. Şema ve modül bazlı config'e taşınması planlanır; seçim geliştirme verisinde ölçülüp sabitlenir. Kalite kuralları arızalı sinyalleri sistematik silerek performansı yapay artırmamalıdır; elenen healthy/anomalous süreler ayrı raporlanır.

## Yerel kalibrasyon işleri
ADXL: range/full-resolution, eksen ve montaj kaydı; durağan farklı yönlerde offset/scale kontrolü, dinamik bant kanıtı ayrıca. INA: shunt gerçek değeri/ölçüm yeri, ofset ve bilinen akımla karşılaştırma; güç alanının bağımsız sensör olmadığını koru. NTC: referans termometre, temas ve gecikme; BME: ortam yerleşimi. Encoder: bağımsız devir karşılaştırması, x4 sayım ve ölçülen mil; redüktör oranı yoksa motor mili RPM üretme.

## Gelecek sonuç sözleşmesi
`data_state`: ok/degraded/unavailable; `applicability`: supported/unsupported/insufficient_reference; `motor_state`: normal/deviation/undetermined. Bu ayrım tek bir yeşil/kırmızı sayıya indirgenmez. Planlanan birleşik şema mevcut profiles.py dönüş değerlerinin yerine uygulandığında sürüm geçişi gerektirir.

Sensör hatası ile motor arızasını fiziksel olarak kesin ayırmak her durumda mümkün değildir. Açıklama “ölçüm güvenilir değil” olabilir; “sensör kesin bozuk” iddiası için ek kanıt gerekir. Coverage hem toplam zaman hem desteklenen zaman üzerinden ayrı gösterilir.

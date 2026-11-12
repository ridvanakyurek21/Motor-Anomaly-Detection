# Kaynaklar, doğruluk kontrolü ve açık sorular

[Doküman haritasına dön](../README.md) · Plan sürümü 1 · 18 Ekim 2026

## Yerel birincil kanıt
- `App/AI/model.py`, `readers.py`, `schema.py`, `profiles.py`: mevcut pilot davranışı.
- `App/AI/RESULTS_TR.md` ve `results/openbldc-pilot-v1/`: pilotun ölçülmüş sonucu ve sınırları.
- `App/PC/README.md`, `App/API_V1.md`, `App/Data/README.md`: iletişim ve kayıt sözleşmesi.
- `App/Evidence/README.md`: fiziksel kalibrasyon ve I2C açıkları.
- `datasheet/catalog/local_inventory.json`: 2026-10-18 16:18 UTC dosya sayım anlık görüntüsü.
- `datasheet/catalog/sources.json` ve kaynak `source_metadata/`: indirilen sürüm/URL kanıtı; içerik doğruluğunun yerine geçmez.

## Bu turda başvurulan teknik birincil belgeler
18 Ekim 2026 erişimi. Bunlar bütün kaynak veri kümelerinin yeniden denetlendiği anlamına gelmez.

1. [scikit-learn veri sızıntısı rehberi](https://scikit-learn.org/stable/common_pitfalls.html): öğrenilen ön işlemlerin yalnız train üzerinde fit edilmesi ve test bilgisinin karar seçiminde kullanılmaması.
2. [scikit-learn çapraz doğrulama](https://scikit-learn.org/stable/modules/cross_validation.html): bağımlı gruplar ve zamansal veriler için uygun ayrım yaklaşımı.
3. [SciPy resample_poly](https://docs.scipy.org/doc/scipy/reference/generated/scipy.signal.resample_poly.html): FIR tabanlı yeniden örnekleme ve sınır davranışı. Bu API'yi doğrudan gerçek zamanlı causal çözüm ilan etmiyoruz.

Bu belgeler yöntemsel dar noktaları destekler. P0–P8 sırası, görev listesi, profil yaşam döngüsü ve kaynak kullanım kararları projenin yerel kanıtına dayalı mühendislik önerileridir; dış kaynaktan alınmış başarı garantileri değildir.

## Çelişki ve açık sorular kaydı
| ID | Açık konu | Çözüm işi / kapalı iddia |
|---|---|---|
| U01 | OpenBLDC prefix ile fiziksel motor eşlemesi tutarsız | T03; bağımsız motor başarısı kapalı |
| U02 | Eski KAIST rgn5brrgrn v2 açıklaması; indirilen v5 | P1 metadata ve ham alan incelemesi; v2 özelliklerini v5'e otomatik taşıma yok |
| U03 | Eski Sofia v12; indirilen v13 | Senkronizasyon/birim değişikliklerini doğrula; füzyon kapalı |
| U04 | UOttawa sağlıklı motor sayısı önceki belgelerde kesin/değil farklı | Özgün protokol ve asset×health tablosu; bağımsızlık iddiası bekler |
| U05 | CARTIF lisans/oturum ve termal zaman eşlemesi | Kaynak kartı; doğrulanana kadar ürün eğitimi kapalı |
| U06 | Elektrik/termal tüm kaynakların gerçek ölçüm yerleri | Adapter kabulü; aynı birim eşdeğer kanal sayılmaz |
| U07 | Yerel sensör kalibrasyonu ve I2C recovery | Donanım kanıtı; AI bunu düzelmiş varsaymaz |
| U08 | Profil kabul hedefleri ve uygulama alarm maliyeti | T01/P3; sayısal ürün hedefleri henüz TBD |
| U09 | Dış kaynakların tamamında bütünlük ve lisans kapsamı | Kaynak başına P1; indirme tamamlandı göstergesi yeterli değil |
| U10 | Gerçek saha arıza/onset kanıtı | Toplama protokolü; recall/RUL iddiası kapalı |

## Doğruluk ilkesi
Her ayrıntının bugün kesin doğru olduğunu garanti etmek mümkün değildir; bilinmeyen veri özellikleri ve gelecekteki performans deney gerektirir. Bu plan yanlış yolu erken yakalamak için kanıt kapıları, durma kararları, sürüm farkları ve test ayrımını somutlaştırır. Yeni kanıt önce ilgili kaynak kartını, ardından etkilenen plan ve deneyleri günceller. Eski sonucu sessizce yeniden yazmaz.

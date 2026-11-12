# Ortak veri ve etiket sözleşmesi

[Doküman haritasına dön](../README.md) · Plan sürümü 1 · 18 Ekim 2026

## Mevcut şemaya yapılacak kontrollü ekler
`schema.py` şema 1 pilot içindir. Aşağıdakiler hedef şema 2 tasarımıdır; mevcut JSON'lar kendiliğinden bu alanları taşımıyor. Migration eski kaydı korur; bilinmeyen alanları uydurmaz. Bir run birçok kanal dosyasına yayılabilir; bir dosya birçok run içerebilir. Dosya kimliği ile deney kimliği ayrı tablolardır.

| Varlık | Zorunlu anlam |
|---|---|
| Source | source_id, version/commit, upstream_url, metadata_hash, license_evidence, kullanım kararı |
| File | relative_path, bytes, sha256, archive_parent/member, validation_status |
| Asset | fiziksel motor kimliği, family, evidence; bilinmiyorsa null ve conservative_group |
| Run | source'a bağlı benzersiz run_id, asset_id, session_id, setup_id, component_id, defect_instance_id, equivalence_group |
| Channel | quantity, unit, location, axes, calibration_id, acquisition/averaging settings, timestamp_origin |
| Quality | gaps, clipping, flatline, jitter, measured_rate, valid_exposure, reason_codes |
| Annotation | label, scope, interval, label_source, confidence_reason, reviewer, version |
| Window | run_id, start/end, available_at, feature_schema, mask, regime, split_id |

`null` bilinmiyor demektir; sıfır yük, sıfır akım veya sağlıklı anlamına gelmez. NaN/Inf dışa aktarılan JSON sayısı olamaz; eksiklik ayrı maske ile temsil edilir. Tüm birimler SI veya açıkça tanımlı g/RPM/degC; orijinal değer ve dönüşüm kanıtı korunur.

## Kimlik ve etiket
- `source_id:version:run_local_id` ile küresel benzersiz kimlik oluştur. Mevcut `run_id` yalnız dosya kökü ise çok kaynakta çakışabilir.
- Cihaz UID motor kimliği değildir; aynı karta yeni motor takılabilir. `motor_id`, `installation_id`, `mount_revision`, `sensor_config_revision` ayrılır.
- Sağlık: healthy / anomalous / unknown. Kusur türü ayrı alan; sensor_fault ayrı kalite etiketi. Bir kayıtta motor arızası ve sensör sorunu birlikte bulunabilir.
- Kaynakta “healthy” etiketi kaynak iddiasıdır; bizim yerel fiziksel sağlıklılık onayımız değildir. Etiket gerekçesi dosya adı, deney protokolü, bakım incelemesi gibi açıklanır.
- Arıza başlangıcı yoksa onset null; dosya başlangıcı onset yapılmaz. Run-to-failure verisinde gerçek son arıza ve sansürleme bilgisi olmadan RUL etiketi üretilmez.
- Farklı dosyalardaki tek tek kanallar ancak ortak run ve zaman kanıtıyla birleştirilir. Aynı RPM benzerliği senkronizasyon kanıtı değildir.

## Denetlenebilir veri zinciri
Her özellikten ham dosya hash'ine, arşiv üyesine ve kaynak metadata sürümüne geri gidilebilmeli. Etiket değişince önceki deney silinmez; yeni annotation sürümü ve split etkisi yazılır. Eğitim girdilerine asset_id, source adı, dosya adı, arıza etiketini kodlayan klasör ve test zamanı gibi kestirme kimlikler verilmez. Bunlar audit ve gruplama için tutulur.

## Adapter kabulü
Bilinen küçük gerçek örnekle satır/sütun sayısı, ilk/son zaman, birim ölçeği, etiket ve hash doğrulanır. Zaman tersliği, bozuk başlık, yanlış birim, eksik kanal, yinelenen run ve kaynak sürüm değişikliği açıklayıcı hatayla durmalıdır. Dosya adından regex etiket çıkarımı yalnız doğrulanmış sürüm formatına uygulanır; tanınmayan ad sessizce healthy olmaz.

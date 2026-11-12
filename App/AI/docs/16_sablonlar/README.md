# Doldurulacak kayıt şablonları

[Doküman haritasına dön](../README.md) · Plan sürümü 1 · 18 Ekim 2026

Aşağıdakiler boş şablondur; doldurulmadan kabul kanıtı değildir. `TBD` ve `null` bilinmeyenleri görünür bırakır.

## Kaynak kartı
```yaml
source_id: TBD
version_or_commit: TBD
raw_manifest_hash: TBD
upstream_url: TBD
license_evidence: TBD
use_decision: quarantine
physical_assets_known: null
identity_evidence: TBD
shared_components: TBD
channels_units_locations: TBD
sample_rates_measured: TBD
synchronization_evidence: TBD
labels_and_provenance: TBD
equivalent_representations: TBD
allowed_experiment_claims: TBD
blocked_claims: TBD
review_date: TBD
```

## Deney kartı
```yaml
experiment_id: TBD
hypothesis: TBD
scope_id: TBD
split_id_and_hash: TBD
independence_unit: TBD
train_sources: []
adaptation_support: []
locked_test_runs: []
feature_schema: TBD
model_config_hash: TBD
threshold_selection_protocol: TBD
alarm_event_definition: TBD
acceptance_targets: TBD
fit_only_on: train
observed_metrics: null
limitations: TBD
next_decision: TBD
```

## Kurulum kartı
```yaml
installation_id: TBD
motor_id: TBD
family_and_evidence: TBD
mount_revision: TBD
profile_revision: TBD
sensor_config_revision: TBD
calibration_ids: []
healthy_approval_reason: TBD
reference_run_ids: []
validation_run_ids: []
supported_conditions: []
reference_version: TBD
state: draft
change_history: []
```

## Model kartı
Amaç ve desteklenen kapsam; kullanılamayacak durumlar; veri kaynakları ve kullanım kayıtları; bağımsız motor/oturum/kusur sayıları; split ve preprocessing; algoritma ve eşik; gerçek sonuçlar ve belirsizlik; bilinen kaçırmalar; kalite/coverage; RAM/CPU/latency; sürüm/yeniden üretim; referans uyumluluğu; geri dönüş; inceleyen ve tarih.

## Karar kaydı
ID/tarih → problem → kanıt dosyaları → seçenekler → seçilen yol → neden → kapatılan iddialar → yeniden değerlendirme tetikleyicisi. Örnek: aynı kusurlu parça iki motorda kullanılmış; yeni motor holdout mümkündür ama yeni kusur örneği bağımsızlığı yoktur. Karar “kusur genellemesi ilan etme”, tetikleyici yeni bağımsız kusur verisidir.

## Sürüm kabul formu
Scope hash; gereksinim hedefleri; test manifest hash; testin ne zaman açıldığı; metrik raporu; geçmeyen/ölçülmeyen maddeler; canlı replay eşliği; rollback kanıtı; destek matrisi; publish kararı: research_only / limited_release / rejected. Bir boş zorunlu alan varken limited_release seçilmez.

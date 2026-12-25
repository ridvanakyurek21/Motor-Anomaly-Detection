# Anomali tespiti (aktif AI)

MotorScope'un canlı karar yolu **açıklanabilir istatistiksel normal davranış modeli +
fizik kurallarıdır**. Bu depoda üretim yolunda derin öğrenme veya sinir ağı ağırlığı yoktur.
Model parametreleri JSON istatistikleridir.

## Aktif model (v3.1 hibrit)

### Katman 1 — tek sınıflı normal davranış

- Kalibrasyon: değişken hız kademelerinde sağlıklı davranışın öğrenilmesi.
- Hız başına medyan/MAD; sağlıklı sürüklenmeden öğrenilmiş σ/τ prior'ı.
- Her 0,5 s'de robust z-skoru; `max|z| / τ` puanı; 3 tick kalıcılık.
- Tek yönlü toleranslar: soğuma/sakinleşme alarm değil; donma alarm.
- Hız değişiminde yalnız NTC/BME özellikleri izlenir.

Özellik seti: **17 tanımlı / 16 aktif** (enkoder devre dışıyken `enc_rpm` yok).

### Katman 2 — fizik kuralları

- Sensör/I2C arızası, NTC arızası, besleme düşmesi.
- Aşırı ısınma, ani ısınma, aşırı yük, dengesizlik (order-tracked 1× analizi).
- Gevşek montaj (mil tonu), titreşim artışı.
- Veri akışı nöbetçisi: ADXL hızı/GAP/gecikme, pencere yokluğu, kart retransmit.

## Neden bu yaklaşım?

- Sağlıklı veri dışında arıza etiketi gerekmez; az sayıda gerçek arıza oturumuyla öğrenilir.
- Her alarmın Türkçe nedeni ve bileşen katkısı vardır.
- Küçük model; CPU'da çalışır; ağırlık dosyası yönetimi ve eğitim ortamı gerektirmez.
- Aynı özellikler üzerinde farklı modellerle karşılaştırma yapılabilir.

## Sonuçlar (gerçek veri)

| Test | Sonuç | Açıklama |
|---|---:|---|
| Sentetik enjeksiyon | 112/112 | Sentetik; doğruluk oranı değil |
| Gerçek arıza kayıtları | 6/6 | Overload ve imbalance |
| Mekanik hedefler | 20/36 | 41 kayıtta hedef değerlendirmesi |
| Sağlıklı izleme | 6 çiftin 4'ü sıfır alarm | Healthy-09 bilinen enkoder kopması; healthy-03 açıklanamayan akım |

> Sentetik sonuçlar gerçek saha başarısı olarak sunulmaz. Veri azdır; farklı motor,
> montaj ve sıcaklıkta yeniden kalibrasyon gerekir.

## Eğitim verisi

- 28 oturum, 1.936 pencere; eğitim yalnız sağlıklı oturumlardan.
- 17/16 özellik; 0,5 s hızlı akış ve 10 s karar pencereleri.
- Etiketler DB'de değil; `sessions.json` içinde.

## Sınırlar

- 20/36 mekanik hedef: bazı hedefler ayırt edilemiyor.
- Az sayıda bağımsız motor/oturum; saha genellemesi kanıtlanmadı.
- Gevşek montaj yalnız simülatörde; gerçek gevşek-montaj kaydı yok.
- Fiziksel E-stop yok; AI kararı motoru tek başına güvenli kılmaz.
- Kalibrasyon ortamı değişince geçersiz olabilir.

## Kaynak kod

- `App/AI/fazd_v3/hybrid.py` — `Monitor`, özellikler, istatistiksel model, fizik kuralları
- `App/AI/fazd_v3/v31.py` — `Monitor31`, faz/darbe düzeltmeleri
- `App/AI/fazd_v3/core.py`, `order1x.py`, `vibtach.py`, `extra.py`
- `App/AI/features.py`, `timebase.py`, `commissioning.py`, `calibration_store.py`
- `App/AI/work/faz-d-v3/hybrid_prior.json` — aktif σ/τ prior'ı
- `App/Data/server-virtual-adxl/calibration.json` — örnek kalibrasyon

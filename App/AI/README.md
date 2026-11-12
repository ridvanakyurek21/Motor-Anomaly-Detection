## Motor-1 profili ve entegrasyon API'si —24 Ekim2026

[Çalıştırma, model ve veri sözleşmesi](service/README_TR.md).
336 öğrenme penceresi,184 kalibrasyon; ayrı kısa oturumda196 kapsam içi
pencerenin175'i eşik altında (%89,29 gözlenen referans kabulü).16 pencere
kapsam dışı. Etiketler insan tarafından sağlıklı onaylı değil; gerçek arıza
yakalama oranı ölçülmedi.12 yazılım testi ve HTTP/sentetik kontroller geçti.
Yerel API ve akış adaptörü hazır; fiziksel canlı entegrasyon ve saha kabulü yok.

# AI geliştirme sohbeti için başlangıç

## Son eğitim — çok kaynaklı koleksiyon, 22 Ekim 2026

[Deney ve kullanım raporu](work/collection-training-v1/README.md) ·
[Taşınabilir model paketi](releases/collection-models-2026-10-22.zip).
442 kayıt, bant başına 12.971 pencere, beş kaynak grubu ve 12 JSON model.
Tamamlanmış koleksiyon 41,316 GB; seçilmiş ölçüm yükü açılmış olarak 11,067 GB.
Bütün 50 GB ile eğitim yapılmadı. Kaynak-dışı 100 Hz testi: %94,2 arıza
 yakalama, %8,1 sağlıklıda alarmsızlık (TP358/FN22/TN5/FP57).
Genel doğruluk %82,1 olsa da yanlış alarm hedefi karşılanmadı; saha onayı yok.
12 yazılım testi geçti; iki toplu model JSON/sklearn çıktıları eşleşti.
RPM order-tracking, yerel sağlıklı kalibrasyon ve canlı donanım kabulü tamamlanmadı.

## Sabitlenen geliştirme yönü — 22 Ekim 2026

[Yöntem kararı, veri rolleri ve durma koşulları](docs/YONTEM_KARARI_20261022.md).
Ana yol: koşula duyarlı titreşim sinyal işleme + veriden öğrenme + doğrulanmış
yerel referans. Fizik/limit kontrolleri yardımcı; LLM alarm hakemi değil.
İlk kontrollü sınıflandırıcı ExtraTrees olarak sabit; önce referans uygulama ve
orijinal bant/hedef bant karşılaştırması. Yeni başarı veya saha onayı yok.

## Son deney — fizik tabanlı güç/devir, 22 Ekim 2026

[Fizik hipotezi, düzeltme ve gerçek sonuçlar](work/physics-monitor-calibrated-v1/README.md).
145 kayıt / 1,55 GB / 16,85 milyon ham satır yeniden okundu. 108 arızalı ve
37 sağlıklı kayıtta sağlıklı veriye uydurulan güç modeli TP8/FN100/TN35/FP2
(%7,4 yakalama, %94,6 sağlıklıda alarmsızlık) verdi. Güç+devir sürümü
%4,6 / %91,9 verdi. Arızalı etiketler model veya eşik eğitiminde kullanılmadı.
Bu aday arıza tespiti için yeterli değil; önceki modelin yerine geçirilmedi.
Nominal tork × yaklaşık yük yüzdesi yorumu 37 sağlıklı kaydın tümünde enerji
tutarlılığı kontrolünü geçmedi; tam fizik modeli diye sunulmadı. Düzeltme
yarı ampirik güç modeli olarak ayrıca saklandı. 15 yeni yazılım testi geçti.

## Güncel sonuç — 22 Ekim 2026

[38 konfigürasyon, geniş veri ve kişiselleştirme sonuçları](work/personal-monitor-v1/RESULTS_TR.md).
[Çalıştırma rehberi](work/personal-monitor-v1/README.md) ve
[çevrimdışı inceleme ekranı](work/personal-monitor-v1/dashboard.html).

145 kayıt / 4120 pencere hazırlandı; 9 sağlıklı referans dışında 136 hedef kayıt
kişiselleştirme deneyine girdi. Algoritma seçiminin dış grup sonucu %88,9 arıza
yakalama / %53,6 sağlıklıda alarmsızlık. Kaydedilen araştırma adayı kişisel enerji
özellikleri + ExtraTrees ve ayrı sağlıklı referans sapma başlığıdır. 264 yazılım
testi geçti; performans kabulü geçilmedi. Tam hazır saha modeli elde edilmedi.
Önceki modelin yerine otomatik geçirilmedi; canlı donanım entegrasyonu yok.

```bash
./App/AI/run_monitor.sh status
./App/AI/run_monitor.sh replay --threshold 50
```

## Son denetim: anomali puanı ve kontrol eşiği

[V1 tasarım hataları ve kontrollü düzeltme](work/two-stage-audit-v1/README.md).
Doğrulanmamış 30 puan eşiği, maksimumla puanlama ve aşırı katı ikinci kontrol
sağlıklı uyarılarını artırdı. Eğitimden eşik seçimiyle TP27/FN0/TN5/FP5 elde
edildi; eski sınıflandırıcının TN7/FP3 sonucunu geçmedi. Yeni aday onun yerine
konmadı. 231 yazılım testi geçti; saha başarısı veya ürün onayı yok.

## Güncel prototip: 0–100 skor ve ikinci kontrol

[İki aşamalı modelin sonuçları](work/two-stage-v1/RESULTS_TR.md) ve
[eşik ayarlı inceleme ekranı](work/two-stage-v1/dashboard.html).
27 yeni davranış testiyle toplam 225 test geçti. 30 eşikte 27/27 arıza ve
10/10 sağlıklı uyarı verdi; ana deneyde ikinci model hiçbir uyarıyı temizlemedi.
Arıza ailesi dışlama deneyinde bir gerçek arıza yanlış temizlendi.
Bu prototipin yanlış alarm filtresi yeterli değil; ürün/canlı motor onayı yok.
Önceki model değiştirilmedi. Skor olasılık değildir; ekran çevrimdışı geliştirme
sonuçlarını gösterir. Önceki tur sonuçları aşağıda tarihsel olarak korunur.

## Son deney: dört DeepSeek veri/istem varyasyonu

[148 geçerli değerlendirmenin sonuçları](work/deepseek-variations-v1/RESULTS_TR.md).
Sağlıklı referans oranları, etiketli örnekler, grafikler ve düşünme modu denendi.
Hiçbiri arıza yakalama ≥%95 ve sağlıklıda alarmsızlık ≥%90 hedefini birlikte
sağlamadı. Grafik+düşünme ile yalnız AI onayı sayılırsa %85,2 / %70;
belirsiz uyarılar korunursa %96,3 / %70. Üç yanlış alarm açıkça ayıklanamadı,
bir gerçek arıza yanlış temizlendi. Nihai alarm filtresi onaylanmadı.
198 yazılım testi geçti. Bunlar 37 kayıttaki geliştirme sonuçlarıdır.

## Güncel çalıştırılabilir sürüm — 21 Ekim 2026

[Çevrimdışı model, komutlar, ölçümler ve ürün için kalan kapılar](work/offline-candidate-v1/README.md).
Kaydedilmiş JSON modeli ve ham geliştirme kaydından tahmin akışı çalışıyor.
189 yazılım testi geçti. Yeni Manhattan KNN-3 adayı %92,6 arıza yakalama / %80
sağlıklıyı doğru tanıma gösterdi; model seçimini iç doğrulamaya bırakan prosedür
%74,1 / %90 verdi. İki ölçütte birlikte >%85 ve fiziksel motor doğrulaması yok;
ürün onayı verilmedi. Aşağıdaki eski tur bölümleri tarihsel kayıttır.

## Aktif ilerleme

[Tur sonuçları ve sıradaki iş](PROGRESS_TR.md).

## Ayrıntılı uygulama planı

[Doküman haritası](docs/README.md), veri kabulünden sınırlı ürün sürümüne kadar aşamaları, 45 kaynak için kullanım kararlarını, profil/kişiselleştirmeyi, testleri ve sorun senaryolarını açıklar. Bu plan henüz uygulanmış özellik listesi değildir.

## Yeni veri altyapısı (Tur 3)

[Şema 2, kaynak okuyucuları ve 100 Hz yolunun uygulama/kanıt raporu](work/adapters-v2/README.md). Bu altyapı pilot modelden ayrı geliştirilir; henüz yeni model eğitimi yoktur.

## Güncel uygulama (18 Ekim 2026)

Çok motorlu ürün kapsamı ve çalışan ilk dış veri/model deneyi:
[IMPLEMENTATION_TR.md](IMPLEMENTATION_TR.md). Kaynakların yeniden kontrolü ve
açık kapılar: [SOURCES_TR.md](SOURCES_TR.md). İlk deney gerçek OpenBLDC CSV'leri,
ortak veri şeması, salt okunur SQLite adaptörü, ayrılmış referans/kalibrasyon/test
grupları ve medyan/MAD modeli içerir. Ürün veya bağımsız motor başarısı ilan edilmez.
Gözlenen sonuçlar ve sınırları: [RESULTS_TR.md](RESULTS_TR.md).

```sh
python3 -m App.AI.run pilot
python3 -m unittest discover -s Tests/Application -p test_ai.py -v
```

Bu belge, STM32 Motor Monitoring projesinin PC/AI katmanında çalışacak yeni sohbetin giriş noktasıdır. Çalışma klasörü:

`/home/ridvanakyurek21/STM32CubeIDE/workspace_2.2.0/STM32_Motor_Monitoring`

Önce klasöre erişimi doğrula. Erişemiyorsan kaynakları okumuş gibi davranma; aşağıdaki belgelerin kullanıcı tarafından eklenmesi gerekir.

## Okuma sırası

| Belge | Ne için okunmalı? |
|---|---|
| [Proje özeti](../../README.md) | Donanım, pinler, sürümler ve proje yapısı |
| [PC API ve SDK rehberi](../PC/README.md) | Uygulamanın STM32 ile iletişimi, komutlar ve istemci kullanımı |
| [API sözleşmesi](../API_V1.md) | Paketler, alanlar, ölçekler, durumlar ve hata davranışı |
| [Makine tarafından okunabilir sözleşme](../API_V1.json) | Sayısal sabitler ve şema |
| [Firmware mimarisi](../README.md) | Görevler, sensörler ve kontrol akışı |
| [AI araştırması ve yol haritası](ROADMAP_TR.md) | Veri kaynakları, model yaklaşımı, simülasyon sınırları ve değerlendirme |
| [Kart kabul kanıtları ve açık konular](../Evidence/README.md) | Gerçekte doğrulanan davranışlar ve kalan sınırlamalar |

Donanım çalışması gerekirse [RUN_TR.md](../RUN_TR.md) ve [QUALIFICATION_TR.md](../QUALIFICATION_TR.md); yazılım doğrulaması için [Tests/README.md](../../Tests/README.md) okunmalı.

Önceki araştırma tarihsel olarak korunmuştur; güncel yol haritası docs/ altında bulunur. İçindeki önceki oturuma ait erişim veya durum notları güncel kaynakların yerine geçmez. Sürüm ve uygulama ayrıntılarını yukarıdaki güncel belgelerden ve koddan doğrula.

## Kaynak koda giriş noktaları

- `App/PC/device_client.py`: PC istemcisi ve komut yönetimi.
- `App/PC/api_v1.py`: API sabitleri, veri çözümleme ve doğrulama.
- `App/PC/gateway.py`: veri kaydı ve SQLite akışı.
- `App/PC/transport.py`: UART taşıma ve çerçeveleme.
- `App/Inc/app_api.h`, `App/Inc/app_core.h`: firmware tarafı sözleşme ve temel tipler.
- `App/Src/app_board.c`: donanım bağlantısı ve ölçüm dönüşümleri.
- `App/Src/app_core.c`, `App/Src/app_runtime.c`: durum makinesi ve görevlerin gerçek davranışı.

Önce bu dosyaları incele; mevcut istemciyi veya protokolü baştan yazma. Örnek kullanım ve dışa açık SDK arayüzü için PC rehberini esas al.

## AI tarafının hedefi ve sınırları

Amaç, farklı motorlarda kullanılabilecek ortak bir anomali algılama temeli; isteğe bağlı motor profili ve doğrulanmış sağlıklı geçmişle motor bazında uyarlamadır. Kullanıcıyla konuşan sohbet modeli ile ölçümleri değerlendiren sayısal model ayrı sorumluluklardır. Kullanıcının yazdığı motor bilgileri ölçülmüş gerçek değer veya arıza etiketi sayılmaz.

İlk uygulama PC tarafında olmalı. Firmware sürümü 1.0.0-rc1, UART uygulama sözleşmesi v1.1 ve şema 1'dir; mevcut sözleşmenin alan anlamlarını değiştirme. Değişiklik gerçekten gerekirse önce uyumluluk etkisini açıkla.

| Ölçüm kaynağı | Varsayılan yayın hızı | AI açısından önemli sınır |
|---|---:|---|
| ADXL345 | 100 Hz | Ham sayımlar; birimleri kendiliğinden g kabul etme. Yüksek frekanslı rulman teşhisi için yeterlilik varsayma. |
| INA226 | 10 Hz | DC hat akımı, gerilim ve güç; AC faz akımı verisiyle doğrudan eşdeğer değil. |
| NTC | 5 Hz | Beta3950 ve 10 kΩ dönüşümü kalibrasyon varsayımı. |
| BME280 | 1 Hz | Ortam ölçümleri; motor iç sıcaklığı değil. |
| Encoder | 20 Hz | 3960 count/tur ölçeği kalibrasyon varsayımı; redüktör çıkışı ile motor mili hızını karıştırma. |

Gerçek örnek hızını zaman damgası ve sıra numarasıyla hesapla. Kalite bayraklarını, sürücü durumunu, eksik örnekleri ve komut geçişlerini koru. Başlangıç, duruş ve yön değişimini kararlı çalışma ile aynı dağılım sayma.

Motor açılışta durur; hareket ARM ve DUTY gerektirir. Heartbeat zaman aşımı 500 ms'dir. AI çıkarımı mevcut istemcinin düzenli poll/heartbeat işleyişini engellememeli. UART bağlantısının sahipliğini tek yerde tut; AI kendi başına ikinci seri bağlantı açmamalı. AI sonucunu doğrudan motor hareketi yetkisi olarak kullanma.

## Veri ve kanıt disiplini

- `App/Data/README.md` içindeki kayıt yapısını incele. Geçmiş kayıtların tamamını sağlıklı veya etiketli eğitim verisi sayma. Veritabanını ve ACK sürekliliğini koru.
- Eğitim/doğrulama/test ayrımını motor, fiziksel bileşen ve kayıt oturumuna göre pencereleme öncesinde yap. Aynı kaydın komşu pencerelerini test ve eğitime dağıtma.
- İnternet verilerinin örnekleme hızı, sensör konumu, birimi, motor türü ve lisansı için yol haritasındaki kaynak kontrollerini uygula. Büyük veri indirmeden önce küçük bir okuma ve uyumluluk denemesi yap.
- Simülasyon çıktısını gerçek ölçüm diye etiketleme. Kalibre edilmemiş simülasyonla gerçek dünyada doğruluk yüzdesi iddia etme.
- Mevcut kart testlerinin geçmesi, sensörlerin fiziksel doğruluğunun veya eğitilmiş bir AI modelinin başarısının kanıtı değildir. I2C başlangıç sorunu ve kalibrasyon gibi açık konuları kanıt belgelerinden takip et.
- Çalıştırılmayan testi geçti diye raporlama. Yeni sohbetten beklenen ilk çıktı, mevcut entegrasyon noktaları ve uygulanabilir ilk veri iş paketidir.

## Yeni sohbete verilecek mesaj

```text
Bu proje STM32 Motor Monitoring. Aynı çalışma klasörüne erişimini doğrula;
önce App/AI/README.md ve oradaki okuma sırasındaki belgeleri oku.

STM32 firmware'ini baştan yazmadan ve UART API v1.1 sözleşmesini koruyarak
PC/AI katmanını geliştireceğiz. Hedefimiz ortak anomali modeli, isteğe bağlı
motor profili ve doğrulanmış sağlıklı geçmişle uyarlama. Sohbet AI'ı ile
sayısal anomali modelini ayrı ele al.

Önce mevcut SDK ve kayıt akışındaki entegrasyon noktalarını çıkar, ardından
App/AI/ROADMAP_TR.md doğrultusunda ilk veri iş paketini somutlaştır.
Kalibrasyon, veri uyumsuzluğu ve kanıt sınırlarını açıkça belirt.
Bu aşamada karta yükleme veya motor hareket testi başlatma.
```

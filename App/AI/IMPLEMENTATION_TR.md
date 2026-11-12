# Çok motorlu AI — ilk uygulama ve kanıt sınırları

Tarih: 18 Ekim 2026. Bu belge ROADMAP_TR.md için güncel uygulama ekidir.
İlk hedef farklı kurulumların paylaşabildiği özellik/model sözleşmesi, uygun
motor ailesi ve ölçüm modülleri, doğrulanmış kurulum referansıdır. Yerel SQLite
yalnız entegrasyon ve veri kalitesi koludur; genel modelin tek eğitim kaynağı değildir.

## Ürün kapsamı ve modüller

Ortak çekirdek: kaynaklı profil, kanal semantiği, kalite/kapsam kapısı, sürümlü
özellikler, çalışma rejimi, kurulum referansı, alarm olayları ve değerlendirme.
Ortak paket her kurulumda aynı dalı veya aynı eşikleri kullanmak zorunda değildir.

| Dal | İlk hedef | Bugünkü kanıt / geçiş kapısı |
|---|---|---|
| Düşük bant titreşim | Desteklenen montaj/hız/yükte normalden sapma | İlk araştırma: BLDC 57BYA54-24-01, 500 RPM setpoint, 19 mA fren ayarı, laboratuvar beslemesi, ön rulman halkası ADXL355. Ürün desteği onaylanmadı. |
| DC elektrik + hız | DC sürücü giriş akımı/gerilimi ile ölçülmüş mil hızı ilişkisi | INA/PG dış kanalları okunuyor; henüz modelde kullanılmıyor. Prototip DC redüktörlü motor için ayrı doğrulama gerekiyor. |
| Termal | Prob/ortam farkı, eğim ve geçmiş yük | Bu küçük dış örnekte termal kanal yok. NTC temas ve kalibrasyonu doğrulanmadan öğrenilmiş termal destek ilan edilmez. |
| AC/PMSM elektrik | Faz akımları ve motor ailesine uygun temsil | Sonraki araştırma kolu. DC bus akımı yerine faz akımı konulmaz; mevcut sürücüyle AC motor testi yapılmaz. |
| Yüksek bant mekanik | Rulman/dişli karakteristikleri | Mevcut 100 Hz ADXL345 yoluyla genel teşhis vaat edilmez. Gelecekte sensör/bant/taşıma işi ayrı tasarlanır, API v1.1 alanları yeniden anlamlandırılmaz. |

İlk deneyde dengesizlik/hizasızlık/rulman etiketi taşıyan kayıtlar test edilebilir;
başarılı alarm kesin arıza adı anlamına gelmez. Kalkış, yön değişimi, bilinmeyen
yük, yeni montaj, farklı aile bugünkü deney kapsamının dışındadır.

Genişleme sırası: bu BLDC kaynağında kimlik ve koşul envanteri → yeni hız/yük ve
ayrı oturumlar → ayrı kusur parçaları → ikinci gerçek kaynak → fırçalı DC yerel
köprü → ayrı AC/PMSM dalı. Bir ailedeki sonuç diğer aileyi açmaz. Yeni veriyle
model değişirse yeni sürüm ve daha önce kullanılmamış test gerekir.

## Profil ve uyarlama

| Kurulum durumu | Söylenebilecekler | Karar sınırı |
|---|---|---|
| Geçmiş yok, profil yok | Ölçüm kalitesi, mevcut kanallar, gözlenen değişimler | Uygun popülasyon modeli dış motorlarda doğrulanmamışsa `insufficient_evidence`; motor sağlıklı denmez. |
| Yalnız profil | Kaynaklı nominal bilgilerle dal/koşul adayı seçmek | Nominal değer normal davranışı kanıtlamaz; `insufficient_evidence_profile_only`. |
| Sağlığı belirsiz geçmiş | Kalite ve keşif analizi | Normal referans eğitimine alınmaz; kullanıcının "çalışıyor" beyanı tek başına etiket değildir. |
| Doğrulanmış sağlıklı geçmiş | Kapsanan koşullarda kurulum referansı ve ayrı kalibrasyon | Uyumlu sensör/kalibrasyon ve ayrı oturum testi gerekir. Yeni yük/hız/montajda tekrar kapsam kapısı. |
| Uyumlu, bağımsız motorlarda doğrulanmış popülasyon modeli | Geçmişsiz kurulumda kapsam içi başlangıç değerlendirmesi | Bugün böyle doğrulanmış bir modelimiz yok; bu yol mimari hedeftir. |

`profiles.py`: değer, birim, kaynak, tarih, provenance ve kullanıcı onayı ayrı.
Kullanıcı onayı kaynağı `measured` veya `manufacturer_verified` yapmaz. Bilinmeyen
alan atlanır; marka benzerliğinden değer doldurulmaz. Sayısal model profili
yapılandırılmış alan/maskelerle alır. LLM, doğrulanmış sayısal bulgu ve kalite
özetini açıklar; ham sensör akışına arıza hükmü vermez ve ARM/DUTY göndermez.
Sohbet servisi henüz uygulanmadı; mevcut parça profil tipleri ve hazırlık kapısıdır.

Uyarlama: önce sağlıklı referans kurma, ayrı eşik kalibrasyonu, sonra ayrı oturum
testi. Aynı veriyi bu üç iş için kullanmayız. İlk deneyde referans prefix1,
kalibrasyon prefix2, test prefix3'tür; bu bir yerel kurulum adaptasyonu deneyi
değildir. Referans verisi henüz otomatik güncellenmez. Profil var/yok ve
profil+sağlıklı geçmiş deneyleri sonraki model sürümünün ayrı karşılaştırmalarıdır.

## Ölçümleri ilişkilendirme

| Fark | Yapılabilen dönüşüm | Dönüşümün çözemediği |
|---|---|---|
| ADXL355 ham → g | Belgelenen ±4 g tipik 128000 LSB/g | Gerçek ofset/eksen/yerleşim ve ADXL345 gürültü/bant farkı |
| INA ham → A/V | Kaynağın current LSB hesabı 10/32768 A; bus LSB 1.25 mV | Dönüşüm/ortalama ve sürücü topolojisi; bağımsız referans ölçümü eksik |
| 1 kHz kayıt → 100 Hz araştırma akışı | Timestamp grid, causal 255 tap Hamming FIR, 35 Hz kesim, decimation | ADXL345 sensör emülasyonu değildir. Filtre geçiş bandı var; ortak bant ayrıca ölçülmeli. |
| g → m/s² | Standart yerçekimi katsayısı | Farklı montajın transfer fonksiyonu ve gravity compensation |
| RPM / redüktör | Bilinen oran ve ölçüm yeriyle dönüşüm | Oran bilinmiyorsa rotor hızı çıkarılamaz; setpoint ölçülmüş hız değildir. |
| DC bus / armature / AC faz akımı | Aynı semantikte birim ölçekleme | Fiziksel büyüklükler birbirine sütun değiştirerek dönüştürülemez. |
| Prob / gövde / sargı / ortam | Kalibre edilmiş sıcaklık birimi | Yer ve gecikme farkı; termal model doğrulanmadan eşdeğer değildir. |
| Eksik kanal | Eksik maske ve dalı kapatmak | Başka deneyin sıcaklığı, mikrofon veya RMS ivme ham kanal olarak eklenmez. |

Dosya adındaki 19 mA motorun akımı değil, fren yük ayarıdır. Modelde profil akımı
olarak kullanılmaz. 2 kHz ADXL355 ODR'ye karşı bu alt kümedeki gerçek CSV medyan
hızı 1000 Hz ölçüldü. 65535→0 geçişleri gözlenerek kaynak sayacı 16 bit olarak
tanımlandı; STM32 sensör sayacı 32 bit kalır. Kaynakta ham aşamada oluşmuş aliasing
varsa sonradan filtreleme onu geri alamaz.

## Çalışan ilk iş paketi

Python standart kütüphanesiyle çalışır; firmware/PC SDK/ana bağımlılık değişmez.

```sh
python3 -m App.AI.fetch
python3 -m App.AI.run pilot
python3 -m App.AI.run sqlite App/Data/bench-history.sqlite --output /tmp/motor-ai-sqlite-audit
python3 -m unittest discover -s Tests/Application -p test_ai.py -v
```

`fetch` yalnız sabit manifestteki altı CSV'yi indirir; var olan doğru dosyayı
tekrar indirmez. Normal bağlantı olmadığında ağ hatasını bildirir; sahte veri
üretmez. Alt küme yaklaşık 64 MB'tır. Ham dosyalar değiştirilmez. Kaynak sürümü,
URL, SHA256, Git blob hash, boyut ve atıf download_manifest.json içindedir.

1. Dosya hash/boyut ve CSV sütun kontrolü.
2. Ortak `Record`, `Channel`, `Point` şeması; aile, koşul, kaynak etiketi,
   motor grubu ve paylaşılan kusur kimliği ayrı tutulur.
3. Pencerelemeden önce prefix1 train, prefix2 normal eşik kalibrasyonu,
   prefix3 test; SF dosyası karantina. Dosya kopyası ve kimlik çakışması reddedilir.
4. Timestamp/sıra/status/flags/sonlu değer kontrolleri. Causal filtre; kopmada
   filtre geçmişini sıfırlama ve yeniden ısınma. Veri doldurularak kayıp gizlenmez.
5. Dört saniyelik örtüşmeyen pencerede üç eksenli dinamik RMS, tepe ve ardışık
   fark RMS log özellikleri; train medyan/MAD, yalnız normal kalibrasyondan eşik.
6. İki ardışık eşik aşımı alarm açar; ara boşluk sürekliliği keser. Test etiketleri
   eşik seçmez. Aynı kaydı eğitim ve teste parçalamayız.
7. `evaluation.json`: normal karar süresi, alarm olayları/saat, kayıt epizodu
   yakalama, coverage. Gerçek arıza başlangıcı etiketli değilse recall ve onset
   gecikmesi `null` kalır. İlk alarmın kayıt başından süresi ayrı bir alandır.
8. SQLite backup ile tutarlı, salt okunur kaynak snapshot'ı; mevcut decoder ile
   aynı şemaya 25 sensör/boot akışı. 584174 kayıt `unknown` sağlık etiketiyle kalır.

Sonuçlar `results/openbldc-pilot-v1/` altında; kod/hash/filtre/karar politikası
`reproduction.json`, ham kalite `quality.json`, model `model.json`, ayrım
`split.json`, kayıt semantiği `records.json`. Aynı girdilerle yeniden üretilebilir.
SQLite snapshot tekrar kullanılacaksa yeni çıktı dizini seçilir; kaynak DB
ve ACK sınırları değiştirilmez. Snapshot eğitimde kaynak DB'den bağımsız kalır.

Bu ilk model ürün dağıtımına kapalıdır (`deployment_approved=false`). Modeli
STM32'ye uygulamak için birim, montaj, aile, bant ve kalibrasyon köprüsü gerekir.
Kayıtları aynı şemada okuyabilmek, aynı modeli doğrulamış olmak değildir.

## Kanıt sınırları ve sıradaki deney

OpenBLDC README üç motor birimi derken ID örneğinde prefix kuralıyla çelişiyor.
Bu yüzden prefix ayrımı geçici; bağımsız fiziksel motor başarısı iddia edilmez.
Üç motorun aynı arızalı rulmanı kullandığı da açıklanıyor: yeni motor testi ile
yeni kusur parçası testi farklıdır. Envanterde bu iki kimlik ayrı kalır.

Bugünkü sonuç kilitlenir; başarısız hizasızlık kaydını eşik ayarlayarak geçirmeyiz.
Sonraki deney için bu test artık geliştirme geçmişidir. Kimlik eşlemesini
kesinleştirip yeni koşul/oturum dosyalarıyla yeni kilitli test manifesti kurarız.
Titreşim bant kaybını ayrı deneyde ölçeriz; gerekirse hedef kapsamını daraltırız.

Fizik simülasyonu ilk eğitim bağımlılığı değildir. Sensör/iletişim hata enjeksiyonu
yazılım testlerinde kullanılabilir. Motor parametreleri gerçek ayrı oturumlarla
doğrulanmadıkça sentetik arıza yalnız varsayımsaldır. Gerçek arıza testinin yerini
almaz; sentetik veri gerçek kayıtlara karıştırılmaz.

Ürün kabulünde fiziksel motor, kusur parçası, oturum ve kaynak holdout'ları;
yanlış alarm/saat, bağımsız olay yakalama, gecikme P50/P95, coverage ve en kötü
grup ayrı ölçülür. Az sayıda komşu pencere bağımsız kanıt sayılmaz. Bugünkü kısa
normal kayıtta sıfır alarm, uzun dönem sıfır alarm vaadi değildir.

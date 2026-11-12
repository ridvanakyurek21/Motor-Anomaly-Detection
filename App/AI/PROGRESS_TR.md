# AI çalışma ilerlemesi

## Tur 1 — 18 Ekim 2026 — tamamlanan iş paketi
Kapsam kaydı: [scope-v1](work/scope-v1/README.md). Kaynak kabul raporu: [intake-v1](work/manifests/intake-v1/README.md).

- T01: araştırma kapsamı yazıldı; sayısal ürün kabul hedefleri açık, ürün kapsam kabulü tamamlanmadı.
- T02: 318 OpenBLDC dosya hash kontrolü, commit eşlemesi ve altı pilot kopya eşlemesi tamamlandı.
- T03: fiziksel kimlik belirsizliği ve ortak kusur örnekleri kaydedildi; yeni motor/kusur genellemesi iddiası kapalı.
- T04: telefon 72 dosya hash kontrolü, 36 CSV tam sayısal taraması ve 36 MAT/CSV grup eşlemesi tamamlandı. MAT sayısal içerik ve birim doğrulaması açık.

## Tur 1 sonunda planlanan işler
1. OpenBLDC tüm CSV'lerde zaman/sıra/alan/eksiklik taraması; özel iki dosya için açık kaynak eşlemesi.
2. Telefon MAT yapısını inceleyip CSV ile sayısal karşılaştırma; bağımlılık gerekirse izole ortam ve sürüm kaydı.
3. Etiket, koşul ve muhafazakâr bağımlılık gruplarını kayıt manifestine taşıma; şema 2 için somut adapter gereksinimleri.

Henüz model seçimi veya test ayrımı yapılmadı. İlk pilotun görülmüş testleri yeni kilitli test olmayacak. Gerçek motor kalibrasyonu ve sağlıklı referans sonraki saha işidir.

## Tur 2 — 18 Ekim 2026 — tamamlandı
[Satır taraması ve kayıt raporu](work/manifests/records-v1/README.md).

- OpenBLDC 318 CSV / 40.371.812 satır tam sayısal-zaman-sıra taraması tamamlandı. Hash değişimi yok; 614 normal sayaç taşması ve bir arka ivme ekseninde sınır değeri işaretlendi. Diğer tanımlı yapı/zaman hataları sıfır.
- Telefon 36 MAT/CSV çiftinde 19.439.784 sayısal değer sıfır farkla eşleşti. Dar kapsamlı payload karşılaştırması yapıldı; MCOS tablo metadata'sı ve fiziksel birimler ayrıca doğrulanacak.
- 354 kaynak kayıt kimliği oluşturuldu; kopyalar aynı grupta; fiziksel motor/session belirsizliği açık; split=null.
- 6 audit sınır testi geçti. Şema 1, mevcut pilot model ve firmware değiştirilmedi.

## Tur 2 sonunda planlanan işler
1. Ortak kayıt/kanal şemasını ve iki kaynak adapterini bu manifestlere dayanarak oluşturmak; mevcut pilotu korumak.
2. Doğal 100 Hz telefon yolu ve kanal bazlı kalite/maskeleri eklemek; birim belirsizliğini açık taşımak.
3. Sızıntısız split için iddia/grup tasarımı; fiziksel motor genellemesi kanıtı olmadan bu iddiayı açmamak.

Bütünlük ve kayıt incelemesi model eğitimi değildir. Henüz yeni model eğitilmedi, test seti seçilmedi ve gerçek motor testi yapılmadı.

## Tur 3 — 18 Ekim 2026 — tamamlandı
[Şema 2 ve adapter raporu](work/adapters-v2/README.md).

- 354 kayıt şema 2'ye açık dönüşümle aktarıldı. Dosya/ölçüm kimliği, birim kanıtı, zaman kökeni ve kanal sorunları ayrı alanlarda.
- İki kaynağın hash kontrollü streaming okuyucuları eklendi. Telefonun birimi null ve zamanı estimated kalıyor.
- 100 Hz doğal grid üzerinde state koruyan, gap/kanal hatasında sıfırlanan 400 örneklik pencereleme eklendi. Pilot özellikleriyle uyumsuz ayrı şema kullanıyor.
- 36 gerçek telefon CSV'de 3.239.964 örnek işlendi; 8064 tam pencere, 14.364 kalan örnek raporlandı. Model eğitimi yapılmadı.
- Gerçek OpenBLDC rail örneğinde ön kanal kullanılabilir, arka kanal sorunlu sonucu doğrulandı. İki özel kayıt doğru kalite/arka plan anlamıyla okundu.
- 25 test geçti; mevcut pilotun 10 testi dahil. Gerçek dosya raporu ve kod hash'leri kaydedildi.

## Tur 3 sonunda planlanan işler
1. Split doğrulayıcısı: eşdeğer dosyalar, ortak kusur parçaları, belirsiz motor kimliği ve görülmüş pilot kayıtları için sızıntı kapıları.
2. Kaynak bazlı deney iddialarını kesinleştirmek; geçerli bir ayrım mümkün değilse sınırlamayı açıkça raporlamak.
3. İlk train/dev/calibration/test önerisini ve deney kartlarını hazırlamak. Telefonun fiziksel birim belirsizliği ürün aktarımını engellemeye devam ediyor.

Mevcut schema 1 pilot, firmware ve UART yolu korunuyor. Henüz yeni eğitim veya saha deneyi yapılmadı.

## Tur 4 — 18 Ekim 2026 — tamamlandı
[Split ve deney kartı](work/splits/openbldc-record-v1/README.md).

- İddia bazlı split kapıları eklendi: kopya, pilot görülmüşlüğü, shared defect, kalite, birim ve kimlik kontrolleri.
- OpenBLDC 1000 RPM setpoint / 64 mA fren ayarı / mait koşulunda 13 kayıt kilitlendi: 1 train, 1 development, 1 calibration, 10 test. 341 kayıt deferred.
- İddia yalnız bilinen düzenekte dosya holdout; fiziksel motor veya yeni kusur genellemesi kapalı. Test dosyaları henüz skorlanmadı.
- Telefonun altı healthy kaydında koşul başına yalnız bir tekrar var; aynı-koşul normal test yaratmak için pencere bölünmedi. Kaynak bu deneyde ertelendi.
- 36 test geçti (11 yeni split testi); kilit ikinci çağrıda değişmeden doğrulandı.

## Tur 4 sonunda planlanan işler
1. Kilidi zorunlu doğrulayan deney yürütücüsünü oluşturmak; mevcut pilot özelliklerini yeni kayıt adapteriyle bağlamak.
2. Train/development/calibration yolunu çalıştırıp sabit baseline ve eşik üretmek; kalite ve coverage raporlamak.
3. Sabit protokolün test değerlendirmesini yapmak ve başarı/kaçırma/belirsizlikleri sonuç kartına kaydetmek. Test sonrası ayar yapmamak.

Bu turda model eğitimi yapılmadı. Saha ve ürün kabulü için kalibrasyon/normal referans/bağımsız kanıt gereksinimleri devam ediyor.

## Tur 5 — 19 Ekim 2026 — tamamlandı
[İlk kilitli baseline sonucu](experiments/openbldc-record-v1/README.md).

- Yeni adapter → mevcut ön ivme özellikleri köprüsü doğrulandı; 19 train ve 66 calibration penceresiyle model/eşik oluşturuldu.
- Model/kod testten önce kilitlendi. 10 test kaydı değerlendirildi: sağlıklı testte 260 s karar/0 alarm; 9 kusurlu kaydın 4'ünde alarm, 5'inde kaçırma.
- Sağlıklı development kaydının tüm 137 penceresi eşik üzerinde; 1 sürekli alarm olayı. Bu model ürün kullanımına kabul edilmedi.
- 40 test geçti; kaydedilmiş özelliklerden sonuçlar tekrar hesaplanıp eşleşti. Yeni eşik/özellik ayarı yapılmadı.
- Test erişim defteri oluşturuldu; bu kayıtlar gelecekte yeni görülmemiş test sayılmayacak.

## Tur 5 sonunda planlanan işler
1. Yeni deneylerde test_exposure.json kaydını split kapısına bağlamak.
2. Yalnız train/development/calibration kayıtlarında sağlıklı dağılım farkını actual RPM/PG, akım/gerilim ve titreşim açısından incelemek.
3. Bulgularla sonraki model/kurulum referansı deneyinin hipotezini belirlemek; yeni test görmeden karar kaydı oluşturmak.

Sabit baseline tamamlandı; saha veya ürün kabulü yok. Model, motor kimliği/sensör/sağlıklı referans kanıtı olmadan bizim motora uygulanmayacak.

## Tur 6 — 19 Ekim 2026 — tamamlandı
[Sağlıklı fark analizi](work/healthy-diagnostics-v1/README.md).

- Yeni deney kapısı test erişim defterini kullanıyor; görülen kayıt/alias/hash ve yeni kusur iddiaları denetleniyor. Eski deney kodu/kilidi değiştirilmedi.
- Yalnız üç healthy train/development/calibration kaydı incelendi. Uzun PG aralığı blok medyanları yaklaşık 1004.77 / 1027.83 / 1010.28 RPM. Aynı setpoint eşit gerçek hız demek değil.
- Geliştirme düşük bant RMS'i eğitimden yaklaşık %73.5 yüksek; gerilim benzer, ön/arka titreşim etkileri farklı. Tek fiziksel neden kanıtlanmadı.
- Model/eşik değişmedi; yeni test skoru hesaplanmadı. 47 test geçti.

## Tur 6 sonunda planlanan işler
1. Kurulum referansı durum makinesi ve profil/kalibrasyon/montaj revizyonu sözleşmesi.
2. Ayrı sağlıklı reference/calibration/validation oturumları, gerçek hız kapsamı ve kontrollü referans güncelleme kapıları.
3. Mevcut dış verinin neden gerçek kurulum referansı kabul edilemeyeceğini otomatik testlerle sınamak; yerel veri toplama gereksinimlerini somutlaştırmak.

Ek model deneyinde yeni hipotez ve yeni görülmemiş test gerekir. Fiziksel kimlik/kalibrasyon eksikleri devam eder; sahaya hazır AI iddiası yok.

## Tur 7 — 19 Ekim 2026 — tamamlandı
[Kurulum referansı yaşam döngüsü](work/reference-lifecycle-v1/README.md).

- Binding, koşul hücresi, sağlıklı oturum kanıtı, model freeze ve validation metrik sözleşmeleri eklendi.
- Draft→collecting→validation_pending→active; montaj/kalibrasyon değişiminde stale, incelemede suspended, sonlandırmada retired.
- Ayrı reference/calibration/validation oturumları ve her hücre için açık policy gerekir; active olmak ürün onayı değildir.
- Yerel SQLite salt okunur incelendi: 584174 örnek/5 boot çifti; gereken sağlık/kalibrasyon/oturum kanıtları DB şemasında yok. 354 dış kayıtta fiziksel kimlik belirsiz. Gerçek active reference oluşturulmadı.
- 62 test geçti (15 yeni lifecycle testi). Önceki model/kod kilidi değişmedi.

## Tur 7 sonunda planlanan işler
1. Gerçek profil ve oturum manifesti, kanıt dosyası içerik doğrulaması ve seçilmiş ölçüm aralığı hash'i.
2. SQLite salt okunur snapshot/oturum hazırlama hattı; tekrar/çakışma kontrolleri.
3. Kullanıcının tamamlayacağı fiziksel kimlik/kalibrasyon/sağlıklılık alanlarını açık bir hazırlık paketinde sunmak. Unknown veriyi healthy yapmamak.

Lifecycle şu an yazılım sözleşmesidir; gerçek kanıt üreten collector/evaluator bağlantısı henüz tamamlanmadı. Fiziksel kalibrasyon ve yerel sağlıklı kayıt gereklidir.

## Tur 8 — 19 Ekim 2026 — tamamlandı
[Yerel ölçüm paketi](work/local-sessions-v1/README.md).

- Salt okunur SQLite backup snapshot ve tüm alanları içeren ölçüm aralığı hash hattı eklendi. Committed WAL dahil; kaynak değişmedi, üzerine yazma yok.
- 584174 ölçüm / 5 aday boot aralığı doğrulandı. Eksik record anahtarı 0; status != 0 toplam 33. Bu sayılar sensör zaman kalitesi veya sağlıklılık onayı değildir.
- Aralık çakışması/yeniden adlandırma, kanıt dosyası içerik ve yol kontrolü eklendi. Sağlık unknown, roller unassigned; bağımsız oturum kanıtı yok.
- Doldurulabilir profil ve kanıt rehberi hazır. İçerik doğrulaması semantik veya fiziksel doğruluk onayı sağlamaz; gerçek referans uygunluğu kapalı.
- 71 test geçti (9 yeni). Önceki deney kod hash'leri değişmedi. Yeni model eğitilmedi, karta bağlanılmadı.

## Tur 8 sonunda planlanan işler
1. Snapshot verilerini mevcut SDK ile çözümleyip sensör durumları/zaman/sıra/ölçek kalite raporunu üretmek.
2. Kalibrasyon, sağlık ve edinim kanıtının motor/kurulum/revizyon/ölçüm aralığına bağlandığı içerik şemasını oluşturmak.
3. Kalite çıktısını yerel feature/oturum kabul hattına bağlamak; fiziksel doğrulama gerektiren eksikleri kullanıcıya somutlaştırmak.

Mevcut paket hazırlık çıktısıdır; lifecycle aktivasyonuna otomatik veri aktarımı yok. Sağlıklı etiket ve bağımsızlık kanıtı olmadan eğitim referansı oluşturulmaz.

## Tur 9 — 19 Ekim 2026 — tamamlandı
[Yerel kalite raporu](work/local-quality-v1/README.md).

- 584174 ölçüm mevcut SDK ile çözüldü; ham wire ve SQL alanları arasında 0 uyumsuzluk.
- 33 geçersiz ölçüm: ADXL BUSY 8, INA BUSY 16, BME I2C 8, INA overflow 1. Hatalı değerler istatistiklerden dışlandı.
- Sensör sıra boşluğu/tekrarı/geriye gidiş ve pozitif olmayan dt yok; buna rağmen 592.593 saniyeye ulaşan zaman aralığı var. Kayıt sürekliliği zaman sürekliliği değil.
- Tüm örnekler TIME_ESTIMATED; NTC/encoder kalibrasyon bayrağı taşıyor. ADXL raw count kaldı; geçmiş firmware/config ve fiziksel kalibrasyon bağı doğrulanmadı.
- 77 test geçti (6 yeni). Model/eşik/firmware değişmedi, fiziksel test veya eğitim yapılmadı.

## Tur 9 sonunda planlanan işler
1. Kalibrasyon/sağlık/edinim kanıtı içeriğini motor/kurulum/revizyon/ölçüm aralığına bağlayan doğrulama sözleşmesi.
2. Yerel SDK ölçümlerinden kalite maskeli özellik pencereleri; zaman boşlukları üzerinden pencere/alarm taşımamak ve kullanılabilir kapsamı raporlamak.
3. Sağlık ve fiziksel kalibrasyon eksiklerini koruyarak deneme hattını lifecycle girişine hazırlamak; gerçek aktivasyon için ayrıca kanıt gerekecek.

Kalite raporu betimleyicidir; gözlenen medyan hız ve min/max değerler kabul eşiği veya normal referans değildir. Eğitim uygunluğu kapalı kalır.

## Tur 10 — 19 Ekim 2026 — tamamlandı
[Yerel pencere ve kanıt sözleşmesi](work/local-windows-v1/README.md).

- 400 örnek/tam 10 ms ADXL tanılama hattı; GAP/hata/uyarı/kimlik/zaman/sıra değişiminde pencere sıfırlanır. Birim raw_count, pilot uyumluluğu kapalı.
- Gerçek snapshot üzerinde her iki zaman politikasında 0 pencere. Geçerli/GAP'siz tam 10 ms en uzun seri 8 örnek. Sık 9/10/11 ms değişimi mevcut.
- Mevcut firmware kaynağının FIFO yaşından tahmini damga üretimi olası açıklama; tarihsel flash sürümü doğrulanmadı. Tolerans keyfi gevşetilmedi.
- Sağlık/kalibrasyon/edinim belge kapsam/revizyon/segment ve dosya hash kontrolleri eklendi. Beyan tutarlılığı fiziksel onay değildir; gerçek belgeler yok.
- 89 test geçti (12 yeni). Eski model kod kilidi değişmedi. Firmware/kart/motor işlemi yapılmadı.
- Bağlantı kesintileri sonrası README, kanıt rehberi, test çıktısı ve doğrulama kaydı kaydedilip geri okundu.

## Tur 10 sonunda planlanan işler
1. Yerel zamanlama sözleşmesi: FIFO tahmini damga, küçük sapma ve gerçek kesinti ayrımını incelemek; tarihsel ayar belirsizliğini korumak.
2. Sentetik zaman sapmalı sinyallerde uygun pencere/özellik yaklaşımını doğrulamak; katı v1 sonucunu koruyarak ayrı sürüm tasarlamak. Histogramdan tek başına kabul eşiği türetmemek.
3. Kanıt dosyalarını gerçek edinim/konfigürasyon ve fiziksel kabul sürecine bağlamak; eksikler tamamlanmadan eğitim referansı/aktivasyon yok.

Sıfır pencere sonucu verilerin bütünüyle değersiz olduğunu göstermez; tam eşit damga varsayımının kayıtlara uymadığını gösterir. Yerel model eğitiminden önce zaman politikası çözülecek.

## Tur 11 — 20 Ekim 2026 — tamamlandı
[Zaman sapması duyarlılık deneyi](work/timing-experiment-v1/README.md).

- Ayrı araştırma hattında nominal 100 Hz ızgara için toplam faz aralığı sınırı denendi: 0/2/4/10 ms. Eski v1 değişmedi; yeni üretim kabul eşiği seçilmedi.
- Beş yerel aralıkta bütün sınırlar için 0 pencere. Yalnız damga toleransı artırmak doğrulanmış çözüm değil.
- 15 sentetik sinüs karşılaştırması: damga-only değişim RMS'i etkilemiyor; gerçek ölçüm anı sapmasında örnek senaryolarda en büyük göreli RMS farkı yaklaşık %13.388. Evrensel hata sınırı değildir.
- Gizli fiziksel kayıp/yeniden numaralama karşı örneği kapıdan geçiyor; metadata sürekliliği fiziksel süreklilik kanıtı değil. Eğitim uygunluğu kapalı.
- 96 test geçti (7 yeni). Snapshot ve önceki model kod kilidi korundu; firmware/kart işlemi yok.

## Tur 11 sonunda planlanan işler
1. Yerel edinim üretim zinciri: FIFO drain, overrun, decimation ve sensör sıra sayacı anlamlarını kaynak koddan incelemek.
2. Snapshot mesajlarında tarihsel config/descriptor kanıtı var mı denetlemek; varsa geçerli aralıklara güvenilir bağlanabilirliğini değerlendirmek.
3. Kanıt yeterli değilse geçmiş tanılama ile yeni doğrulanmış normal veri toplama yolunu açıkça ayırmak. Zaman politikası ve fiziksel kalibrasyon çözülmeden yerel eğitim/FFT kabulü yok.

## Tur 12 — 20 Ekim 2026 — tamamlandı
[Edinim zinciri ve geçmiş ayarlar](work/acquisition-history-v1/README.md).

- 787 result mesajı çözüldü; 0 raw/DB uyumsuzluğu. INFO/HEALTH yalnız sayıldı.
- Yalnız candidate-005'te 12 başarılı config gözlemi: ADXL 50/100 Hz, diğer hız ve mask değişimleri. Tüm boot'a 100 Hz varsayımı desteklenmiyor; diğer boot'larda config kanıtı yok.
- FIFO yaşına göre tahmini zaman, decimation, yazılım kaydı oluşturulunca artan sensör sırası ve farklı GAP nedenleri kaynakta incelendi. Fiziksel kayıp miktarı sayaç sürekliliğinden çıkarılamaz.
- Tarihsel firmware kimliği ve tam config olay günlüğü kanıtlanmadı; örnek aralıklarına otomatik config bağlanmadı. Yeni yerel eğitim kapalı.
- 100 test geçti (4 yeni). Model/firmware değişmedi; karta komut gönderilmedi.

## Tur 12 sonunda planlanan işler
1. Yeni yerel oturum için kimlik/etkin ayar/descriptor/başlangıç-bitiş/commit/diagnostics kanıt paketinin manifesti ve offline kabul kontrolü.
2. Eksik geçmiş paket için açık BLOCKED raporu, sentetik tam paket için sözleşme testleri. Aynı snapshot üzerinde keyfi tolerans artırma yok.
3. Gerçek toplama öncesi kullanıcıdan gereken motor/montaj/kalibrasyon bilgilerini somutlaştırmak; mevcut DeviceClient UART sahipliği korunacak.

## Tur 13 — 20 Ekim 2026 — tamamlandı
[Oturum hazırlık kontrolü](work/session-readiness-v1/README.md).

- Yeni oturum hazırlık manifesti, dokuz inceleme zarfı ve dosya/kapsam/Binding tutarlılığı kontrolü eklendi.
- Beş geçmiş aralık BLOCKED: fiziksel Binding ve tamamlanmış oturum kanıtları eksik. Var olan config mesajları otomatik onaylı belge yapılmadı.
- Sentetik tam paket DECLARATIONS_COMPLETE_REVIEW_REQUIRED; ham wire/DB doğrulaması ve fiziksel kabul henüz yok. Eğitim/referans aktivasyonu her durumda kapalı.
- 105 test geçti (5 yeni). Model/firmware değişmedi, fiziksel toplama yapılmadı. Kullanıcının sağlaması gereken bilgiler README'de listeli.

## Tur 13 sonunda planlanan işler
1. Hazırlık zarflarını gerçek SDK ACK/config/descriptor payload dosyalarına ve snapshot kapsam/commit sorgularına bağlayan offline doğrulayıcı.
2. Sentetik tam/eksik/çelişkili olay testleri; geçmiş snapshot'ın neden gerçek oturum kabulü alamadığını raw kanıtla göstermek.
3. Canlı collector entegrasyonunu tek DeviceClient sahibi ve fiziksel kimlik/kalibrasyon gereksinimleriyle hazırlamak. Bu aşamada manuel bool onayından aktivasyon yolu yok.

## Tur 14 — 20 Ekim 2026 — tamamlandı
[Ham oturum kanıtı kontrolü](work/raw-session-check-v1/README.md).

- Gerçek SQLite mesaj rowid'lerinden SDK ACK/config/descriptor çözümleme; cihaz/boot/op/başarı, saat sırası, birim/divisor/hız ve ara config değişimi kontrolü.
- Segment özeti/record boşluğu ve streams committed_record denetimi. Beş geçmiş aralıkta commit son kaydı kapsıyor; onaylı oturum-olay eşlemesi eksik olduğundan BLOCKED.
- Sentetik tam ham paket RAW_CONSISTENCY_ONLY; fiziksel sağlık/kalibrasyon ve eğitim uygunluğu açılmaz.
- 113 test geçti (8 yeni). Eski model kod kilidi korundu; seri bağlantı/firmware değişikliği yok.

## Tur 14 sonunda planlanan işler
1. Mevcut DeviceClient/Gateway arayüzlerini kullanacak oturum kanıt kolektörünün donanımsız dry-run akışı.
2. Başlangıç/bitiş ve ayar kanıtlarını olay oluşurken oturuma bağlamak; eksik sağlık/kalibrasyon/zaman kanıtını açık tutmak.
3. Canlı toplamadan önce kullanıcıdan fiziksel kimlik/montaj/kalibrasyon bilgilerini tamamlamak. Tek UART sahibi korunacak.

## Tur 15 — 20 Ekim 2026 — tamamlandı
[Offline oturum kanıt kolektörü](work/session-capture-v1/README.md).

- Request kimliğiyle kanıt sırası ve boot/op/başarı eşleme; mevcut Store ile commit ve message rowid bağlama prototipi.
- Gerçek Store üzerinde sentetik iki örnekli uçtan uca replay raw kontrolü geçti. STOP sonrası drain örneği, tekrar, reboot ve eksik olaylar test edildi.
- 118 test geçti (5 yeni). state=complete yalnız offline akış; eğitim/referans onayı yok. Firmware/SDK değişmedi, UART açılmadı.
- Canlı DeviceClient entegrasyonu henüz yok. Aynı mesajı yeniden Store'a yazma veya ikinci UART sahibi oluşturma yapılmayacak.

## Tur 15 sonunda planlanan işler
1. DeviceClient poll/request/samples_after ile tek sahip üzerinden commit edilmiş kayıtları gözleyen adapter ve fake-client testi.
2. Timeout/iptal/bağlantı kopması/drain/checkpoint sınırları; canlıdan önce donanımsız doğrulama.
3. Gerçek motor/montaj/kalibrasyon bilgileri tamamlanmadan sağlıklı eğitim ve aktif referans yok.

## Tur 16 — 20 Ekim 2026 — tamamlandı
[Tek sahipli istemci adapteri](work/client-observer-v1/README.md).

- Mevcut istemcinin request/poll/samples_after arayüzü üzerinden observer eklendi; ikinci UART veya Store yazıcısı yok. Gerçek DeviceClient.samples_after, gerçek Store ve fake komut/poll ile sınandı.
- Yanıtlar commit edilmiş message satırlarından boot/request/op/içerikle eşleniyor. Timeout/reboot/eksik DB kanıtı uncertain; otomatik yeniden komut yok.
- Boş okuma drain kanıtı sayılmıyor. Cancel yalnız gözlemi durdurur; sahibi acquisition durumunu uzlaştırmalı. Checkpoint tanılama amaçlı, otomatik resume yok.
- 124 test geçti (6 yeni). Canlı UART testi ve yeni eğitim yapılmadı; eski model kod kilidi korundu.

## Tur 16 sonunda planlanan işler
1. Mevcut status/diagnostics ile acquisition kapalı + kuyruklar boş + son kayda kadar commit kapanış kanıtını araştırmak ve donanımsız doğrulamak.
2. Observer, raw oturum kontrolü ve hazırlık paketini kapanış protokolünde birleştirmek; belirsizlikte blocked kalmak.
3. Kalıcı checkpoint/recovery ve iptal akışı; fiziksel motor/montaj/kalibrasyon eksikleri sürüyor.

## Tur 17 — 20 Ekim 2026 — tamamlandı
[Kapanış gözlemi ve sınırları](work/drain-check-v1/README.md).

- Status/diagnostics ham payloadları için acquisition/idle/kuyruk/spool/commit denetimi eklendi.
- Geçmiş candidate-005 çiftinde boş gözlem ve DB/device record 27132 uyumu var; EMPTY_OBSERVED_NOT_PROVEN.
- published_spool_count ve queue sayıları atomik değil, stream_busy/final acquisition record dışarı sunulmuyor. Boş gözlem kesin kapanış kabul edilmedi; firmware değişmedi.
- 129 test geçti (5 yeni). Eski model kod kilidi korundu; canlı UART işlemi yok.

## Tur 17 sonunda planlanan işler
1. Collector/readiness/raw/drain sonuçlarını tek offline oturum raporunda birleştirmek; kanıt düzeylerini ayrı göstermek.
2. Yeniden komut göndermeyen checkpoint/recovery ve iptal taslağı; belirsiz oturumda uzlaştırma gereksinimi.
3. Zamanlama/kapanış/kimlik/kalibrasyon engellerini tek listede somutlaştırmak. Geçmişte daha fazla keyfi tolerans denemesi yok; canlı kabul için edinim sözleşmesi ayrıca gerekli.

## Tur 18 — 20 Ekim 2026 — tamamlandı
[Birleşik oturum raporu](work/session-overview-v1/README.md).

- Beş aralığın hazırlık/raw/kalite/drain sonuçları tek overview.json içinde; 584174 ölçüm, commit kapsamı ve eksik kanıt ayrı gösteriliyor.
- İmmutable checkpoint kaydetme ve review-only yükleme eklendi; atomik yayınlama, üzerine yazmama, içerik özeti ve device/boot kontrolü. Otomatik resume/komut yok.
- 133 test geçti (4 yeni). Fiziksel doğruluk/model başarısı iddiası yok; eski model kod kilidi korundu.
- Kalan zamanlama/kapanış/kimlik/kalibrasyon/sağlık/canlı entegrasyon engelleri README'de tek listede.

## Tur 18 sonunda planlanan işler
1. Zamanlama ve oturum kapanışı için gereken en küçük edinim sözleşmesi değişikliklerinin somut tasarımı; mevcut API/firmware davranışına etkiler ve test planı.
2. Firmware değiştirmeden/flash etmeden uygulanabilir çözüm ve mevcut sistemle uyumluluk kararını hazırlamak.
3. Kullanıcının gerçek motor/montaj/kalibrasyon bilgileri ve yeni sağlıklı kayıt gereksinimleri açık kalır. Aynı geçmiş veri üzerinde ek keyfi tolerans/inceleme katmanı yok.

## Tur 19 — 20 Ekim 2026 — tasarım paketi tamamlandı
[Edinim sözleşmesi tasarımı](work/acquisition-design-v1/README.md).

- Acquisition kimliği ve tek spool sahibinde sabit first/last record; producer-held/queue drain ve transfer tamamlanmasını fiziksel kalite kabulünden ayıran öneri.
- FIFO kaynak sırası, continuity epoch ve unknown-loss gereksinimleri; nominal zaman ile ölçülmüş zaman ayrımı. Yeni wire numarası atanmadı.
- Dosya bazında etkiler, geriye uyumluluk, boş oturum/STOP tekrarı/reboot/kapasite/timeout test matrisi yazıldı.
- Yalnız doküman eklendi; firmware/SDK değişmedi ve flash yapılmadı. Son mevcut AI test sonucu 133; bu tur yeni test sonucu iddiası yok.

## Tur 19 sonunda planlanan işler
1. Donanım bağımsız acquisition lifecycle referans modeli ve invariant testleri: RUNNING/DRAINING/SEALED, sabit sınır ve retry.
2. Test edilmiş tasarıma göre API metadata/uyumluluk ayrıntılarını kesinleştirmek; firmware entegrasyonu ayrı kapsam olarak kalır.
3. Fiziksel motor/montaj/kalibrasyon ve gerçek zaman doğrulaması gerekleri sürer; dış veri model deneyleri kendi split/test-exposure kapılarıyla bağımsız ilerleyebilir.

## Tur 20 — 20 Ekim 2026 — tamamlandı
[Acquisition lifecycle referans modeli](work/acquisition-model-v1/README.md).

- İki üretici reading/held, queue, transit ve kapasiteli spool ayrıldı. Pending örnek varken seal yok; sabit Closure ve boş oturum null sınırları.
- STOP/retry, ACK sonrası release, yeni acquisition, reboot/interrupted ve kimlik tükenmesi senaryoları işlendi.
- 141 test geçti (8 yeni). Model sequential ve donanım bağımsız; C/FreeRTOS concurrency veya gerçek sensör kanıtı değildir.
- Firmware/API/SDK değiştirilmedi; eski model kod kilidi korundu.

## Tur 20 sonunda planlanan işler
1. Acquisition metadata ve capability sözleşmesi: alanlar, boş oturum, değişmeyen kapanış, retry ve eski peer fallback.
2. PC tarafında encoder/decoder sözleşme testleri; firmware entegrasyonu ayrı aşama.
3. Fiziksel kimlik/kalibrasyon/gerçek zaman ve bağımsız sağlıklı kayıt gereksinimleri sürer; yeni yerel eğitim açılmadı.

## Tur 21 — 20 Ekim 2026 — tamamlandı
[Offline kapanış codec sözleşmesi](work/closure-codec-v1/README.md).

- Katı JSON encoder/decoder: sürüm, cihaz/boot, alanlar, boyut ve kayıt sınırı kontrolleri; boş oturum null sınırları.
- Aynı kapanış tekrarında idempotent, çelişkide reddeden bellek registry; eski peer için yeni komut göndermeyen statik politika.
- 149 test geçti (8 yeni); dondurulmuş deney kodu hash kontrolleri geçti. Örnekler sentetik; canlı UART veya firmware entegrasyonu yapılmadı.
- Capability biti/opcode atanmadı; kalıcı registry ve gerçek DB aralığı doğrulaması henüz yok. Eğitim uygunluğu açılmadı.

## Tur 21 sonunda planlanan işler
1. SQLite üzerinde kalıcı kapanış kaydı ve yeniden açılışta tekrar/çelişki kontrolü.
2. Kapanıştaki aralığı mevcut ham kayıtlarla karşılaştırmak; eksik veya yanlış boot kayıtlarında kabulü engellemek.
3. Firmware wire entegrasyonu, fiziksel kimlik/kalibrasyon/zamanlama ve bağımsız sağlıklı kayıt gereksinimleri devam ediyor.

## Tur 22 — 20 Ekim 2026 — tamamlandı
[Kalıcı kapanış ve ölçüm aralığı](work/closure-store-v1/README.md).

- Ayrı SQLite ledger: canonical beyan, atomik karşılaştırma/ekleme, restart sonrası tekrar ve çelişki kontrolü.
- Snapshot üzerinde kayıt sürekliliği/sayı/commit ve 40-byte ham payload ile SQL sütunlarının uyumu denetleniyor.
- 159 test geçti (10 yeni); 6 dondurulmuş deney kodu özeti korundu. Mevcut ham veriler ve firmware değiştirilmedi.
- Başarı yalnız STORED_RANGE_CONSISTENT_ONLY; drain/eğitim uygunluğu false. Geçmiş oturumlara kapanış uydurulmadı.

## Tur 22 sonunda planlanan işler (model hedefi nedeniyle ertelendi)
1. Kapanış JSON, salt okunur snapshot ve ayrı ledger için tek offline kontrol komutu ve rapor çıktısı.
2. Gerçek kapanışı olmayan geçmiş oturumları açık BLOCKED gerekçesiyle raporlamak; sentetik testi gerçek kanıttan ayırmak.
3. Canlı firmware metadata üretimi, zamanlama, kimlik/kalibrasyon ve bağımsız sağlıklı kayıt engelleri sürüyor.

## Tur 23 — 20 Ekim 2026 — model odağına dönüş
[Model karşılaştırması ve %80 hedefi](work/model-shape-v2/README.md).

- Kullanıcı önceliği: %80+ model başarısı; kayıt altyapısı genişletmesi ertelendi.
- Tek genlikten bağımsız biçim adayı denendi: arıza 3/9, sağlıklıda sessiz 2/2. Eski model 4/9 ve 1/2. Aday reddedildi, hedefe ulaşılmadı.
- Görülmüş kayıtlar üzerindeki keşif sonucu; bağımsız başarı iddiası yok. Dondurulmuş kod korundu; 161 yazılım testi geçti.

## Tur 23 sonunda planlanan işler
1. Yeni model için hız/yük bazında veri gruplarını ve görülmemiş değerlendirme kayıtlarını belirlemek; fiziksel bağımsızlık sınırlarını korumak.
2. Genlik ve biçimi birlikte koruyan, uygun frekans bandını kullanan özellikleri eğitim/geliştirme kayıtlarında denemek.
3. Arıza yakalama ve sağlıklıda alarm vermeme hedeflerini ayrı izlemek; seçilmiş modeli kilitlemeden yeni test sonuçlarına bakmamak.

## Tur 24 — 20 Ekim 2026 — yeni veri ayrımı ve model denemesi
[Koşula bağlı deney](experiments/openbldc-condition-v3/README.md).

- 1000 RPM/96 mA/mait için 1 train, 1 development, 1 calibration, 10 test kilitlendi; geçmiş test erişim kontrolü geçti. Yeni motor bağımsızlığı iddiası yok.
- Sağlıklı fit rollerinde 65/20/65 pencere üretildi. Genliği koruyan biçim adayı ve baseline development'ta 20/20 pozitif pencere, 1 sürekli yanlış alarm üretti; aday seçilmedi.
- Test açılmadı; yeni doğruluk/arıza yakalama yüzdesi yok. 163 yazılım testi geçti, eski deney kodu korundu.

## Tur 24 sonunda planlanan işler
1. Aynı kilitli grubun yalnız eğitim/geliştirme/kalibrasyon kayıtlarında spektral özellik çıkarımı; genlik ve bant dağılımının ayrı incelenmesi.
2. Sağlıklı geliştirme yanlış alarmını azaltacak aday değerlendirmesi; arıza bilgisi kaybı riskini açık tutmak.
3. Model ve eşik seçilmeden yeni test kayıtlarını açmamak; %80 hedefini henüz karşılanmamış olarak izlemek.

## Tur 25 — 20 Ekim 2026 — spektral model adayı
[Spektral sonuç](experiments/openbldc-condition-v3/spectral/README.md).

- 1–10/10–20/20–35 Hz göreli bant enerjisi adayı çalıştırıldı; yalnız sağlıklı train/dev/calibration.
- Geliştirmede 9/20 pozitif pencere ve 2 yanlış alarm; önceki 20/20 ve 1 sürekli alarm. Dosya bazında yanlış alarm sürüyor, aday kabul edilmedi.
- Test açılmadı, arıza yakalama ölçülmedi, %80 hedefi karşılanmış değil. 166 yazılım testi geçti.

## Tur 25 sonunda planlanan işler (araştırma sonrası revize edildi)
1. Sağlıklı rollerin özellik/hız dağılımlarını karşılaştırmak; normal koşul kapsamı eksikliğini araştırmak.
2. Genlik ve spektrumu birlikte koruyan, yeterli sağlıklı çeşitliliği içeren eğitim tasarımı; test skoruna göre eşik ayarı yok.
3. Araştırma spektral çıktısına ayrı özellik şeması koymadan canlı inference ile birleştirmemek; bağımsız test kapısını korumak.

## Tur 26 — 20 Ekim 2026 — etiketli bant/model karşılaştırması
[Sonuçlar](work/supervised-band-study-v1/README.md).

- Görülmüş 64mA grubunda 13 dosya, üç prefix grup katı, RF/SVM ve düşük/tam bant karşılaştırıldı. 96mA testi açılmadı.
- Düşük bant SVM accuracy %76,9; arıza recall %88,9 (8/9), sağlıklı specificity %50 (2/4). Düşük bant RF balanced accuracy %70,8 ile daha yüksek; genel %80 hedefi karşılanmadı.
- Tam bant modelleri recall %88,9, specificity %25; tam bant üstünlüğü çıkmadı. Eski %44,4 ile öğrenme/karar protokolü farklı; doğrudan kıyas sınırlı.
- 168 yazılım testi ve fold ayrımı kontrolü geçti. Araştırma sonucu, bağımsız motor/test başarısı değil.

## Tur 26 sonunda planlanan işler
1. Sağlıklı kayıt kapsamını ve koşul kaymasını önceliklendiren yeni geliştirme tasarımı; aynı 13 kayıtta sürekli skor aramamak.
2. Etiketli sınıflandırıcı ve kişisel sağlıklı referansı ayrı değerlendirmek; kayıt/koşul bazında yeterli sağlıklı veriyle karşılaştırmak.
3. Nihai model seçilmeden korunmuş testi açmamak; arıza recall ve sağlıklı specificity birlikte %80 hedefi olarak sürer.

## Tur 27 — 20 Ekim 2026 — çoklu yük karşılaştırması tamamlandı
[37 kayıt / sekiz aday](work/multiload-study-v1/README.md).

- Kayıtlı yarım-oturum sonuçları doğrulandı; bu tur eğitim tekrar çalıştırılmadı. Önceki oturumda 171 yazılım testi geçti.
- Tam bant RF accuracy %81,1 ama sağlıklı specificity %40 (6/10 yanlış), recall %96,3. Hedef sağlanmış sayılmadı.
- En yüksek balanced accuracy düşük bant Extra Trees %72,0; recall %74,1 ve specificity %70. Hiçbir aday iki hedefi birlikte karşılamadı.
- 96mA testi korunuyor. 37 kayıt geliştirme için görüldü; development_exposure.json gelecekte test seçiminde ayrıca dışlanmalı.

## Tur 27 sonunda planlanan işler
1. Sistematik sağlıklı hatalarının özellik/koşul kaynağını incelemek; basit oylama eşiği artışıyla çözüleceğini varsaymamak.
2. Çoklu sağlıklı referans ve koşula göre normalleştirmeyi gruplu iç doğrulama tasarımıyla sınamak.
3. Recall/specificity birlikte %80 hedefini sürdürmek; yeni test ve motor genellemesi iddialarını ayrı tutmak.

## Tur 28 — 20 Ekim 2026 — kaynak incelemesi ve 10 yeni aday
[Araştırma ve zarf deneyi](work/envelope-study-v1/README.md); [koşula bağlı referanslar](work/condition-reference-study-v1/README.md).

- Mahalanobis/refereans, LDA/SVM/prototip ve iç gruplu eşik seçimi: 8 aday; recall/specificity birlikte %80 yok.
- Zarf ve birleşik Extra Trees: birleşik 22/27 arıza, 6/10 sağlıklı doğru, accuracy %75,7. Hedef sağlanmadı, aday kabul edilmedi.
- 177 yazılım testi geçti; iç/dış kimlik ayrımı doğrulandı. Korunmuş 96mA testi açılmadı.

## Tur 28 sonunda planlanan işler
1. Yanlış sağlıklı kayıtların gerçek PG devir/akım/gerilim ve özellik dağılımlarını karşılaştırmak; nominal koşul varsayımını sınamak.
2. Bulgulara göre gerçek koşullandırma veya bağımsız sağlıklı kayıt gereksinimini belirlemek; etiketi değiştirmek/zor kaydı çıkarmak yok.
3. Yalnız geliştirme sonuçlarıyla %80 saha başarısı iddiası üretmemek; son test ve fiziksel doğrulama kapılarını korumak.

## Tur 29 — 20 Ekim 2026 — ortak recall/specificity hedefi
[İç doğrulamalı 16 aday](work/joint-target-study-v1/README.md).

- Kayıt medyan+IQR, eksen havuzlama ve SVM/ExtraTrees; iç seçim min(recall,specificity).
- Dış sonuçlarda dengeli aday recall %74,1, specificity %90; iki hedefi birlikte karşılamıyor. Balanced accuracy %82 olması yeterli kabul edilmedi.
- İçten seçilen prosedür recall %70,4, specificity %50; seçim kararsızlığı açık raporlandı. 179 yazılım testi geçti, 96mA test açılmadı.

## Tur 29 sonunda planlanan işler
1. Aynı 37 kayıtta yeni model taramasını durdurup gerçek hız/akım/gerilim dağılımlarını incelemek.
2. Sağlıklı çalışma kapsamının eksiklerini ölçmek; gerektiğinde yeni bağımsız sağlıklı oturum gereksinimini belirlemek.
3. İki hedefi birlikte sağlayan doğrulanmış yöntem henüz yok; sonuçları bağımsız test başarısı gibi sunmamak.

## Tur 30 — 20 Ekim 2026 — ölçülmüş çalışma koşulları
[Koşul karşılaştırması](work/operating-context-v1/README.md).

- Hedef recall ve specificity için ayrı ayrı >%85; bu grupta en az 23/27 ve 9/10 doğru.
- Gerçek kaynak PG/akım/gerilim özetleri eklendi. Titreşim+koşul: accuracy %89,2, recall %96,3, specificity %70. Ortak hedef karşılanmadı.
- Titreşim %74,1/%90; koşul-only %59,3/%20. Tamamen koşul shortcut'ı olmadığı garantisi verilmedi.
- 181 yazılım testi geçti; 96mA testi korunuyor, ham veri/firmware değişmedi.

## Tur 30 sonunda planlanan işler
1. Titreşim ve koşul adaylarının karar ayrışmasını kayıt bazında incelemek; birleşimi dış değerlendirme etiketleriyle ayarlamamak.
2. İç doğrulama kararsızlığı ve ek bağımsız sağlıklı/kalibrasyon oturumu gereksinimini açık tutmak.
3. Recall ve specificity ikisi de >%85 olmadan hedef tamamlandı dememek; korunmuş test ve fiziksel doğrulama ayrı kapılar.

## Tur 31 — 20 Ekim 2026 — 15 aile, 30 tamamlanan karşılaştırma
[Ortak tablo](work/classifier-benchmark-v1/README.md).

- Lineer/discriminant/NB/SVM/KNN/ağaç/ensemble/MLP/anomali aileleri iki girdiyle denendi. İlk QDA iki hatası korundu, sabit shrinkage ile tekrar çalıştı.
- Ortak >%85 hedefi yok. KNN titreşim %85,2 recall/%80 specificity; SVM+koşul %96,3/%70. Bütün adaylar ve içten model seçimi raporlandı.
- 182 yazılım testi geçti; 96mA testi korunuyor. Sonuçlar geliştirme aşamasıdır.

## Sonraki turda yapılacak — aktif sıra
1. Arıza türü/koşul bazlı hataları ve bağımsız veri kapsamını değerlendirmek; aynı 37 kayıtta sınırsız aday taramasına güvenmemek.
2. Fiziksel grup kimlikleri ve bağımsız sağlıklı oturum gereksinimini somutlaştırmak; korunmuş testi model seçimi için kullanmamak.
3. Yeni özellik/derin ağ çalışması varsa ayrı kayıtlı protokol; iki ölçüt >%85 olmadan tamamlandı dememek.

## Tur 32 — 21 Ekim 2026 — çalıştırılabilir çevrimdışı model

[Model ve kullanım rehberi](work/offline-candidate-v1/README.md).

- 12 sınırlı KNN varyantı; model, ölçek ve eşik seçiminde dış grup etiketleri kullanılmadı.
- Standart Manhattan KNN-3 %92,6 recall / %80 specificity: önceki KNN-3'e göre iki ek arıza yakalandı, sağlıklı yanlış alarm sayısı 2/10 kaldı. Sonradan görülen aday sonucu; bağımsız başarı iddiası yok.
- İç gruplardan model seçen prosedür %74,1 / %90. Yeniden eğitim seçim skoru %94,6 accuracy, doğrulama sonucu olarak sunulmadı.
- JSON model, bütünlük kontrolü, `offline status/replay/predict`, orijinal ham kayıttan tekrar özellik çıkarımı ve tahmin tamamlandı. Canlı cihaz veya kişisel referans entegrasyonu yapılmadı.
- 189 yazılım testi geçti; sklearn karşılaştırması, model bozulması, girdi ve test erişim engelleri sınandı. Ham healthy15 kaydı 137 pencereyle uçtan uca çalıştı; eğitim kaydı sonucu başarı hesabına katılmadı.
- Korunmuş 96mA test açılmadı. Ham veri ve dondurulmuş deney kodları değişmedi. Ürün onayı false.

## Tur 32 sonrası aktif sıra

1. Yeni bağımsız motor/oturum verisi ve yerel sensör kalitesi olmadan ürün hazır ilan edilmez. Gerekli kanıtlar çalışma rehberinde sıralandı.
2. Aynı 37 kayıtta sınırsız deneme yapıp seçim skorunu gerçek başarı gibi sunmamak; model/özellik/karar akışını yeni değerlendirmeden önce dondurmak.
3. Uygun fiziksel kayıt sağlandığında kişisel sağlıklı referans ve canlı alarm gecikmesi/sıklığı ayrı sınanır. Dış veri kayıt doğruluğu doğrudan cihaz başarısı değildir.

## Tur 33 — 21 Ekim 2026 — gerçek DeepSeek ikinci görüş deneyi

[Ölçülen sonuçlar ve özgün yanıtlar](work/deepseek-review-v1/RESULTS_TR.md).

- Kullanıcının yetkilendirdiği API ile 37 gerçek geliştirme kaydı ve 4 yapay kontrol gönderildi; 41 çağrı da başarılı JSON döndürdü. Anahtar kalıcı dosyaya yazılmadı.
- Robust/Öklid KNN-3 yüksek recall adayı yeniden üretildi: TP27/FN0/TN7/FP3. Aynı görülmüş geliştirme kayıtlarında seçilmiş etiketli sınıflandırıcıdır; bilinmeyen anomali garantisi yok.
- Gerçek etiketler, dosya adları, ilk kararlar ve skorlar API'den gizlendi. Sağlıklı referanslar dış grubun dışından ve aynı nominal koşuldan sağlandı. İstem, paketler ve iki karar politikası çağrılardan önce kaydedildi.
- DeepSeek 30 ilk aşama uyarısında 28 anomaliyi destekliyor, 2 belirsiz dedi. Üç yanlış alarmı da destekledi. İki belirsiz de gerçek arızaydı. Belirsizler korunursa %100/%70; yalnız AI onayı sayılırsa %92,6/%70. Yanlış alarmda iyileşme yok.
- Dört yapay senaryo doğru yanıtlandı; gerçek kayıt başarısına eklenmedi. 194 yazılım testi geçti. 96 mA test ve dondurulmuş kodlar değişmedi.
- API'nin nihai alarm kararını yönetmesi kabul edilmedi. Sonuçlar geliştirme deneyi olarak saklandı; başarısızlığı gizlemek için aynı kayıtlarda istem ayarlanmadı.

## Tur 33 sonrası aktif sıra

1. Gerçek motorun sağlıklı referans kapsamı, montaj ve zamanlama doğrulaması hâlâ ana eksik. API açıklaması bu kanıtların yerine geçmez.
2. İkinci aşama kullanılacaksa bağımsız olaylarda kaç yanlış alarmı elediği ve kaç gerçek anomaliyi ertelediği birlikte ölçülmeli; belirsizlik sağlıklı sayılmamalı.
3. Bu deneydeki istem/temsil nihai alarm filtresi olarak kullanılmaz. Yeni alternatif ayrı protokol ve değerlendirme ayrımı gerektirir.

## Tur 34 — 21 Ekim 2026 — zenginleştirilmiş DeepSeek girdileri

[Sonuçlar ve kayıt bazlı gerekçeler](work/deepseek-variations-v1/RESULTS_TR.md).

- Dört varyasyonun 37’şer değerlendirmesi tamamlandı: 148 geçerli yanıt, teknik tamamlamalarla 170 istek denemesi. Başarılı kararlar tekrar sorgulanmadı.
- Yalnız onay alarm sayılırsa recall/specificity: dengeli talimat %70,4/%90; oranlar %74,1/%70; etiketli örnekler %81,5/%70; grafik+düşünme %85,2/%70.
- Belirsizde uyarı korunursa ilk üçü %100/%70, sonuncusu %96,3/%70. Hiçbiri iki hedefi birlikte karşılamadı. Hiçbir yanlış alarm açık sağlıklı kararıyla temizlenmedi; son varyasyon bir gerçek arızayı yanlış temizledi.
- Dengeli talimattaki iki daha az yanlış alarm belirsiz ertelemesidir; sekiz gerçek arıza da ertelenmiştir. Sağlıklı tanıma başarısı gibi sunulmadı.
- 198 yazılım testi geçti; istem/paket/görsel, kaynak önbellekler ve dondurulmuş kodların hash’leri doğrulandı. Korunmuş test açılmadı; ürün onayı false.

## Tur 34 sonrası aktif sıra

1. API nihai alarm filtresi olarak kullanılmayacak; açıklama ve ek ölçüm önerisi rolüyle sınırlı kalacak.
2. Aynı 37 kayıtta sınırsız istem/model araması yerine fiziksel motor kimliği ve bağımsız sağlıklı oturum kapsamı sağlanacak.
3. Yeni oturumlarda önceden dondurulan sistem; olay bazlı recall, yanlış alarm/saat, gecikme ve belirsizlik oranıyla sınanacak. Korunmuş test model seçimi için kullanılmayacak.

## Tur 35 — 21 Ekim 2026 — hassas sapma skoru ve yerel ikinci kontrol

[Sonuç raporu](work/two-stage-v1/RESULTS_TR.md).

- Sağlıklı referanstan 0–100 monoton sapma skoru; pencere maksimumu, süreğen sapma ve komşu pencere değişimi. Titreşim/akım/hız/gerilim gerekçeleri; sıcaklık mevcut değil.
- Ayrı KNN-3 kontrol modeli, güçlü sapma koruması, kullanıcı gösterim eşiği, JSON arayüzü/CLI ve çevrimdışı HTML inceleme ekranı eklendi.
- 3 dış grup, 9 eşik, iki aşama ayrı raporlandı. Varsayılan 30: TP27/FN0/TN0/FP10. Kontrol ana deneyde hiçbir uyarıyı elemedi. 70 eşik: TP18/FN9/TN4/FP6.
- 3 arıza ailesi × 3 grup ek tanı deneyi: rear_ball eğitimden çıkarılınca kontrol modeli 1/9 gerçek arızayı yanlış temizledi. Yeni arıza garantisi yok.
- 27 yeni, toplam 225 yazılım testi geçti. Kaynaklar ve dondurulmuş kod korundu; API/seri port çağrısı yok. Yeni prototip önceki modelin yerine geçirilmedi.

## Tur 35 sonrası aktif sıra

1. Hassasiyetin arttığı ama yanlış alarm ayrımının başarısız olduğu açık tutulacak; ürün hazır denmeyecek.
2. Gerçek motorun sağlıklı koşul kapsamı ve sensör gürültü tabanı için bağımsız kayıt gereksinimi karşılanacak.
3. Pencere/süreklilik/olay birleştirme ve ikinci modelin yeni arızayı yanlış temizlemesi bağımsız oturumlarla sınanacak; alarm/saat ve gecikme ölçülecek.

## Tur 36 — 21 Ekim 2026 — düşük doğruluğun tasarım denetimi

[V1 denetimi ve sonuçlar](work/two-stage-audit-v1/README.md).

- 30 puanın yaklaşık 1,29 ölçek birimine karşılık geldiği, maksimum özellik/pencere puanlamasının sağlıklıyı şişirdiği ve .10 kontrol şartını hiçbir sağlıklının karşılamadığı saptandı.
- Sabit .10 yerine iç gruplarda ≥%95 recall hedefli eşik: TP27/FN0/TN5/FP5. Güçlü sapma inceleme korumasıyla TN4/FP6. Eski TP27/TN7 sonucu geçilmedi; yeni aday onun yerine geçirilmedi.
- Bilinen arıza puanı ile genel sapma indeksi ayrıldı; ikisi de olasılık değil. Altı yeni test dahil 231 test geçti.
- Korunmuş test ve dondurulmuş kod korundu. Aynı geliştirme verisindeki düzeltme bağımsız doğrulama diye sunulmadı.

## Tur 36 sonrası aktif sıra

1. Eski yüksek yakalama sınıflandırıcısını sabit karşılaştırma olarak korumak.
2. Genel sapma puanını bağımsız sağlıklı koşul/oturum dağılımıyla kalibre etmek; tek maksimumun otomatik arıza hükmü olmasını kaldırmak.
3. Yeni arıza ailesinin ikinci modelce yanlış temizlenmesini, olay bazlı recall/yanlış alarm ve gecikmeyi ayrı kabul kapıları olarak ölçmek.

## Tur 37 — 21–22 Ekim 2026 — araştırma, veri genişletme ve model paketi

[Birleşik rapor](work/personal-monitor-v1/RESULTS_TR.md).

- Birincil araştırmalar ve resmi sklearn/SciPy belgeleri incelendi; sızıntısız grup seçimi, eşik kalibrasyonu ve normal referans ayrımı uygulandı.
- Dar 37 kayıtta 20 düşük bant + 2 yüksek bant tanı konfigürasyonu; 145 geniş kayıtta 8 genel aday; 9 sağlıklı tanıtım kaydı dışında 136 hedefte 8 kişisel aday denendi.
- Korunmuş 96 mA dışarıda kaldı. 500/1000/1500 RPM, 19/38/64/128 mA, mait/clean kapsamında 145 kayıt ve 4120 pencere hazırlandı; ham kayıt değiştirilmedi.
- Kişisel senaryoda içten model seçiminin dış sonucu TP96/FN12/TN15/FP13, %88,9 recall/%53,6 specificity. Hedef geçilmedi. Yeniden eğitim için kişisel enerji + ExtraTrees128 seçildi; bu seçim skoru bağımsız başarı değildir.
- Üç arıza ailesi dışlama deneyi tamamlandı; yakalama front_ball 32/36, rear_ball 33/36, misalignment 26/36. Aynı sağlıklı kontroller tekrar kullanıldı; bağımsız 192 kayıt gibi toplanmadı.
- Taşınabilir JSON model, iki bağımsız başlık, CLI, eşik ekranı ve rapor hazırlandı. Yeni sapma başlığı arıza uyarısını veto etmez. 33 yeni testle toplam 264 test geçti.
- Ham hedef+referans yeniden çıkarımı önbellek tahminiyle birebir eşleşti. Paket yazılımı çalışır; saha/performans kabulü false. Önceki model değiştirilmedi.

## Tur 37 sonrası aktif sıra

1. Tam hazır saha modeli elde edilmediğini açık tutmak; başarılı görünen seçim skorunu nihai doğruluk diye sunmamak.
2. Fiziksel motor ve montaj kimliği belli bağımsız sağlıklı oturumlar, koşul geçişleri ve insan tarafından doğrulanmış olay kayıtlarını sağlamak.
3. Canlı adaptörü, olay birleştirmeyi ve kişisel referansı bu yeni veride sınamak; yanlış alarm/saat, gecikme ve yeni arıza yakalamayı ayrı kabul kapıları yapmak.

## Tur 38 — Fizik/güç-devir prototipi, 22 Ekim 2026

Kullanıcının fizik tabanlı model oluşturup mevcut büyük veride deneme isteği uygulandı.
[Rapor](work/physics-monitor-calibrated-v1/README.md).

- 145 kaynak dosyanın SHA doğrulamasıyla 1.545.293.276 bayt / 16.852.136 satır yeniden okundu; 4120 kesintisiz elektrik/devir penceresi çıkarıldı. 96 mA açılmadı.
- Kaynağın INA226 ölçümü DC sürücü girişinde. PWM, faz akımları ve sıcaklık yok; fırçalı DC sargı denklemi bu BLDC verisine uygulanmadı.
- Nominal tork ile yaklaşık fren yük yüzdesini çarpmak 37/37 sağlıklı kayıtta tahmini çıkış gücünü ölçülen giriş gücünün üstüne taşıdı. Bu fizik varsayımına kabul verilmedi; ilk çıktılar saklandı.
- Sağlıklı örneklerdeki tutarsızlıktan sonra, sınıflandırma sonucu görülmeden ikinci protokol yazıldı: negatif olmayan güç/devir/yük katsayıları yalnız sağlıklı eğitim kayıtlarından öğrenildi. Tam fizik modeline eşdeğer değildir.
- İki yaklaşım × iki alarm sürümü çalıştırıldı. Gruplar dışarıda tutularak sağlıklı iç doğrulama %95 yüzdeliğinden eşik belirlendi; arızalı etiketler fit/eşik hesabına katılmadı.
- Kalibre güç modeli: TP8/FN100/TN35/FP2 = %7,4 yakalama / %94,6 sağlıklıda alarmsızlık / %29,7 genel doğruluk. Güç+devir: TP5/FN103/TN34/FP3 = %4,6 / %91,9.
- 15 hedefli test geçti, atlanan test kalmadı. Etiket sızıntısı, dış grup ayrımı, birim dönüşümü, sentetik güç kaybı, geçersiz ölçüm ve JSON eşdeğerliği kontrol edildi. Önceki sabitlenmiş altı dosya SHA'sı değişmedi.
- Saha onayı yok; bu yeni aday kabul edilmedi. Titreşimden gelen arıza kanıtının yerini basit DC giriş gücü/devir kalıntısı almamalı. Bu deney PWM geçişlerini, farklı motor ailelerini veya gerçek saat başına yanlış alarmı ölçmedi.

## Tur 39 — Araştırma ve yöntem kararı, 22 Ekim 2026

[Yöntem kararı](docs/YONTEM_KARARI_20261022.md) yazıldı. Ana yol titreşim özelliklerinden öğrenme, çalışma koşulu dikkati ve yerel referans olarak sabitlendi. Salt fizik ve LLM hakemliği ana yoldan çıkarıldı. İlk kontrollü sınıflandırıcı ExtraTrees; önce referans uygulama ve orijinal/hedef bant deneyi. 50 GB koleksiyonun tamamıyla eğitim yapılmış gibi yorumlanamayacağı kaydedildi. Kaynaklar ve kabul/durma koşulları belirlendi. Bu tur yeni model eğitimi, veri indirme veya firmware değişikliği yok.

## Tur 40 — Koleksiyondan eğitim ve teslim, 22 Ekim 2026

[Rapor](work/collection-training-v1/README.md). CWRU116, KAIST yük45,
KAIST hız8, OpenBLDC145, Ottawa128 olmak üzere 442 kayıt işlendi.
Her bantta 12.971 pencere; full ve low100 için kaynak başına beş, toplu bir
model olmak üzere 12 JSON model üretildi. Kaynak kapsayıcıları 10,831 GB,
seçili açılmış ölçüm dosyaları 11,067 GB; yerel tamamlanmış koleksiyon 41,316 GB.
Bütün 50 GB kullanıldığı iddia edilmedi. Korunan 96 mA kayıtları açılmadı.

- Birincil, kaynak ailesi dış testi: full TP321/FN59/TN0/FP62;
  low100 TP358/FN22/TN5/FP57 (%94,2 recall, %8,1 specificity, %82,1 accuracy).
- KAIST iki alt kaynak dış testte aynı ailede tutuldu. Eşik yalnız iç
  kaynak-dışı tahminlerle seçildi. Aynı-kaynak koşul testleri ayrı raporlandı;
  yüksek skorlar bağımsız fiziksel motor başarısı sayılmadı.
- 12 yazılım testi geçti. 12 model yüklenip çıkarım çalıştırıldı. İki toplu
  modelin 1307'şer pencere tahmini sklearn ile en çok 2e-15 farkla eşleşti.
  Ham CSV giriş yolu doğrulandı. Bunlar model doğruluğu ölçümü değildir.
- Önceki altı sabit dosya değişmedi. Firmware veya motor kontrolü değiştirilmedi.
- Performans kabulü false. Eğitim tamam; hedef sensör profili, ölçülmüş RPM,
  yerel sağlıklı kalibrasyon ve bağımsız motor/saha kabulü tamamlanmış değil.

## Tur 41 — Yerel motor referans testi, 24 Ekim 2026

App/PC/motor_reference.py ve MOTOR_REFERENCE_TR.md eklendi. Varsayılan21
aşama: PWM0/40/55/70, artan/azalan/tekrar, üç dur-kalk, ısınma/soğuma.
18,5 dakika bekleme + geçişler. Gerçek ölçümler App/Data/motor-reference/
altında oturum bazında kaydedilecek; UART tek sahibi bu araç olacak.
Ham SQLite/CSV, komut ve faz etiketleri, yapılandırma, kalite/istatistik
raporu ve insan inceleme şablonu üretir. Sağlıklı etiketi/model güncellemesi yok.
12 yeni test +6 mevcut hardware yardımcı testi geçti (18). Komut hatası,
Ctrl+C, close hatası, reset/deadline, sensör kaybı, stall ve veri dışa aktarımı
sahte cihazla sınandı. Canlı test bu tur çalıştırılmadı, yeni sensör verisi
toplanmadı; kullanıcıya --run komutu verilecek. Firmware değişmedi.

24 Ekim genişletilmiş profil:31 aşama,46dk03s programlı süre,1 yüzde puanı/2s hareket rampası; normal duruş önce40% sonra STOP. Hata/Ctrl+C doğrudan STOP. 21 yazılım testi geçti. Kullanıcıya komut verildi; bu genişletilmiş profil henüz donanımda çalıştırılmadı. Önceki tamamlanmış oturum156597 kayıt içerir; referans adayıdır.

24 Ekim motor-1 entegrasyon teslimi: service modülü,336 referans/184 kalibrasyon penceresi, ayrı kısa oturumda175/196 eşik altı ve16 kapsam dışı. Genel değerlendirme motoru + yerel profil; sağlık onayı bekliyor.12 yazılım testi, HTTP doğrulaması ve5 sentetik sapma kontrolü geçti. Akış adaptörü eklendi; fiziksel canlı entegrasyon yok. Paket ayrı klasörde test edildi: releases/motor-1-api-2026-10-24.zip. Gerçek fault recall ve saha onayı bilinmiyor.

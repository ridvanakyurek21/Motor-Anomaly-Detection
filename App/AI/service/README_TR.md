# Genel değerlendirme motoru + motor-1 profili

Bu teslim, ortak değerlendirme kodu ve yerel motor ölçümlerinden öğrenilmiş
profil içerir. Genel motor, farklı motorların ayrı referanslarıyla tekrar
kullanılabilecek yazılımdır; verisiz bütün motorların arızasını bilen bir model
değildir. Mevcut motor-1 profili deneysel, yerel entegrasyon adayıdır.

## Çalıştırma

Python3.11+; bu servis için ek Python paketi gerekmez. Proje kökünde:

```bash
python3 -m App.AI.service status
python3 -m App.AI.service evaluate --request App/AI/work/motor-1-v1/example-request.json
python3 -m App.AI.service.server --port 8765
```

Sunucu çalışırken ikinci terminalde:

```bash
curl -s http://127.0.0.1:8765/health
curl -s http://127.0.0.1:8765/v1/profiles
curl -s http://127.0.0.1:8765/v1/evaluate \
  -H 'Content-Type: application/json' \
  --data-binary @App/AI/work/motor-1-v1/example-request.json
```

Sunucu localhost üzerinde çalışır. Web/mobil backend bu sözleşmeye bağlanabilir;
telefonun kendisindeki127.0.0.1 PC değildir. Uzak erişim, kimlik doğrulama ve
uygulama dağıtımı bu yerel servis tesliminde kurulmadı. Motor kontrol API'si yok;
servis UART açmaz, motoru sürmez, firmware yüklemez veya çevrimiçi kendini eğitmez.

## Veri sözleşmesi

`openapi.json` endpoint sözleşmesini, gerçek `example-request.json` tam örneği içerir.
Her istekte aynı boot'a ait5 saniyelik pencere, beş sensörün zaman damgalı
örnekleri ve PWM/çalışma durumu gerekir. `App.PC.api_v1.decode_sample` çıktıları
`samples` listesine doğrudan uygundur. İstek motor_id,device_uid,mounting_label,
load_label ve configuration ile profile bağlanır. Zamanlar cihaz uptime'ı µs'dir.

Durumlar: `steady`, `stopped`, `transition`. Komut değişiminden sonraki10 saniye
ve pencere içindeki komut değişiklikleri transition olarak işaretlenir. Pencerenin
sonundaki komut PWM'si kullanılır. Örnekleme zamanları korunmalıdır; arayüzün
15 saniyede bir bastığı son değerler model girdisi değildir.

Aktif UART sahibi uygulama pencereyi oluşturup API'ye göndermelidir. Bu sürümde
canlı UART→API köprüsü bağlanmadı; HTTP yolu gerçek kayıt örneğiyle doğrulandı.
Eksik sensör, sıra/zaman boşluğu, sürücü hatası, beklenmeyen range bayrağı,
NaN ve yanlış profil422/invalid_data döndürür. Yeni yük, ters yön veya farklı
montaj için aynı profille karar verilmez. NTC/encoder kalibrasyon uyarıları
profile kaydedilir; bunlar fiziksel kalibrasyon onayı değildir.

## Öğrenme ve skor

5 saniyelik çakışmayan pencereler kullanılır. Özellikler ADXL eksenlerinin AC
standart sapması, akım ortalama/standart sapması, besleme gerilimi, RPM ortalama/
standart sapması, NTC−ortam sıcaklığı ve ortam sıcaklığıdır. Basınç/nem ham
veride korunur; ilk modelde motor arızasının belirleyicisi olarak kullanılmaz.

Aynı çalışma durumu ve yakın PWM'deki en çok25 referans penceresinin medyanı/MAD'i
beklenen davranışı tanımlar. Ölçekler sabit gürültü alt sınırlarıyla korunur.
En az8 uygun referans yoksa model puan üretmez; `outside_reference_coverage`
döndürür. Kalibrasyon bölümlerinin95.yüzdeliği tek ölçek belirler. Skor
`100*z/(z+kalibrasyon_ölçeği)` olup **arıza olasılığı değildir**.

İkinci aşama bağımsız eğitilmiş başka bir AI değildir: sensörlerin birbirini
destekleyip desteklemediğini raporlayan deterministik kanıt kontrolüdür. Birinci
uyarıyı veto etmez. Ayrı doğrulayıcı model eğitecek etiketli arıza/yanlış alarm
verisi henüz yok. Kullanıcı threshold0..100 seçebilir; profil limit ihlalleri
filtreyle gizlenmez. Mevcut0,70A/45°C sınırları deney ayarlarıdır, motorun anma
sınırlarının belgesi değildir.

## Sonuçların yorumu

- `within_observed_reference`: gözlenen referansa yakın; sağlıklı olduğunun kanıtı değil.
- `review`: sapma eşiği aşıldı; açıklamalar ve sensör skorları gösterilir.
- `limit_exceeded`: profil deney sınırı aşıldı; insan incelemesi gerekir.
- `outside_reference_coverage`: yeterli benzer durum yok, skor null.
- `invalid_data`: veri/profil uyumsuzluğu, skor null; bunu sağlıklıya çevirmeyin.

Durum, skor, sensor_scores, explanations ve second_stage alanları mobil/web
kartlarına aktarılabilir. Eşik slider'ı arıza olasılığı filtresi diye adlandırılmaz.

## Tekrarlama

```bash
python3 -m App.AI.service.build
python3 -m unittest Tests.Application.test_motor_ai_service -v
python3 -m App.AI.service.verify
```

Build ham oturumların hash'lerini kontrol eder. Uzun oturumun reference/thermal
bölümleri öğrenme; validation bölümleri kalibrasyondur. İlk kısa oturum yalnız
ayrı değerlendirmedir. Bu iki oturum aynı fiziksel motor ve kurulumdadır.
Kalibrasyon ve eğitim aynı oturumdan olduğundan fiziksel bağımsızlık iddiası yoktur.
Mevcut sonuçları iyileştirmek için eşik/yöntem araması yapılmadı.

Önceki50GB koleksiyon modelleri kaynak aktarım testlerinde yüksek yanlış alarm
üretti; canlı kararın varsayılan parçası yapılmadı. Bu profilin yeni öğrenmesi
iki yerel oturumdan gelir. Genel motor veri setleri silinmedi.

## Kabul sınırı

Çevrimdışı eğitim ve yerel HTTP entegrasyonu çalışır. Gerçek arıza yakalama
oranı, yeni gün/oturumdaki yanlış alarm/saat, kalibrasyon doğruluğu ve canlı
UART entegrasyonu doğrulanmadı. `deployment_approved=false` ve
`reference_health_verified=false` bilerek korunur. Kullanıcının gözlemlediği
sürtünme/gevşeme/dokunma olayları incelenmeden tüm kayıt sağlıklı etiketlenmez.
Tam saha ürünü onayı verilmiş değildir.

## Akış adaptörü

`stream.StreamMonitor(model)` mevcut UART sahibine gömülebilir. Başarılı gerçek
komut sonuçları `command(reply)`, decode edilmiş sensör örnekleri `sample(row)`
ile verilir. `sample` tamamlanan5 saniyelik pencerelerin değerlendirmelerini
liste olarak döndürür. Pencere ancak beş sensör de sınırı geçince kapanır.
Akış adaptörü yeni UART sahibi oluşturmaz. Reset, geç gelen kanıt veya aşırı
kuyrukta hata verir; uygulama bunu veri kalitesi sorunu olarak göstermelidir.
Adaptör kayıt örneğiyle test edildi; fiziksel canlı bağlantıya henüz gömülmedi.

## Teslim sonucu —24 Ekim2026

Model336 öğrenme penceresiyle oluşturuldu.184 kalibrasyon penceresinin177'si
referans kapsamındaydı. Ayrı kısa oturumdan212 değerlendirilebilir pencere
çıktı;196'sı model kapsamındaydı. Bunların175'i eşik altında,21'i inceleme
istedi: %89,29 gözlenen referans kabulü. Kapsam dışındaki16 pencere sağlıklı
sayılmadı. Her pencere5 saniyedir. Bunlar sağlık etiketi doğrulanmamış kayıtlar
olduğundan oran gerçek specificity veya arıza doğruluğu değildir.

12 yazılım testi, gerçek HTTP gidiş-dönüşü ve beş sentetik sapma kontrolü geçti.
Yapay titreşim×4,akım+0,15A,RPM÷2,NTC+10°C,besleme−3V senaryoları inceleme
üretti. Sabit bir örnek üzerindeki bu beş örnek gerçek arıza başarısını kanıtlamaz.
Mobil/web arayüz geliştirmesi bu sözleşmeyle başlayabilir; saha kabulü beklemededir.

## Gözetimli canlı UART müdahale deneyi

`python3 -m App.AI.service.live --port /dev/ttyUSB0 --minutes 15`

Bu ayrı terminal uygulaması UART'ın tek sahibidir; diğer UART konsollarını kapatın.
Başlangıç STOP'tur; motor otomatik dönmez. `READY` sonrası ilk60s dokunmadan bekleyin.
`begin vibration` veya `begin temperature` yazarak müdahaleden ÖNCE işaretleyin;
15–20s kontrollü müdahaleden sonra `end` yazın. Sonra30s dokunmadan bekleyin.
Alev,çakmak veya dönen şaftla temas kullanmayın. NTC için el temasıyla başlayın;
yeterli sıcaklık farkı oluşmayabilir, bunun algılanmaması tek başına model hatası değildir.
Sensörü sökmek/montajı değiştirmek profil uyumluluğunu bozar; müdahale tipi olarak kaydedilir.

İsterseniz `run 40` gibi40..70 arasında PWM komutu verebilirsiniz. İlk40% kalkış,
sonrası1 yüzde puanı/2s rampa; rampadan sonra15s bekleyip müdahaleyi işaretleyin.
`stop` doğrudan STOP; `quit` veya Ctrl+C motoru durdurmayı dener ve rapor yazar.
0,70A/45°C, veri tazeliği, reset ve sürücü kontrolleri korunur.

Her5s pencere için OK,ALARM veya DATA yazılır. DATA model puanı üretilemediğini
gösterir; sağlıklı veya yakalanan anomali diye sayılmaz. BME1Hz kapanışını beklemek
çıktıya ek gecikme getirir; kısa darbeler5s özet içinde zayıflayabilir.
`App/Data/motor-live/` altında ham decode edilmiş samples.jsonl,events.jsonl ve
report.json saklanır; orijinal payload'lar ortak bench-history.sqlite içinde kalır.
Rapor işaretli müdahale başına algılandı/algılanmadı/puanlanamadı ve işaretsiz
pencerelerdeki inceleme sayısını ayırır. Müdahaleler doğrulanmış motor arızası
değildir. Mevcut yanlış alarmla çakışan bir müdahale nedensellik kanıtlamaz.
Canlı motor deneyi bu aracın birim testleriyle yapılmış sayılmaz.

Otomatik çalışma: `python3 -m App.AI.service.live --port /dev/ttyUSB0 --minutes 15 --auto-pwm 40`.
Ön kontrolden15s sonra40% PWM başlar; daha yüksek hedefte1 puan/2s rampa uygulanır.
`stop` bekleyen otomatik başlangıcı da iptal eder. Her pencerede Türkçe sapma
nedeni ve PWM/RPM/akım/NTC gösterilir. Müdahale işaretlemek zorunlu değil;
işaretsiz denemeden algılama yüzdesi hesaplanamaz. Sıcak sensör önce soğutulmalıdır.

## Geçiş karşılaştırması düzeltmesi

Motor-profile-v2, komut geçmişinden startup/stop/acceleration/deceleration ayrımı
yapar. Farklı geçiş aileleri birbirinin referansı olmaz. Yeterli karşılaştırma
olmayan kalkış puanlanmaz; bu sırada akım/sıcaklık koruması devam eder.
83,51 puan veren gerçek kalkışın661 ham örneği yeniden oynatıldı: yeni sonuç
outside_reference_coverage. Bu, kalkışın sağlıklı olduğunun doğrulanması değildir;
yanlış referansla üretilen alarmın yerine açık kapsam bildirimi konmuştur.
Yeni değerlendirmede183 desteklenen/29 kapsam dışı pencere var. Desteklenen174
pencere eşik altında,9 pencere inceleme istedi. Önceki%89,29 ile doğrudan başarı
artışı diye kıyaslanmaz: kapsam değişti ve bu kayıtlar artık geliştirmede görüldü.
Yeni bağımsız test gerekir. Eski model/sonuçlar before-transition-fix dosyalarında saklı.

### Canlı testte alarm/STOP ayrımı — güncel

Kullanıcının kontrollü müdahale deneyi isteğiyle service.live için ADXL sayısal
büyüklük ve NTC45°C deney eşiği artık otomatik motor STOP nedeni değildir.
Eşikler model çıktısında uyarı/limit aşımı olarak kalır; sıcaklık koruması
motoru durdurmaz. Önceki canlı testte45°C STOP açıklamasının yerini bu kural alır.
Akım0,70A, geçersiz ADC, sürücü/range hatası, reset, sensör/iletişim kaybı ve
stall kontrolleri durdurucu kalır. Standart referans toplama testlerinin koruması
değişmedi. Açık alev kullanmayın; gözetim ve fiziksel durdurma operatöre aittir.

Yönergeli deney: `python3 -m App.AI.service.live --port /dev/ttyUSB0 --minutes 8 --auto-pwm 40 --guided`.
Hazırlık sonrası60s başlangıç, ardından otomatik40% PWM; yeşil yönergelerle
iki hafif titreşim ve iki el teması denemesi yapılır. Anomali mesajları kırmızı,
puanlanamayan veri sarıdır. Yönergelerin uygulanması otomatik doğrulanmaz;
işaretsiz denemeden başarı yüzdesi çıkarılmaz.8dk sonunda normal kapanışta STOP
verilir. Gerçek sensör hataları ve koruyucu duruşlar iptal edilmez.

## Canlı alarm politikası v3

Ham model puanı değişmedi. Canlı StreamMonitor kırmızı alarm için aynı sensörde
üç ardışık5s pencere ister;90+ sensör puanı veya profil limit aşımı bekletilmez.
Tekil aday sarı SAPMA İZLENİYOR olarak korunur. Veri boşluğu veya çalışma bağlamı
değişimi sürekliliği sıfırlar. Bu katman arızayı doğrulamaz; devam eden sapmayı
ayırt eder.15s gözlem süresi kısa anomalileri geciktirebilir/kaçırabilir.

Kullanıcının müdahalesiz bildirdiği son oturumun ısıtma öncesindeki5 aday sapması
retrospektif oynatmada0 kırmızı alarm ve5 sarı aday oldu. Isıtma yönergesi gerçek
müdahale başlangıcının yaklaşık sınırıdır. Kayıt geliştirmede kullanıldığı için
bu sonuç bağımsız doğruluk ölçümü değildir; dosya alarm-policy-audit.json.

/v1/evaluate tek pencerenin ham skorunu döndürür. /v1/evaluate-sequence endpoint'i
`{"windows":[...istekler...]}` ile sıralı, çakışmayan1..128 pencereye aynı alarm
politikasını uygular. Bellek yalnız batch kapsamındadır; her istekte sıfırlanır.
Canlı sürekli kullanımda StreamMonitor nesnesi aynı akış boyunca tutulmalıdır.
Model ve API halen saha onaylı değildir; gerçek fault recall bilinmiyor.

### Yalnız model çıktısı

`python3 -m App.AI.service.live --port /dev/ttyUSB0 --minutes 8 --auto-pwm 40 --model-only`

Terminalde yalnız öğrenilmiş modelin eşiği geçen ham sapma puanı ve sayısal
özellik dayanakları kırmızı JSON olarak gösterilir. Üç pencere karar filtresi
bu görüntüye uygulanmaz; ham model skoru kullanılır. Bu seçenek model doğruluğunu
artırmaz. Serbest metin üreten LLM bağlı değildir. Normal durum, sabit limit,
koruyucu duruş ve hazırlık mesajları console-*.log dosyasına yönlendirilir;
koruyucu duruşların kendisi devre dışı bırakılmaz. `--guided` ile birlikte kullanılmaz.

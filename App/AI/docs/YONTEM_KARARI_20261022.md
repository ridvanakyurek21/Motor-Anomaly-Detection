# Yöntem kararı — 22 Ekim 2026

Durum: Geliştirme yönü seçildi; yeni başarılı model üretildiği iddiası yok.
Bu belge bir sonraki geliştirme döngüsünü sınırlar. Önceki deneyler korunur.

## Karar

Ana yöntem: **çalışma koşulunu dikkate alan titreşim özelliklerinden öğrenen
makine öğrenmesi**. Eldeki uygun etiketli kaynaklar geliştirme/eğitim için,
kendi motorumuzun doğrulanmış sağlıklı oturumları yerel referans ve ayrı
kalibrasyon için kullanılacak. Fizik bilgisi sinyal işlemede ve açıklamada,
üreticiye dayanan sınırlar yardımcı uyarılarda kullanılacak.

Bu, 50 GB dosyayı tek modele körlemesine vermek veya yalnız motor denklemiyle
bütün arızaları bulmak değildir. Gigabayt değil, bağımsız ve anlamı doğrulanmış
motor/kusur/oturum çeşitliliği belirleyicidir. Kaynaklar önce ayrı değerlendirilir.

İlk kapsam mekanik titreşim belirtileridir: kaynak etiketlerinin desteklediği
rulman, hizasızlık ve dengesizlik. İlk sürüm tüm AC/DC/servo/step motorlarda
her arızayı tanıyan veya arızanın zamanını öngören ürün olmayacak.

## Neden bu karar?

1. Yerel raporlar koleksiyonun tamamıyla eğitilmiş evrensel bir modeli değil,
   ağırlıkla OpenBLDC'nin sınırlı geliştirme gruplarını değerlendiriyor.
2. Kişisel titreşim deneyinin model-seçim prosedürü 96/108 arızayı yakaladı,
   15/28 sağlıklıda alarm vermedi. Kabul edilmedi, fakat bu veride güç modeli
   yerine titreşimi ana kanıt olarak incelemeyi destekliyor. Kapsamlar farklı;
   oranlar birebir kontrollü üstünlük karşılaştırması değildir.
3. Güç modeli 8/108 arızayı yakaladı, 35/37 sağlıklıda alarm vermedi. Denenen
   sade güç modeli ana dedektör olarak reddedildi; tüm fizik yöntemleri değil.
4. Zarf deneyi zaten yapıldı. Ancak 80–450 Hz sabit taşıyıcı bant, geometri
   bilgisi olmaması ve kurtogram kullanılmaması nedeniyle MathWorks örneğinin
   birebir replikasyonu değildi. Aynı deneyi yeni isimle tekrarlamak çözüm değil.
5. Düşük bant deneyinde yaklaşık 35 Hz sınırı vardı. Erken rulman darbelerinin
   yüksek frekanslı rezonans bilgisi bu temsile sığmayabilir. Bu bir darboğaz
   hipotezidir; bütün başarısızlığın nedeni olarak henüz kanıtlanmadı.

## Sabit geliştirme hattı

1. Birim, örnekleme, sensör yeri, zaman/sıra, doygunluk ve kaynak kimliği kontrolü.
   Kusur darbeleri aykırı değer diye silinmeyecek. Eksik kanal uydurulmayacak.
2. Titreşim için zaman ve spektrum özellikleri. Ölçülen RPM varsa devirle
   ilişkili frekans/order özellikleri; uygun bant ve geometri varsa zarf ve
   rulman kusur frekansı özellikleri. RPM/geometri yoksa türetilmiş gibi gösterilmez.
3. İlk kontrollü ML uygulaması **ExtraTrees**: mevcut altyapısı ve denetlenebilir
   özellik girdileri nedeniyle mühendislik başlangıç seçimi. Evrensel en iyi
   algoritma olduğu iddia edilmiyor. İlk döngüde sinir ağı, Transformer, LLM ve
   onlarca farklı sınıflandırıcı yarışına girilmeyecek. Önce temsil ve veri ayrımı
   sabitlenecek. Parametreler deney öncesinde protokole yazılacak.
4. İlk öğrenme hedefi etiketli sağlıklı/arıza ayrımı; arıza türü yalnız yeterli
   kaynak kanıtı varsa gösterilecek. Modelin skoru kalibre arıza olasılığı değildir.
5. Yerel, doğrulanmış sağlıklı referans çalışma koşuluna göre tutulacak. Test
   etiketleriyle referans/eşik ayarlanmayacak. Bilinen arıza sınıflandırıcısının
   dışında kalan olayları yakalama yeteneği ayrı dışlanmış-arıza testini geçmeden
   ilan edilmeyecek. Önceki novelty başlığı ek yakalama sağlamadı; hazır sayılmıyor.
6. Akım/gerilim, NTC ve ortam bilgisi kendi ölçüm anlamlarıyla ayrı kanıt ve
   limit kontrolü sağlar. Faz akımı INA226 giriş akımına; gövde sıcaklığı sargı
   sıcaklığına eşitlenmez. Bu kanallar titreşim uyarısını otomatik veto etmez.
7. İlk araştırma hesabı PC'de. STM32'nin edinim bandı, zaman doğruluğu ve
   aktarımının yeterliliği ayrı doğrulanır; model başarısı bunları kanıtlamaz.

## Koleksiyonun kullanımı

Yerel envanter 18 Ekim tarihli bir boyut sayımıdır; bu karar için tüm arşivler
yeniden hash veya içerik denetiminden geçirilmedi. Aşağıdaki roller veri kabulüne
tabidir. Önceki 50 GB ifadesi bugün yeniden ölçülmüş toplam olarak kullanılmaz.

| Kaynak | Rol | Önkoşul / sınır |
|---|---|---|
| CWRU | Yerel ilk mekanik titreşim benchmarkı; özellik hattı denetimi | Dosya/kusur grubu ayrımı; tek motorun laboratuvar sonucu saha genellemesi değil |
| KAIST değişken hızlı rulman Subset2 | İkinci kaynakta hız değişiminin etkisi | RPM zaman hizası, gerçek içerik, birimler, etiket ve fiziksel kimlik denetimi |
| OpenBLDC | Mevcut çalışma ile karşılaştırma, düşük bant ve sürücü giriş akımı uyumluluğu | Tek evrensel başarı ölçütü değil; 96 mA korunur |
| Ottawa sekiz motor | Ek koşul/kaynak stres testi | Motor kimliği ile kusur etiketi karışıyor olabilir; farklı motor sayısı tek başına bağımsız genelleme kanıtı değildir |
| KAIST faz akımı/PMSM, sıcaklık kaynakları | Sonraki elektrik/ısıl dallar | İlk titreşim modeliyle ham kanal birleştirmesi yok |
| Ses, termal görüntü ve diğer arşivler | Gelecek kapsam için korunur | Mevcut sensörlerle ölçülmeyen modalite modele girdi yapılmaz |

MathWorks'ün yayımlanmış zarf örneği MFPT verisini kullanır; CWRU çalıştırmak bu
örneğin birebir replikasyonu değildir. İlk adım mevcutsa özgün MFPT örneği ve
verisiyle referans çıktıyı yeniden üretmek; yoksa erişim durumunu açıkça yazmak.
Ardından CWRU ve KAIST'e geçilir. Yeni büyük indirme bu kararla başlatılmadı.

## Ölçüm bandı için karar kapısı

Aynı kayıt kimlikleri ve aynı test ayrımıyla iki koşul karşılaştırılacak:

- Kaynağın doğrulanmış orijinal bandı.
- Anti-alias filtresiyle hedef edinim bandına indirilen sürüm.

Orijinal bant başarılı, hedef bant başarısızsa algoritma araması duracak:
donanım/edinim bandı artırılması veya arıza kapsamı daraltılması kararı gerekecek.
İki bant da başarısızsa düşük örnekleme tek neden diye sunulmayacak; referans
uygulama, etiket, ayrım ve özellik denetimi yapılacak.

Yüksek hızlı kaynakta zarf çıkarıp sonra özelliği 100 Hz'e indirmek, 100 Hz ham
sensörden aynı bilgiyi elde etmekle eşdeğer değildir. ADXL345 veri sayfasında
bant genişliği ODR/2 olarak verilir; teorik azami ODR, paylaşılan I2C ve mevcut
firmware'in o hızı kayıpsız desteklediğini göstermez. Bu tur donanım değiştirilmedi.

## Tek son test ve durma koşulları

- Fiziksel motor/kusur/oturum kimliği mümkün olan en güçlü gruplamayı belirler.
  Aynı kaydın pencereleri eğitim ve test arasında dağıtılmaz. MAT/CSV kopyaları
  farklı deney sayılmaz. Kimlik bilinmiyorsa doğrulama iddiası daraltılır.
- Kaynaklar arasında eğitim/aktarım iddiası varsa ayrı, önceden tanımlı
  kaynak-dışı test gerekir. Kaynakların farklı kanalları sessizce birleştirilmez.
- Eşik yalnız eğitim içi kalibrasyondan seçilir. İlk mühendislik hedefi birlikte
  en az %85 recall ve %85 specificity; öncelikli hedef %95 recall / %85
  specificity'dir. Bunlar vaat değil kabul hedefidir. Nokta tahmininin yanında
  TP/FN/TN/FP, örnek sayısı ve güven aralığı raporlanır; az sayıda örnek sertifika değildir.
- Yeni ayrılmış son test açıldıktan sonra başarısızlıkta o test üzerinde tekrar
  tekrar seçim yapılmaz. Yeni geliştirme sürümü yeni doğrulama gerektirir.
- Olay/saat ve tespit gecikmesi yalnız sürekli kayıtla ölçülür; dosya başına
  specificity bu metriklere çevrilmez. İlk gerçek motor oturumlarından önce
  olay birleştirme ve kabul sınırları ayrı protokolde dondurulur.
- Sonuç düşük kalırsa hedefi düşürüp başarılı ilan etmek yok. Hatanın ölçüm,
  temsil, veri ayrımı veya aktarım aşamasından geldiği kanıtlanır; kanıt yoksa
  ürün kabul edilmez. İkinci AI/LLM ile yanlış alarmın kaybolacağı varsayılmaz.

## Bu döngüde bırakılan işler

- Bütün motor ailelerini kapsayan tek evrensel model.
- Salt güç–devir denklemlerini ana rulman arıza dedektörü yapmak.
- DeepSeek/sohbet API'sini sayısal alarmın son hakemi yapmak.
- Tüm arşivi tek eğitim havuzuna boşaltmak; sırf hacim için indirme.
- Aynı 37/145 kaydı sürekli model seçimiyle tüketip en iyi yüzdeyi ilan etmek.

## Araştırma dayanakları ve yorum ayrımı

1. [MathWorks rulman örneği](https://www.mathworks.com/help/predmaint/ug/Rolling-Element-Bearing-Fault-Diagnosis.html):
   MFPT, zarf, spektral kurtosis, rulman geometrisi. Genel yöntem desteği;
   bizim sensör veya yüzde için garanti değil.
2. [Order analizi](https://www.mathworks.com/help/signal/ug/order-analysis-of-a-vibration-signal.html):
   hız değişimiyle ilişkili titreşim analizi; komut değişimini arıza sanmama
   hedefimize yöntemsel dayanak, tüm geçişleri otomatik çözme garantisi değil.
3. [Vieira ve arkadaşları, 2026](https://arxiv.org/abs/2509.22267):
   fiziksel rulman bazlı ayrım ve benzersiz rulman çeşitliliği önemlidir.
4. [CWRU resmi açıklaması](https://engineering.case.edu/bearingdatacenter/welcome):
   kontrollü oluşturulmuş kusurlar; saha sağlığıyla eşdeğer kabul edilmez.
5. [Ottawa kaynak açıklaması](https://data.mendeley.com/datasets/msxs4vj48g/1):
   sekiz motorda farklı arızalar; 42 kHz, sabit/değişken hız. Kimlik–etiket
   karışması olasılığı bizim değerlendirme çıkarımımızdır.
6. KAIST Subset2 v7 yerel `source_metadata/SOURCE.json`: 680–2460 RPM,
   titreşim/faz akımı ve ayrı hız kayıtları. Web sayfası bu tur zaman aşımına
   uğradı; yerel metadata okundu, ham arşiv içeriği henüz bu tur denetlenmedi.
7. [ADXL345 üretici belgesi](https://www.analog.com/media/en/technical-documentation/data-sheets/adxl345.pdf):
   ODR/bant ve arayüz sınırları; uygulama edinim başarısı ayrı ölçülür.
8. [Edge Impulse GMM](https://docs.edgeimpulse.com/studio/projects/learning-blocks/blocks/anomaly-detection-gmm):
   normal özellik dağılımından anomali izleme örneği. Bu kaynak GMM'nin bizim
   proje için en iyi olduğu anlamına gelmez; yeni algoritma yarışı açılmadı.

ExtraTrees'i başlangıç uygulaması olarak sabitlemek, kaynak sırası ve kapsam
sınırı bu proje için mühendislik kararlarıdır; literatürün evrensel hükmü değildir.

Yerel kanıtlar: `work/personal-monitor-v1/RESULTS_TR.md`,
`work/envelope-study-v1/README.md`, `work/physics-monitor-calibrated-v1/README.md`.

## Sonraki somut teslim

Referans sinyal işleme doğrulaması + CWRU kabul/ayrım manifesti + aynı ayrımla
orijinal bant/hedef bant karşılaştırması. Bu teslim, yeni özellikli model
eğitiminin ve donanım kapsamının hangi yönde ilerleyeceğini belirleyecek.
Bu belgede tanımlanan işler henüz uygulanmış yeni performans sonucu değildir.

# STM32 Motor Monitoring — Gerçekçi AI geliştirme yol haritası

**Tarih:** 18 Ekim 2026 • **Amaç:** Ortak anomali modeli, isteğe bağlı motor profili ve kuruluma özgü sağlıklı geçmiş ile farklı motorlarda durum izleme.

## 1. Karar ve kanıt düzeyi

Bu proje için önerdiğim yöntem **gerçek veriyi temel alan, çalışma koşuluna bağlı, modüler anomali tespiti**. Ortak model paketi; titreşim, elektrik/hız ve termal alt modelleri, veri kalitesi denetimini ve kurulum başına küçük bir normal davranış referansını içerir. İlk üretim adayı açıklanabilir özellikler ve basit istatistiksel modellerdir. Ortak temsil öğrenen sinir ağı ancak tamamen ayrı motorlarda bunları geçtiğinde eklenir.

Bu bir ölçülmüş başarı sonucu değil, araştırmaya dayanan mühendislik seçimidir. Henüz veri kümeleri üzerinde eğitim/benchmark yapılmadı; doğruluk veya simülasyon uyumu yüzdesi yoktur. Kataloglar, üretici belgeleri, veri sahiplerinin açıklamaları ve özgün çalışmalar incelendi. Çok GB boyutundaki arşivler indirilip tek tek doğrulanmadı. Dosya sayıları ve kanal açıklamaları aşağıda belirtilen kaynaklara dayanır; gerçek dosya envanteri uygulamanın ilk kontrol kapısıdır.

Bu oturumda önceki yerel STM32 proje klasörüne erişim yok. Mevcut API ve donanım bilgileri önceki kabul kayıtlarının bu konuşmadaki içeriğine dayanıyor. Firmware'e veya karta değişiklik yapılmadı. Uygulama başlamadan güncel kaynaklarla bunlar doğrulanmalı.

### İlk sürümün sınırı

- Veri hatasını motor anomalisinden ayırmak.
- Desteklenen koşullarda hız, akım, düşük frekanslı titreşim ve ısınma davranışındaki değişimi saptamak.
- Bilgi eksik veya çalışma alanı eğitim kapsamı dışında ise çekimser kalmak.
- Kapsamı doğrulanmadan kesin arıza adı, kalan ömür veya evrensel güvenlik sınırı üretmemek.
- İlk dağıtımda yalnız uyarı; otomatik motor durdurma ayrı, doğrulanmış politika olmalı.

Genel hedef korunuyor: tek bir ortak model sürümü farklı kurulumlarda çalışır. Her kurulum modeli sıfırdan eğitmez; profil, normal referans, koşul kapsamı ve eşik bilgisi taşır. Bu, bütün DC/AC motorlarda doğrulanmış başarı iddiasıyla aynı şey değildir.

## 2. Mevcut ölçüm sisteminin anlamı

| Kaynak | Nominal kayıt hızı | İlk analiz | Kritik sınır |
|---|---:|---|---|
| ADXL345 | 100 Hz | Ham üç eksenden düşük frekanslı hareket/titreşim | İdeal Nyquist sınırı 50 Hz; filtre geçişi ve zamanlama nedeniyle kullanılabilir bant daha dar |
| INA226 | 10 Hz | Ölçüm noktasındaki DC akım, gerilim ve güç eğilimi | Hızlı faz akımı/komütasyon spektrumu veya kısa kalkış tepesini garanti etmez |
| Encoder | 20 Hz | Çıkış hızı, sayım, yön ve kararlılık | 3960 count/çıkış turu henüz referansla doğrulanacak |
| NTC | 5 Hz | Probun bağlandığı yerde sıcaklık ve eğim | Beta3950/temas/termal gecikme; doğrudan sargı sıcaklığı değil |
| BME280 | 1 Hz | Uygun yerleşimde ortam sıcaklığı ve bağlam | Motor gövdesine yakınsa bağımsız ortam ölçümü olmayabilir |

Bunlar nominal hızlardır. Gerçek hız, zaman damgası ve sensör sequence ile ölçülür; API zamanı mikrosaniye biriminde olsa da mevcut zaman çözünürlüğü 1 ms'dir. Eksik kaydı interpolasyonla doldurmak onu ölçülmüş kayıt haline getirmez.

ADXL345 veri sayfası bant genişliğini ODR/2 olarak verir. I2C 100 kHz için önerilen en yüksek ODR 200 Hz, 400 kHz için 800 Hz'dir; 1600/3200 Hz için uygun hızlı SPI önerilir. Bunlar bizim paylaşılan hattımızın bu hızlarda doğrulandığı anlamına gelmez. Mevcut uygulama API'si 100 Hz ile sınırlı kalır; yeni hız ilanı/taşıma ancak ayrı mühendislik ve kabul işidir. [S01]

Bizim yaklaşık 110 RPM ölçümümüz redüktör çıkışına aittir: yaklaşık 1,83 Hz. İç motor milinin hızı değildir. Redüktör oranı ve iç mil hızı bilinmeden rulman/dişli karakteristikleri çıkış RPM'sinden hesaplanmaz.

INA226 bus/shunt monitörüdür; giriş aralığı ve dönüşüm/ortalama ayarları fiziksel ölçüm davranışını belirler. R100 ile yaklaşık 0,819 A shunt giriş tam ölçeği hesaplanır; bu modülün güvenli sürekli akım sınırı veya bağımsız koruma garantisi değildir. [S02]

**AC için sınır:** Mevcut BTS7960 DC sürücüsü ve INA226 bağlantısı AC motor sürme/faz ölçme sistemi değildir. PC analiz yazılımı AC veri kümeleriyle araştırılabilir; gerçek AC kurulumunda uygun izole ölçüm ve sürücü altyapısı ayrı tasarlanır.

### Taşıma bütçesi

115200 baud, 8N1 için teorik brüt sınır 11520 bayt/s. Örnek başına 40 bayt korunursa yalnız 1000 Hz titreşim yaklaşık 40000 bayt/s ister; diğer sensörler ve çerçeveleme hariç bile sığmaz. Yüksek frekanslı titreşim hedefinde yalnız sensör hızı artırılmaz: toplu ham örnek aktarımı, daha yüksek taşıma, yerel özellik çıkarımı veya yerel kayıt yolu gerekir. Mevcut v1.1 alanlarının anlamı değiştirilmez.

## 3. Veri seçimi: neyi gerçekten kullanacağız?

Aşağıdaki öncelikler veri uyumluluğu ve araştırma rolü içindir; model başarımı puanı değildir. CC lisansları için kaynak atfı, değişiklik bildirimi ve arşivdeki lisans kaydı korunur. Açık erişim, tüm kullanım haklarının sınırsız olduğu anlamına gelmez.

| Kaynak ve sabit sürüm | Birincil kaynakta doğrulanan yapı | Bizim kararımız |
|---|---|---|
| **Telefon ivme verisi, rs4vz8n3t5 v1** [S03] | 100 Hz; 36 koşul; her kayıt 15 dakika; altı sağlık durumu, üç hız ve iki yük; CC BY 4.0 | İlk düşük frekanslı titreşim karşılaştırması. Telefon/ADXL farkı ayrıca ölçülecek. CSV/MAT kopyaları ayrı deney sayılmaz. |
| **OpenBLDCData, sabit commit seçilecek** [S04–S05] | ADXL355 ve sürücü girişinde INA226; zaman/sıra/RPM pulse; birden fazla motor birimi; CC BY 4.0 | İlk elektrik–hız–titreşim aktarım adayı. Aynı kusurlu parçanın motorlar arasında taşınması nedeniyle kusur örneği bağımsızlığı sınırlı. |
| **CARTIF F.A.I.R. DC v1.0** [S06–S07] | Yaklaşık 483 MB; dört ham veri klasörü ve işlenmiş tablo; ham V/I/titreşim 51,2 kHz; hız ve yüzey/ortam sıcaklığı bilgisi | Küçük fırçalı DC davranışı ve termal geçiş için aday. Ham lisans/etiket/oturum eşlemesi indirmede teyit edilecek. |
| **KAIST PMSM, rgn5brrgrn v2** [S08] | 1,0/1,5/3,0 kW; sağlıklı ve stator kusurları; titreşim 25,6 kHz, akım 100 kHz, 120 saniye; CC BY 4.0 | Motor kapasitesini dışarıda bırakan AC/PMSM araştırması; faz akımı ayrı kanaldır, INA bus akımına çevrilmez. |
| **KAIST yük verisi, ztmf3m7h5x v6** [S09] | Titreşim, ses, sıcaklık ve üç faz akımı; normal, rulman, hizasızlık ve dengesizlik; üç yük; CC BY 4.0 | Çalışma koşulu ve çoklu sensör araştırması. Ortak zaman başlangıcı/gerçek senkron ham dosyada doğrulanacak. |
| **UOttawa UOEMD, msxs4vj48g v1** [S10–S11] | Sekiz motor; 42 kHz, 10 saniyelik kayıt; ivme/ses/sıcaklık; CC BY 4.0 | Harici sınama ve kimlik–arıza karışması incelemesi. Tek sağlıklı motor bulunması güçlü bir kısıt. |
| **MAFAULDA** [S12] | 1951 fiziksel deney kaydı; 50 kHz, 5 saniye, 8 kanal; motorlu arıza düzeneği | İkinci titreşim benchmark'ı. Ticari kullanım lisansı envanterde netleştirilmeden ürün eğitimine girmez. |
| **Paderborn** [S13] | Altı sağlıklı/26 hasarlı rulman durumu; dört çalışma koşulu; CC BY-NC 4.0 | Akademik araştırma kolu. Ticari modele açık izin olmadan katılmaz; farklı rulmanlar farklı motor aileleri değildir. |
| **Electric Motor Temperature** [S14] | PMSM tezgâhı, 185 saat, 2 Hz; CC BY-SA 4.0 | Termal yöntem deneyi. dq akımlarını INA akımı saymayız; lisans ve sensör konumu farkları ayrı tutulur. |
| **SKAB v0.9** [S15] | Pompa düzeneğinde zaman serileri; ivme RMS, akım/gerilim/sıcaklık vb.; README'de 34 anomalili küme/35 CSV ifadesi | Alarm ve değişim değerlendirmesi için ek kaynak. Ham ivme sanılmaz; veri ve kod lisansı ayrı teyit edilir. |
| **Sofia DC Servo, g28trvywnx v12** [S16] | 98 çalışma noktası, 385 dosya; sensörler ardışık; akım voltaj→amper katsayısı kaydedilmemiş; CC BY 4.0 | İlk füzyon eğitiminden çıkar. Ayrı kanallarda şekil analizi için yardımcı; eşzamanlı ya da amper kalibreli sayılmaz. |
| **KAIST AC kapasite/yük arşivi** [S17] | Çok parçalı büyük arşiv; faz akımı/titreşim/tork; CC BY 4.0 | İkinci aşamada AC genişletmesi. Önce küçük alt küme ve depolama bütçesi. |
| **CWRU** [S18] | Sağlıklı/hasarlı rulman titreşimleri, 12/48 kHz | Regresyon ve literatür karşılaştırması; evrensel modelin tek eğitim temeli değil. |

**Yeni araştırmanın önceki öneriye etkisi:** İlk iş olarak yalnız MAFAULDA'yı 100 Hz'e indirmek yerine, zaten 100 Hz olan gerçek telefon verisi ve INA226 kullanan BLDC kaydı daha güçlü ilk uyumluluk adaylarıdır. CARTIF yakın motor türü sunsa da hızlı rotor ve hızlandırılmış aşınma protokolü nedeniyle doğrudan eşdeğer değildir.

### Üç önemli kaynak kusuru

1. Telefon verisindeki 36 koşul, 36 farklı motor değildir. Aynı ölçümün CSV/MAT kopyasını iki tarafa koymak test sızıntısıdır.
2. UOttawa'nın özgün çalışması bir sağlıklı, yedi kusurlu motor tanımlar. Etiket motor kimliğiyle karışabilir; bu kaynak tek başına yeni sağlıklı motorlarda yanlış alarm oranını kanıtlayamaz. [S11]
3. OpenBLDCData'da farklı motorlarda aynı kusurlu rulman örneği kullanılmıştır. Motor dışarıda bırakma ile kusur örneği dışarıda bırakma farklı testlerdir. [S04]

CARTIF rehberinde motorun normal hızları yaklaşık 6250–12200 RPM, yani 104–203 Hz'dir; bizim 100 Hz örneklememizin altında görülebilen banttan yüksektir. Ayrıca besleme artırılarak aşınma hızlandırılır. Model yalnız yüksek voltajı etiket işareti olarak öğrenmemeli; uygun eşleşmiş koşullar ve belirsiz etiketler gerekir. [S07]

### İndirme sırası ve lisans kapısı

1. Telefon veri kümesinin README/manifesti ve bir sağlıklı–bir farklı durum kaydı.
2. OpenBLDCData'nın sabit commit'i, veri özeti ve az sayıda sağlıklı/arıza/ENV/SF kaydı.
3. CARTIF tabloları ve küçük ham alt küme; lisans metadatası ve klasörlerin deney anlamı.
4. KAIST PMSM'de üç kapasitenin eşlenebilir küçük alt kümesi.
5. Yukarıdaki işlemler yeniden üretilebilir hale gelmeden büyük MAFAULDA/KAIST arşivlerini topluca indirme.

Her kaynak: DOI/commit, tarih, SHA-256, lisans metni, atıf, motor/deney/parça kimliği, kanal birimi, örnekleme, montaj, senkronizasyon ve etiket gerekçesiyle kayıt altına alınır. Lisans veya etiket belirsizse araştırma karantinası; ürün eğitimine otomatik giriş yok.

## 4. Veriyi bize uyarlamak: ölçüm eşdeğerliği

### Ortak şema

```
source_id, source_version, record_id, file_sha256
asset_id, motor_family, rated_values, mounting_id
run_id, component_id, defect_instance_id, start_time
channel_name, physical_quantity, unit, measurement_location
sample_rate_measured, timestamp_quality, calibration_id
regime, direction, load_value, load_known
label, label_source, label_confidence, synthetic
```

`asset_id` ve `source_id` değerlendirme gruplarıdır; modelin kolayca ezberlemesi için normal girişlere verilmez. Bir eğitim örneği bir fiziksel zaman penceresidir; başka deneyden alınmış sıcaklık onun yanına gerçekmiş gibi konulmaz.

### Kanalların eşleştirilmesi

- ADXL ham sayımı, mevcut range/full-resolution ayarı ve kalibrasyonla g veya m/s²'ye çevrilir; ham değer korunur. Telefonun yerçekimli eksenleri ile gravity-compensated alanları aynı şey değildir. ADXL ile karşılaştırma için ortak ön işleme seçilir.
- Sürücü öncesi DC bus akımı, fırçalı motor armature akımı ve AC faz RMS akımı farklı `physical_quantity` değerleridir. Sayısal olarak amper olmaları yeterli değildir. Bunlar uygun alt modele gider.
- Termokupl yüzey sıcaklığı, gövde sıcaklığı, sargı sıcaklığı ve ortam sıcaklığı ayrı alanlardır. NTC temas gecikmesi benzetilmeden sargı modeli yüzey probuna uygulanmaz.
- Rotor RPM ile redüktör çıkış RPM ayrı tutulur. Bilinmeyen redüktör oranı tahmini kesin bilgi sayılmaz. Veri dosyasındaki SpeedHz veya inverter frekansı, kutup sayısı/kayma ve gerçek hız ölçümü bilinmeden mekanik mil frekansı sayılmaz.
- INA güç tüketimi mekanik çıkış gücü değildir. Tork olmadan verim/şaft gücü etiketi üretilmez.
- BME basınç/nem ilk modelde zorunlu giriş olmaz; veri kanıtı oldukça katkısı ayrıca denenir.

### Yüksek hızdan düşük hıza geçiş

1. Orijinal örnekleme ve zaman aralıklarını doğrula.
2. Hedef bant dışını anti-alias filtreyle bastır.
3. Polyphase resampling gibi belgelenmiş yöntemle azalt. SciPy `resample_poly` düşük geçiren FIR filtresi uygular; fakat varsayılan sıfır-faz davranışının canlı causal işlemeden farklılığı dikkate alınır. [S19]
4. ADXL'nin ölçek, gürültü, doyum ve gerçek zamanlama etkilerini ayrı duyarlılık deneyinde uygula; ideal düşük geçiren sinyali gerçek sensör eşdeğeri diye sunma.
5. 50 kHz orijinal / ideal 100 Hz / sensör etkili 100 Hz sonuçlarını ayrı raporla.

**Yasak kestirme:** Her 500. satırı almak; yüksek frekans bandının RMS/envelope özelliğini hesaplayıp bunu bizim 100 Hz ham kaydından üretilebilir saymak; beş saniyelik farklı deneyleri birleştirip gerçek 30 saniyelik kayıt gibi kullanmak.

Çok kısa kaynaklarda hızlı titreşim dalı eğitilebilir; uzun termal tarihçe yoksa o dal eğitilmez. Tek eksenli kaynak üç bağımsız eksenmiş gibi kopyalanmaz. Mikrofon sesini ivme sütununa koymayız.

### Frekans ve pencere önerisi

Başlangıç adayları, sonuçlara göre seçilecek:

- Ortak titreşim karşılaştırması: 4 saniye/400 örnek; kaynak süresi uygunsa 10 ve 30 saniye ek deney.
- Yerel çok yavaş çıkış hareketi: yeterli tur içeren daha uzun pencere; 20 RPM'de beş tur yaklaşık 15 saniye ister.
- Hız/akım kararlılığı: 5–10 saniyelik özellikler; geçiş modülü daha kısa pencerelerle ayrı çalışır.
- Termal davranış: 60–300 saniyelik geçmiş; sensör dinamiğiyle doğrulanır.
- Ortak frekans bantları sensörlerin kesişen kullanılabilir bandından seçilir. Örneğin yerel 0,1–5 Hz özellikleri ile kaynaklar arası 1–35 Hz özellikleri ayrı olabilir; düşük kesim gerçek yavaş hareketi silmemeli.

Bu pencereler algılama gecikmesi yaratır; saniyeler/dakikalar süren termal karar milisaniyelik koruma değildir.

### Temizleme

CRC/status/gap, eski timestamp, sıra kesintisi, ray/doyum, sensör kopması önce işlenir. Eksik kanal sıfırla doldurulmaz: maske, yaş ve kullanılabilirlik bilgisi taşınır. Gürültülü ama gerçek sağlıklı kayıtlar otomatik atılmaz; dayanıklılık testinde değerlidir. Ölçekleme yalnız eğitim bölümünde öğrenilir. Her pencereyi kendi std'sine bölmek mutlak titreşim artışını silebilir; hem fiziksel genlik özellikleri hem ayrı şekil temsili korunur.

## 5. Genel model nasıl kurulacak?

### Hedef mimari

Ortak paket şu parçaları içerir:

1. **Kalite ve kapsam kapısı:** Ölçüm güvenilir mi; gereken kanallar var mı; bu aile/koşul destekleniyor mu?
2. **Çalışma durumu:** Durmuş, kalkış, hızlanma, sabit, yavaşlama; PWM adımı veya yük değişimi ayrıca bağlamdır.
3. **Titreşim temsili:** Genlik, değişkenlik, kullanılabilir bantlar ve varsa yeterli destekli order özellikleri.
4. **Elektrik/hız temsili:** Akım, gerilim, hız, yön, duty, değişim ve beklenen davranıştan fark.
5. **Termal temsil:** Motor–ortam farkı, eğim, çalışma süresi, akım/güç geçmişi; gerekli kanallar varsa.
6. **Koşullandırma:** Bilinen motor/kurulum bilgileri, belirsizlik ve eksik bilgi maskeleri.
7. **Kurulum referansı:** Sabit modelin temsil uzayında o motorun sağlıklı durumlarını tanımlayan küçük referans kümesi/istatistik.
8. **Karar ve açıklama:** Süreklilik, hysteresis, koşul kapsamı ve mevcut dallara göre uyarı.

Çıktı sınıfları: `normal`, `anomalous`, `sensor_fault`, `insufficient_data`, `unsupported_condition`, `warming_up`. Anomali skoru yüzde arıza olasılığı değildir.

### Eğitim sırası ve adaylar

| Aday | Rol | Üretime geçiş koşulu |
|---|---|---|
| A — sağlam istatistik | Koşula bağlı medyan/MAD, trend, basit residual ve kurulum referansı | İlk zorunlu referans; tüm karmaşık adaylar bununla karşılaştırılır |
| B — Isolation Forest / kNN referansı | Aynı fiziksel özelliklerden normalden sapma | Ayrı motorlarda A'ya göre yakalama/yanlış alarm katkısı |
| C — koşula bağlı regresyon | Beklenen akım/hız/termal değer ve residual; yalnız doğru kanal semantiğinde | Yük/koşul kapsamını yanlış alarm vermeden kapsayabilmesi |
| D — küçük 1D CNN/TCN veya TS2Vec tarzı temsil | Çok kaynaktan ortak zaman serisi temsili; ardından normal referansa uzaklık | A/B'yi dış motor ve kaynak testlerinde anlamlı biçimde geçmesi |
| E — MiniRocket + doğrusal sınıflandırıcı | Etiketli arıza türü araştırmasında güçlü CPU karşılaştırması | Açık sınıf araştırması; tek başına bilinmeyen anomali çözümü sayılmaz |

Isolation Forest ve novelty/outlier ayrımı resmî scikit-learn belgesinde açıklanır. [S20] TS2Vec için özgün çalışma ve uygulaması, MiniRocket için yazar uygulaması mevcut. [S21–S22] Bunlar bu projede otomatik olarak en iyi sonucu verecekleri anlamına gelmez. Bir autoencoder'ın yeniden kurma hatası da arıza olasılığı değildir; basit adayları geçmeden seçilmez.

**İlk sürüm seçimim:** A + B; ortak özellik sözlüğü; koşula göre referans; kalibre edilmiş alarm mantığı. **Genel temsil araştırması:** D. Büyük bir transformer/foundation modelini veya GAN'ı ilk bağımlılık yapmamak. Model karmaşıklığı sonuçtan sonra artırılır.

### Genel temsil eğitiminin kuralları

- Bir kaynakta sadece normal, başka kaynakta sadece arızalı kayıtlarla veri kimliğini etiket kısayoluna dönüştürme.
- Normal-only modelin eğitimine doğrulanmış normal kayıtlar girer. Gerçek arızalar geliştirme doğrulamasında ve kilitli testte görevleri ayrılarak kullanılır.
- Ortak temsil öğreniminde farklı motor/koşul grupları dengeli örneklenir; bir dev arşiv tüm eğitimi baskılamaz.
- Veri artırma düşük şiddetli, ölçülen belirsizlik aralığında olmalı; kazanç değiştirmek arıza büyüklüğünü silebileceğinden genlik dalında korunur.
- Anomali zamanını bozabilecek rastgele zaman esnetme/yön tersleme fiziksel gerekçe olmadan kullanılmaz.
- Profil alanlarını eğitimde kontrollü maskeleyerek bilgili/bilgisiz iki mod hazırlanır. Kanallar ve profil tamamen eksik durumları ayrı değerlendirilir.
- Eşzamanlı olmayan kaynaklarla dallar ayrı eğitilebilir; çapraz sensör etkileşimi eğitimi yapılamaz.
- İlk birleştirme denetlenebilir ve basit olur; eksik dal kombinasyonu için eşiğin de doğrulanması gerekir. Her dalı OR'lamak yanlış alarmı çoğaltabilir.

### Yeni motora uyarlama

- Ortak model sürümü ve özellik hesaplaması aynı kalır.
- Kullanıcı profili varsa doğrulanır; yoksa bilinmiyor maskesiyle başlanır.
- İlk oturumlar otomatik sağlıklı varsayılmaz. Devreye alma onayı, kalite ve çalışma kapsamı gerekir.
- Sağlıklı başlangıç verisi referans kurmak ve eşik kalibrasyonu için ayrı bölümlere ayrılır; ayrı oturumda sınanır.
- Öğrenilmemiş yük/hız için önce `unsupported_condition`; yeni alanı sessizce normal sayma.
- Anormal, bakım öncesi veya belirsiz veriler otomatik referansa katılmaz. Aksi halde sistem arızayı zamanla normal öğrenebilir.
- Sensör taşınması, motor/parça değişmesi, yeni encoder/NTC kalibrasyonu yeniden devreye alma nedenidir.

DCASE'nin ilk-görüş makine izleme görevi, az normal veri, farklı makine türü ve ek bilgi var/yok koşullarını birlikte ele alır. Bu bizim değerlendirme tasarımımıza örnektir; veri ses olduğu için doğrudan ADXL eğitim kaynağı seçilmemiştir. [S23]

## 6. Kendi gerçek verimizi toplama planı

### Deney kaydedici

Mevcut DeviceClient ve UART API v1.1 korunur. PC'de oturum yöneticisi ölçümleri, onaylanmış komutları ve tanıları kaydeder. UART sahibi tek kalır; çıkarım ayrı işçi/süreçte yapılır. AI veya sohbet beklerken `poll()`/heartbeat bloke olmaz. Eğitim canlı porttan değil değişmez veri snapshot'ından yapılır.

Her oturum: cihaz UID, boot, record aralığı; motor/kurulum kimliği; firmware/API sürümü; ayarlar ve kalibrasyon; sensör montaj fotoğrafı/şeması; izinli koşullar; yük türü; ortam; komut–ACK zamanları; sağlık etiketinin gerekçesi. Eski 584174 kayıt otomatik sağlıklı eğitim seti sayılmaz; başarısız/eksik testler ve motor kapalı kayıtlar ayrılır.

### Pilot deney matrisi — öneri, otomatik çalıştırma talimatı değil

| Aşama | Örnek plan | Amaç |
|---|---|---|
| Montaj/ölçek | Encoder tur referansı, ADXL yön/ofset, INA referans V/I, NTC iki uygun sıcaklık referansı | Ölçümün fiziksel anlamını doğrulamak |
| Durmuş kayıt | Birkaç ayrı oturumda 2–3 dakika | Gürültü ve ortam etkisi |
| Kararlı koşullar | Örn. 20/40/60/80/100% ve iki yön; üç ayrı tekrar; koşul başına yaklaşık 60 saniye kararlı bölüm | Normal çalışma kapsamı |
| Geçişler | Yumuşak kalkış, duty değişimi, duruş; tekrarlı kısa oturumlar | Geçişi arıza sanmamak |
| Yük | Uygun, ölçülebilir yük düzeneği varsa seçili hızlarda boşta/yüklü | Yük–arıza ayrımı |
| Termal | İzinli çalışma çevriminde ısınma/soğuma eğilimi belirginleşene kadar | Termal model; sabit 60 dakika zorunluluğu yok |
| Dayanıklılık | Sensör montaj tekrarı, farklı gün/ortam/besleme ve kayıtlı çevresel etki | Yanlış alarmı değerlendirmek |

10 koşul × 3 tekrar × 1 dakika yaklaşık 30 dakika kararlı veridir; geçiş/yerleşme süreleri hariç. Bu bir evrensel eğitim yeterliliği değil, ilk motor için pilot kapsama planıdır. Tek uzun çalışmadan daha fazla koşul çeşitliliği sağlar.

Elle mili tutma, kasıtlı kısa devre/gerilim aşımı veya rulman bozma veri toplama yöntemi seçilmez. Gerçek arızalı örnekler hazır veri, uygun mevcut arızalı parçalar veya kontrollü laboratuvar çalışmasından gelir. Normal yük artışı `load_change`, sensör gevşemesi `mounting_change` olarak etiketlenir; otomatik rulman arızası adı verilmez.

### Genel model için fiziksel motor çeşitliliği

Pilot hedef: erişim ve bütçe uygunsa ilk ailede en az üç farklı fiziksel motor birimi; sonraki aşamada farklı aile/kapasite. Bu sayı kanıt garantisi değil; tek örnekten çıkış hedefidir. En az bir birim tamamen kilitli testte kalmalı. Bu mümkün değilse sonuç "tek kurulum pilotu" olarak adlandırılır; genel model mimarisi yine geliştirilir, genel başarı iddiası ertelenir.

## 7. Simülasyonun doğru yeri

### Önce gözlem zinciri ve test

ADC/NTC dönüşümü, encoder sayımı, sensör gürültüsü/ofseti, ray/doyum, zamanlama ve veri kaybı kontrollü üretilebilir. Bunlar veri/uygulama dayanıklılığı testidir. Önceki milyon-adımlı UART/durum-makinesi testleri motor fiziği veya AI veri doğruluğu kanıtı değildir.

### İlk fizik modeli: fırçalı DC

Örnek başlangıç denklemleri:

```
L di/dt = v_armature - R(T)i - Ke*omega
J domega/dt = Kt*i - tau_load - b*omega - tau_friction
Cth dT/dt = Ploss - (T - Tamb)/Rth
```

Bunlar basitleştirilmiş modellerdir. H-köprü ve PWM'de giriş bus akımı armature akımıyla her anda aynı değildir. Ortalama model 20 kHz anahtarlama dalgalanmasını açıklamaz. Sürücü kayıpları, redüktör, boşluk, verim ve termal prob gecikmesi gerektikçe ayrı eklenir. Mekanik enerji ve elektrik/ısı dengeleri, işaretler ve birimler test edilir.

Üretici parametreleri + ölçümlerden kestirim + belirsizlik aralıkları kullanılır. Tek boşta RPM ve tek akım değeri R/L/J/Ke/Kt gibi tüm parametreleri belirlemez. Uygun kontrollü transientler gerekir. Bilinmeyeni sabit gerçekmiş gibi doldurmayız.

AC asenkron ve PMSM ayrı modeller ve sürücüler gerektirir. Onları ilk DC modeli doğrulanmadan kodlayıp milyonlarca örnek üretmek öncelik değildir. Python/SciPy ile ilk basit model kurulabilir; Modelica/OpenModelica veya Simscape ileride seçenek, fiziksel parametre eksikliğini araç seçimi gidermez. Fizik tabanlı sentetik arıza üretiminin endüstriyel örnekleri var. [S24]

### Simülatörü kabul etme

1. Parametre ayarlama oturumları gerçek veriden seçilir.
2. Tamamen ayrı gerçek oturum/hız/yükte hız, akım ve sıcaklık hataları ölçülür.
3. RMSE/MAE, kararlı hata, kalkış süresi, toplam enerji ve termal eğim ayrı raporlanır. Sıfıra yakın değerlerde MAPE kullanılmaz.
4. Geçerlilik alanı yazılır; onun dışındaki veri `unvalidated_simulation` olur.
5. Sağlıklı uyum, gerçek arızalı uyum değildir. Arıza ailesi ayrıca doğrulanmadıysa etiketi yalnız varsayımsal kalır.

Eğitim sırası: gerçek-veri modeli → gerçek+sentetik modeli → aynı kilitli gerçek test. Sentetik eklemek yanlış alarmı artırır veya yakalamayı düşürürse kullanılmaz. Güvenli sabit sentetik yüzde yoktur. Sağlıklı fakat etiketsiz sentetik veri gerçek arızalı test ihtiyacını çözmez.

**İlk sürümde tercih:** sensör/iletişim hata enjeksiyonu testte kullanılır; fiziksel arıza simülasyonu varsayılan eğitim kaynağı yapılmaz.

## 8. Başarıyı nasıl ölçeriz?

### Ayırma sırası

1. Arşiv/ham dosya ve kopyaları belirle.
2. Fiziksel motor, rulman/defect-instance, koşul ve oturuma göre grupları belirle.
3. Eğitim/geliştirme/kilitli test bölünmesini sabitle.
4. Sonra filtre/pencere/özellik üret. Komşu pencereler iki tarafa geçmez; uzun termal pencere geçmişi sınırı aşmaz.
5. Ölçek, özellik seçimi ve eşik yalnız eğitim/geliştirmede öğrenilir. Yeni hedef motorun kullanım protokolündeki sağlıklı kalibrasyon ayrı ve açıkça raporlanır.

GroupKFold/LeaveOneGroupOut aynı grubun iki tarafa karışmasını önlemek için araçtır; yanlış grup seçimi bilimsel sorunu çözmez. Zaman serileri için rastgele satır bölmesi ve tüm veriyle ölçekleme sızıntı üretir. [S25–S26]

### Zorunlu deneyler

| Deney | İddia |
|---|---|
| Yeni oturum / bilinen motor | Tek kurulumda tekrar edilebilirlik |
| Görülmemiş motor / bilinen aile | Motorlar arası aktarım |
| Görülmemiş kapasite | Güç/ölçek aktarımı; yeterli bağımsız birim şart |
| Görülmemiş kusur örneği | Aynı çizik/rulman ezberini azaltmak |
| Görülmemiş kaynak/tezgâh | Sensör ve kaynak değişimine dayanıklılık; semantik eşleştirme şart |
| Profil yok / profil var / profil+normal geçmiş | Kullanıcı bilgisinin ve uyarlamanın ayrı katkısı |
| Sensör dalı eksik, yanlış profil, drift, sensör yeniden montajı | Kapsam/çekimserlik ve yanlış alarm |
| Orijinal hız / 100 Hz / sensör etkili 100 Hz | Ölçüm zincirindeki bilgi kaybı |
| Gerçek / gerçek+sentetik | Simülasyonun gerçek teste katkısı |

Bir test motorunda sadece bir etiket varsa motor kimliği–arıza karışması raporlanır. Tüm datasetleri birleştirip rastgele %80/%20 yapmak genel model testi değildir.

### Ölçütler

- **Olay yakalama:** Önceden tanımlanan tolerans süresinde kaç bağımsız olayı buldu?
- **Yanlış alarm/saat:** Doğrulanmış normal çalışmada; ardışık alarm pencereleri tek olay olarak önceden tanımlı kuralla birleştirilir.
- **Precision:** Alarmların ne kadarı doğrulanmış olaydı? Olay prevalansı raporlanır.
- **Gecikme:** P50/P95, başlangıç etiketinin belirsizliği ve pencere gecikmesiyle.
- **PR-AUC/ROC-AUC:** Kayıt bazlı destek ölçütleri; saatlik yanlış alarmın yerine geçmez.
- **Coverage:** Verinin ne kadarında karar verebildi? Her şeye belirsiz diyen sistem yapay biçimde başarılı görünmemeli.
- **En kötü grup:** Aile, yük, hız, motor, profil modu ve eksik sensör kombinasyonu.
- **Belirsizlik aralığı:** Motor/oturum düzeyinde bootstrap veya uygun sayım modeli; komşu satırlar bağımsız örnek kabul edilmez.

Point-adjusted F1 ile tek doğru noktayı bütün arıza aralığına yayarak başarı şişirilmez. Bu değerlendirme sorunu özgün çalışmalarda gösterilmiştir. [S27]

### Önerilen ilk pilot kabul hedefleri — ölçülmüş sonuç veya vaat değil

- İzinli çalışma alanındaki **tanımlanmış belirgin değişim olaylarında** gözlenen yakalama hedefi en az %90.
- Normalde hedef en fazla 8 çalışma saatinde 1 alarm olayı; aile/koşul ayrımıyla.
- Mekanik/elektrik davranış uyarısında hedef P95 gecikme 10 saniye; yalnız pencere ve hedef olay bunu mümkün kılıyorsa. Termal hedef ayrı, örneğin 60–120 saniye.
- İlan edilen alan içinde coverage hedefi en az %95; alan dışındaki kararları bu paydadan gizleme.
- İlk küçük pilotta yaklaşık 30 bağımsız kontrollü olay + en az 24 saat çeşitli doğrulanmış normal çalışma başlangıç kanıtıdır. Ürün garantisi için yeterli sayılmaz. 30 olayda %90 bulmak geniş belirsizlik taşır.

Bu eşikler kullanıcı ihtiyacıyla kesinleştirilmeli. 24 saatte sıfır alarm, uzun dönem sıfır alarm garantisi vermez. Gerçek arızalı olay yoksa arıza recall'ı yazılmaz; yalnız gözlenen değişim ve normal yanlış alarm raporlanır.

## 9. Sohbet AI'sı ve motor profili

Sohbet sistemi motoru sormak, veri sayfası bilgisi bulmak, kullanıcı düzeltmesini almak ve ölçüm bulgusunu açıklamak içindir. Sensör anomali modeliyle görevleri ayrıdır.

Profil alanı: değer + birim + kaynak + tarih + güven/onay durumu. `user_reported`, `manufacturer_verified`, `estimated`, `unknown` ayrımı korunur. Marka/model benzerliğinden kesin nominal değer üretilmez. Yanlış RPM, akım veya motor türü girildiğinde tutarsızlık denetimi olmalı.

Üç sınır türü ayrı gösterilir:

1. Öğrenilmiş normal aralık: koşula ve geçmişe bağlı istatistik.
2. Üretici teknik sınırı: belgedeki ölçüm yeri ve çalışma rejimiyle.
3. Sistemin koruma eşiği: açıkça onaylı mühendislik politikası.

Sohbet tahmini otomatik koruma sınırına dönüşmez. LLM'ye ham 100 Hz akışını teşhis ettirmek yerine doğrulanmış sayısal bulgular, veri kalitesi ve desteklenen kapsam verilir. Eylem gerekiyorsa ayrı uygulama politikası uygular; sohbet doğrudan ARM/DUTY göndermez.

## 10. Uygulama mimarisi ve sürümleme

Önerilen PC proje dizinleri:

```
research/
  dataset_registry/      # DOI, commit, lisans, checksum, kanal sözlüğü
  ingestion/            # Her kaynağa ayrı reader ve doğrulayıcı
  splits/               # Kilitli motor/oturum/kusur bölmeleri
  features/             # Causal ve sürümlü özellik hesapları
  baselines/            # A/B/C karşılaştırmaları
  representations/      # D adayı; zorunlu bağımlılık değil
  evaluation/           # Olay, yanlış alarm, gecikme, coverage
  simulation/           # Açık geçerlilik alanlı ayrı kaynak
application/
  acquisition/          # Mevcut SDK tek UART sahibi
  recording/            # Oturum, komut ACK, tanı ve ham örnek
  inference/            # Sürüm kontrollü model ve kurulum referansı
  profiles/             # Kaynaklı motor/kurulum bilgileri
  alerts/               # Süreklilik, hysteresis ve olay kayıtları
  assistant/            # Profil sohbeti ve bulgu açıklaması
```

Bunlar önerilen iş paketleridir; bu araştırmada kod yaratılmadı. Verinin tek sahibi immutable ham arşivdir; firmware deposuna büyük veri kümeleri doldurulmaz. SQLite canlı kayıt için, Parquet/HDF5 veya benzeri sütunlu/çok boyutlu biçimler offline analiz için değerlendirilebilir.

Model paketi: `model_version`, `feature_schema`, desteklenen API major/örnek şeması, kanal semantiği/birim/hız, kalibrasyon uyumu, eğitim kaynakları ve izinleri, split sürümü, çalışma kapsamı, eşik politikası, test raporu. Kurulum referansı bu paketle sürüm bağına sahip olur.

İzleme: veri drift'i, alarm oranı, belirsiz oranı, bakım ve profil değişiklikleri. Yeni model önce gölge modda eskiyle birlikte karşılaştırılır; sorun varsa geri dönüş mümkün olur. Canlı anormal verilerle kontrolsüz çevrimiçi öğrenme yok.

Başlangıç araçları: Python, NumPy, SciPy, scikit-learn, h5py, nptdms, test çerçevesi; gerekirse PyTorch. Gerçek paket sürümleri uygulamada pinlenir. İlk özellik/baseline deneyleri CPU ile başlatılır; GPU satın alma gereksinimi önceden varsayılmaz. Büyük model veya arşiv seçiminde süre/RAM ölçülür.

## 11. Aşamalı uygulama takvimi ve karar kapıları

Süreler tek kişi için kaba odaklı çalışma tahminidir; veri erişimi, öğrenme ve donanım düzeneği süreyi değiştirir. Gerçek arızaların oluşmasını bekleme süresi takvim garantisi değildir.

| Aşama | Kaba efor | Somut çıktı | Devam koşulu |
|---|---|---|---|
| 0 — kapsam ve ölçüm | 2–4 gün | Hedef olaylar, kanal semantiği, kalibrasyon/quality raporu | Kullanılan ölçümlerin anlamı belli |
| 1 — küçük veri ingest | 3–7 gün | Telefon + BLDC + CARTIF küçük örnekleri; lisans/manifest | Dosya/etiket/senkron/kopya denetimi geçmiş |
| 2 — 100 Hz uygunluk | 3–5 gün | Orijinal–100 Hz–sensör etkisi karşılaştırması | Hedef ayrım için kullanılabilir bilgi kalmış |
| 3 — kendi kayıtlarımız | Birkaç ayrı ölçüm günü | Oturumlu pilot matris, komut/kalite kayıtları | Geçmiş normal ve bilinmeyen ayrılmış |
| 4 — A/B/C adayları | 1–2 hafta | Kilitli testli karşılaştırma; profil var/yok | Basit yöntemler ve yanlış alarm temeli belli |
| 5 — ortak temsil D | 1–2 hafta, koşullu | Ön eğitim, motor/family holdout, ablation | A/B'ye gerçek katkı; yoksa kullanılmaz |
| 6 — PC canlı gölge | 1–2 hafta | Alarm/coverage/gecikme, tekrar bağlantı/drift | Pilot hedefleri ilan edilen alanda karşılıyor |
| 7 — sohbet/profil | 3–7 gün, kısmen paralel | Kaynaklı profil ve açıklama; eylem politikası | Tahminler teknik sınırla karışmıyor |
| 8 — yeni motor genişletme | Sürekli | Yeni aile ve kurulum referansları | Yeni motorlar bağımsız testte doğrulanmış |

İlk kanıtlı pilot için yaklaşık **6–10 odaklı hafta** planlamak makul bir çalışma bütçesidir; bütün motorlara genelleme bu sürede vaat edilmez. Arayüz prototipi daha erken olabilir, model güvenilirliğinin yerine geçmez.

### Başarısızlıkta neyi değiştiririz?

- 100 Hz'de hedef bilgi kayboluyorsa: AI'yı büyütmek yerine hedef arıza kapsamını daralt veya yüksek bant ölçüm yolunu değerlendir.
- Kendi kurulumunda yanlış alarm yüksekse: önce yük/çalışma rejimi, montaj, ölçek ve normal referans kapsamını incele.
- Kaynaklar arası aktarım zayıfsa: desteklenen aile başlıkları ve kurulum referansını koru; evrensel başarı iddiasını durdur.
- Ortak ağ basit yöntemi geçmiyorsa: daha basit modeli dağıt.
- Profil yokken kötüleşiyorsa: eksik bilgi eğitimini/kapısını iyileştir; bilinmeyeni uydurmakla kapatma.
- Etiket ve motor kimliği karışıyorsa: yeni bağımsız veri iste; rastgele pencere bölmesiyle yüzdelik yükseltme.
- Sentetik eklemek zarar veriyorsa: o senaryoyu eğitimden çıkar; test kaynağı olarak tut.

## 12. İlk uygulanacak iş ve nihai öneri

**İlk iş:** daha fazla simülatör veya büyük ağ yazmak değil; üç küçük veri okuyucu, ortak manifest ve kilitli bölme sistemi oluşturmak. Telefon 100 Hz verisi, OpenBLDCData ve CARTIF'ten küçük örnekler aynı kalite raporuna girmeli. Ardından bir gerçek STM32 oturumunu aynı şemada okumalıyız.

İlk karar raporunda her kaynak için şu sorular cevaplanır: Kaç bağımsız motor/oturum/kusur var? Birimler ne? Eşzamanlı mı? Gerçek 100 Hz eşdeğerinde ne kalıyor? Hangi kanallar bizim cihazda yok? Lisans ürün eğitimine uygun mu? Sağlık etiketi ne kadar güçlü?

Bu kapı geçildiğinde ortak özellikler, A/B modeli ve kurulum referansı geliştirilir. Temsil öğrenimi, sentetik fizik ve daha geniş AC desteği sonuçlara göre açılır. Böylece hedeflenen genel modelin temeli büyüklük veya eğitim süresine değil, gerçek ölçüm semantiği ve bağımsız motor kanıtına dayanır.

## Kaynakça — erişim 18 Ekim 2026

[S01] Analog Devices, ADXL345 Rev. G veri sayfası. https://www.analog.com/media/en/technical-documentation/data-sheets/adxl345.pdf

[S02] Texas Instruments, INA226 veri sayfası. https://www.ti.com/lit/ds/symlink/ina226.pdf

[S03] Ertarğın ve diğerleri, smartphone-based vibration dataset, v1, DOI 10.17632/rs4vz8n3t5.1. https://data.mendeley.com/datasets/rs4vz8n3t5/1

[S04] Robertas Ūselis, OpenBLDCData, yazar deposu; commit indirme aşamasında sabitlenecek. https://github.com/Atikas/OpenBLDCData

[S05] OpenBLDCData veri/dokümantasyon lisansı CC BY 4.0. https://github.com/Atikas/OpenBLDCData/blob/main/LICENSE

[S06] Reñones, CARTIF F.A.I.R. brushed DC motor data, v1.0, DOI 10.5281/zenodo.4314249. https://zenodo.org/records/4314249

[S07] Reñones ve Galende, özgün deney rehberi. https://www.ai4europe.eu/sites/default/files/2021-05/F.A.I.R.%20open%20dataset%20of%20brushed%20DC%20motor%20faults%20for%20testing%20of%20AI%20algorithms_v2-GUIDE.pdf

[S08] Jung ve diğerleri, PMSM stator fault data, v2, DOI 10.17632/rgn5brrgrn.2. https://data.mendeley.com/datasets/rgn5brrgrn/2

[S09] Jung ve diğerleri, varying load multi-sensor data, v6, DOI 10.17632/ztmf3m7h5x.6. https://data.mendeley.com/datasets/ztmf3m7h5x/6

[S10] Sehri ve Dumond, UOEMD-VAFCVS, v1, DOI 10.17632/msxs4vj48g.1. https://data.mendeley.com/datasets/msxs4vj48g/1

[S11] Özgün UOttawa veri makalesi. https://pmc.ncbi.nlm.nih.gov/articles/PMC11636780/

[S12] UFRJ SMT, MAFAULDA resmî açıklaması. https://www02.smt.ufrj.br/~offshore/mfs/page_01.html

[S13] Paderborn KAt, veri merkezi, lisans ve deney açıklamaları. https://mb.uni-paderborn.de/en/kat/research/bearing-datacenter

[S14] Veri sahibi, Electric Motor Temperature. https://www.kaggle.com/wkirgsn/electric-motor-temperature/activity

[S15] SKAB yazar deposu, v0.9 açıklaması. https://github.com/waico/SKAB

[S16] Zhilevski ve diğerleri, DC Servo multi-sensor, v12, DOI 10.17632/g28trvywnx.12. https://data.mendeley.com/datasets/g28trvywnx/12

[S17] Jung, AC testbed çok parçalı arşiv açıklaması, v3. https://data.mendeley.com/datasets/gr8c9ckhxh/3

[S18] Case Western Reserve University Bearing Data Center. https://engineering.case.edu/bearingdatacenter/download-data-file

[S19] SciPy resample_poly resmî dokümantasyonu. https://docs.scipy.org/doc/scipy/reference/generated/scipy.signal.resample_poly.html

[S20] scikit-learn, Novelty and Outlier Detection. https://scikit-learn.org/stable/modules/outlier_detection.html

[S21] Yue ve diğerleri, TS2Vec özgün çalışma ve yazar kodu. https://ojs.aaai.org/index.php/AAAI/article/view/20881 ; https://github.com/zhihanyue/ts2vec

[S22] Dempster ve diğerleri, MiniRocket yazar uygulaması. https://github.com/angus924/minirocket

[S23] DCASE 2024 Task 2, resmî problem ve değerlendirme tanımı. https://dcase.community/challenge2024/task-first-shot-unsupervised-anomalous-sound-detection-for-machine-condition-monitoring

[S24] MathWorks, gerçek ölçümlerle ayarlanan dijital ikiz ve sentetik bakım verisi örneği. https://www.mathworks.com/company/technical-articles/predictive-maintenance-using-a-digital-twin.html ; DC motor modeli: https://www.mathworks.com/help/simscape-electrical/ref/dcmotor.html

[S25] scikit-learn, Cross-validation ve GroupKFold. https://scikit-learn.org/stable/modules/cross_validation.html

[S26] scikit-learn, Data Leakage / Common pitfalls. https://scikit-learn.org/stable/common_pitfalls.html

[S27] Kim ve diğerleri, Towards a Rigorous Evaluation of Time-Series Anomaly Detection, AAAI 2022. https://ojs.aaai.org/index.php/AAAI/article/view/20680

[S28] Jung ve diğerleri, çoklu sensör veri makalesi, DOI 10.1016/j.dib.2023.109049. https://www.sciencedirect.com/science/article/pii/S2352340923001671

**Kaynakların sınırı:** Katalogdaki kanal/senaryo tanımı, ham dosyanın kalibrasyonu ve tüm iddiaların doğruluğunun bağımsız onayı değildir. Rapordaki önerilen pencereler, model seçimi, hedefler ve takvim kendi proje tasarım önerilerimdir; kaynakların ölçülmüş proje başarısı olarak sunulmamıştır.

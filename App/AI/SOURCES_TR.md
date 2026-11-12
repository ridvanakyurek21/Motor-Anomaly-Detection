# Dış veri kaynakları: yeniden kontrol ve kullanım kapıları

> Tarihsel kaynak kontrolü: aşağıdaki indirme durumu ve sürümler ilk pilot araştırmasına aittir. Güncel dosya durumu ve sürüm farkları için [kaynak planı](docs/03_kaynaklar/README.md) ve [açık sorular](docs/17_kanitlar/README.md) esas alınmalıdır.

Kontrol tarihi: 18 Ekim 2026. ROADMAP_TR.md iddiaları otomatik kabul edilmedi.
"Katalog doğrulandı" ham dosyanın bağımsız denetimi değildir. Bağımsız fiziksel
motor sayısı bilinmiyorsa kayıt/koşul sayısından üretilmez. Büyük indirme yapılmadı;
yalnız OpenBLDC'nin altı gerçek CSV'si yerel olarak incelendi.

| Kaynak / sabit sürüm | Kontrol edilen motor, kanal ve etiket | Lisans / bağımsızlık / karar |
|---|---|---|
| [OpenBLDCData](https://github.com/Atikas/OpenBLDCData), commit `1ce35456f83be8f36aec183ab19d6e6e46603023` | 50 W BLDC 57BYA54-24-01; ön/arka ADXL355, sürücü önünde INA226, PG pulse. ADXL ODR 2 kHz; alınan CSV'ler medyan 1 kHz. Sağlıklı, ön/arka ball, hizasızlık, ENV/SF. | CC BY 4.0 lisans dosyası alındı. README üç birim; prefix/numaralandırma örneği tutarsız. Ortak kusurlu rulmanlar. 318 CSV envanteri listelendi, altı dosya hash ile alındı. İlk okuyucu/model kaynağı; bağımsız motor iddiası kapalı. |
| [Telefon](https://data.mendeley.com/datasets/rs4vz8n3t5/1), v1 | Asenkron motor, iPhone 15 Pro Max; raw/gravity-compensated üç eksen, 100 Hz/15 dk; altı sağlık, üç hız ve iki yük, 36 koşul. | CC BY 4.0 katalogda. Fiziksel bağımsız motor sayısı açıklamadan doğrulanamadı; 36 motor değil. MAT/CSV aynı kayıt kopyası. Düşük bant ikinci kaynak; henüz dosya alınmadı. |
| [CARTIF](https://zenodo.org/records/4314249), v1.0 | Küçük fırçalı DC; HDF5 ivme/akım/gerilim 51.2 kHz, işlenmiş XLSX RPM/yüzey/ortam sıcaklığı. Komütatör/sargı/fırça aşınması, nominal dışı hızlandırma. | Dört klasörün dört fiziksel motora birebir eşlemesi ve kesin lisans bu kontrolde doğrulanamadı; API 403. Ürün eğitimine kapalı, DC/termal aday. |
| [KAIST PMSM](https://data.mendeley.com/datasets/rgn5brrgrn/2), v2 | 1/1.5/3 kW PMSM; ICP z ivme 25.6 kHz, üç CT faz akımı 100 kHz, 120 s; normal/interturn/coil kısa devre koşulları. | CC BY 4.0 katalogda. Üç kapasite var; kapasite başına bağımsız fiziksel birim sayısı henüz doğrulanmadı. AC/PMSM dalı; DC bus eğitimine katılmaz. |
| [KAIST değişken yük](https://data.mendeley.com/datasets/ztmf3m7h5x/6), v6 | Dört housing ivme kanalı g, ses Pa, iki housing sıcaklığı ve üç faz A; normal/inner/outer/hizasızlık/dengesizlik, üç yük. | CC BY 4.0 katalogda. Bu sayfada sayısal örnekleme ve bağımsız motor sayısı doğrulanmadı; makale/ham dosya kapısı açık. Sensörlerin ortak zaman başlangıcı henüz doğrulanmadı. |
| [UOttawa](https://data.mendeley.com/datasets/msxs4vj48g/1), v1 | Sekiz D396 üç faz motor; üç ivme, mikrofon, sıcaklık; 42 kHz/10 s; kusur, hız ve yük etiketleri. | CC BY 4.0 katalogda. Sekiz birim doğrulandı; sağlıklı birim sayısı bu turda özgün makaleden doğrulanamadı (erişim engeli), önceki "bir" iddiası tekrar kesinleştirilmedi. Kimlik/etiket karışması için ayrı dış sınama adayı. |
| [MAFAULDA](https://www02.smt.ufrj.br/~offshore/mfs/page_01.html) | ABVT düzenek; 1/4 CV DC, 700–3600 RPM; ivme/tako/ses; 50 kHz, 5 s, 1951 fiziksel kayıt, normal ve mekanik kusurlar. | Resmî HTML okundu; ticari lisans ve bağımsız motor envanteri netleşmedi. 1951 motor değil. Araştırma karantinası; ticari eğitim girişi yok. |
| [Paderborn](https://mb.uni-paderborn.de/en/kat/research/bearing-datacenter) | Rulman deneyleri, ivme ve motor akımı. | CC BY-NC 4.0 resmî sayfada doğrulandı; ticari kullanım için yazarla iletişim gerektiği belirtiliyor. Rulman sayısı motor sayısı değil. Bu turda motor/örnekleme/etiket dosya envanteri tamamlanmadı; ürün eğitimine alınmaz. |
| [Electric Motor Temperature](https://www.kaggle.com/datasets/wkirgsn/electric-motor-temperature), katalog v3 | PMSM 185 saat, katalog API'sinde doğrulandı. Yol haritasındaki 2 Hz ve kanal açıklaması bu turda ham dosyadan doğrulanmadı. | Katalog API'si CC BY-SA 4.0 gösteriyor. Fiziksel motor sayısı bilinmiyor; bağımsız motor genelleme kaynağı sayılmaz. Termal yöntem adayı; lisans/ölçüm yeri ayrıca değerlendirilir. |
| [SKAB](https://github.com/waico/SKAB), v0.9 açıklaması | Pompalı tek testbed; RMS ivme, akım/gerilim, gövde/sıvı sıcaklığı, basınç/akış, anomaly/changepoint. README 34 anomalili/35 toplam CSV. | Depo GPL-3.0; veri özel lisansı ayrıca kesinleşmedi. Ham ivme değil. Motor adedi/gerçek kanal hızı dosyadan kontrol edilmedi. Alarm/olay değerlendirme adayı; ham titreşim eğitimine girmez. |
| [Sofia DC servo](https://data.mendeley.com/datasets/g28trvywnx/12), v12 | Bir tarif edilen PM DC servo; 98 koşul, 385 dosya. Akım sinyali 1 MS/s volt; titreşim WAV 44.1 kHz, spot XLS, ses M4A; ardışık edinim. | CC BY 4.0 katalogda. Sensörler senkron değil, akım A dönüşüm katsayısı kaydedilmemiş. Genel füzyon eğitiminden çıkar; ayrı kanal şekil analizi adayı. 98 bağımsız tekrar değil. |
| [KAIST AC](https://data.mendeley.com/datasets/gr8c9ckhxh/3), v3 | Farklı kapasiteli AC; faz akımı 100 kHz, z ivme/tork 25.6 kHz; sabit/değişen hız, dört kusur. | CC BY 4.0 katalogda. Yedi parçalı arşiv; bu DOI tek parça. Bağımsız motor sayısı ve tüm parçalar doğrulanmadı. İleriki AC kolu; toplu indirme yok. |
| [CWRU](https://engineering.case.edu/bearingdatacenter/download-data-file) | DE/FE ivme ve RPM; 12/48 kHz, normal ve tek nokta rulman kusurları resmî sayfada. | Ticari eğitim lisansı ve bağımsız motor sayısı bu sayfadan doğrulanmadı. Literatür/regresyon adayı; genel motor modelinin tek kaynağı olmaz. |

Bir kaynağı ürün eğitimine açma koşulu: lisans kaydı, dosya hash'leri, fiziksel
motor/oturum/kusur kimlikleri, birim/konum/sensör hızı, eşzamanlılık ve sağlık
etiketinin gerekçesi birlikte kayda girmeli. Bilinmeyenler JSON'da `null` kalır.
İlk deneyde source-labelled healthy kullanımı, kendi cihazımız için fiziksel
kalibrasyon veya yerinde sağlıklılık onayı yerine geçmez.

Öncelik: OpenBLDC küçük gerçek uçtan uca deney → kimlik düzeltme ve yeni holdout
→ telefonun bir sağlıklı/bir farklı koşul örneği → CARTIF lisans/oturum kapısı.
Bu sırada yerel STM32 yalnız ortak okuyucu ve daha sonra doğrulanmış kurulum
referansı koludur. İndirilebilir olmak, bütün kaynakları tek eğitim tablosunda
birleştirmemiz gerektiği anlamına gelmez.

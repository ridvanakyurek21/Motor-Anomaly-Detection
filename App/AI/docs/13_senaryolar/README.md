# Sorun olduğunda ne yapacağız?

[Doküman haritasına dön](../README.md) · Plan sürümü 1 · 18 Ekim 2026

| Senaryo | İlk ayrım/kontrol | Karar ve sonraki iş |
|---|---|---|
| Dosya var ama parse olmuyor | HTML/JSON hata, LFS pointer, hash/CRC | Karantina; tekrar indirme yalnız eksik dosyaya; healthy sayma |
| Kaynak sürümü farklı | metadata/DOI/commit ve alan farkı | Yeni adapter sürümü; eski kaynak açıklamasını otomatik taşıma |
| CSV/MAT aynı deney | Semantik eşdeğer grup | Tek temsil, aynı split; ham kopyayı silme gerekmiyor |
| Motor kimliği bilinmiyor | Kaynak manifesti ve deney protokolü | Yeni motor iddiasını kapat, kayıt/oturum deneyi yap |
| Aynı arızalı rulman taşınmış | defect_instance ilişkisi | Yeni kusur testi için aynı grupta tut |
| Normal veri az | Bağımsız oturum ve koşul süreleri | Yerel normal kayıt topla; eşik güveni düşükse çekimser |
| Normal etiket şüpheli | Bakım/deney gerekçesi | Referans dışında tut; anomali modeli kendi etiketini doğrulamasın |
| Arıza etiketi motor kimliğiyle çakışıyor | Her motor×etiket tablosu | Sınıflandırma sonucunu nedensel arıza kanıtı sayma |
| Düşük banda indirince başarı kayboluyor | Frekans içeriği ve ölçüm zinciri | Hedef sensörün göremediği sinyali AI ile var sayma; kapsamı daralt veya ayrı donanım işi |
| Akım artıyor ama yük değişmiş | RPM/yük/besleme/termal bağlam | Destekli koşullu model veya unknown; direkt elektrik arızası deme |
| Sıcaklık yüksek ama ortam sıcak | Prob-ortam ve çalışma geçmişi | Termal bağlam; ölçüm yeri değişmişse referans incele |
| Yük bilgisi yok | Hız/duty güvenilir mi, destek alanı | Koşul kestirimi varsa estimated; belirsizlikte çekimser |
| Profil yok | Kanal/aile bilgisi yeterli mi | Genel veri kalitesi çalışır; uygunluğu kanıtlanmamış motor skoru kapalı |
| Profil yanlış | Ölçüm/etiket çelişkisi | Girdi incelemesi; geçmişi sessizce yeniden etiketleme |
| Montaj değişti | mount_revision/eksende dağılım farkı | Etkilenen reference stale; yeni normal ve doğrulama |
| Sensör koptu | status/gap/tazelik | İlgili dal unavailable; önceden doğrulanmış tek dal varsa devam |
| Saat/reset/sequence sorunu | boot ve modüler sayaç | Segment sınırı, warmup; boşluğu örnekle doldurma yok |
| Dış veri başarılı, STM32 başarısız | Birim/bant/montaj/domain | Yerel baseline ve adaptasyon; dış testi yerel kanıt sayma |
| Normalde çok alarm | Önce kalite sonra koşul ve threshold | Testte eşik oynama yok; yeni dev deneyi ve yeni test |
| Arızayı kaçırıyor | Sinyal var mı, etiket doğru mu? | Özellik/bant/kapsam analizi; kaçırmayı raporda koru |
| Sinir ağı basitten kötü | Aynı split/bütçe mi? | Basit modelle devam; karmaşıklık hedef değil |
| Sürekli drift | Sensör/ortam/bakım mı? | Otomatik öğrenmeyi açma; referans inceleme kuyruğu |
| Hiç gerçek arıza yok | Saha etiketleri | Sapma izleme teslimi; recall/RUL iddiası yok |
| PC donuyor | RAM/worker/IO ölçümü | Chunk, tek worker, checkpoint; daha çok GB açma yok |
| Güç kesildi | Geçici dosya/completion manifest | Hash ile kaldığı yer; yarım paketi release yapma |
| Canlı worker geride kaldı | Kuyruk yaşı ve üretim zamanı | Backlog işareti; stale skoru canlı göstermeme |
| Yanlış model/reference yüklendi | Şema/aile/hash uyumu | Yüklemeyi reddet, önceki uyumlu paket veya unavailable |
| Yeni aile talebi | Kanal ve ölçüm anlamı | P8 dalı ve yeni test; mevcut eşikleri kopyalama |
| Lisans/erişim belirsiz | Kaynak kanıtı eksik | Ürün eğitimini beklet; diğer kaynak/yerel veriyle ilerle |
| Test seti defalarca görüldü | Deney erişim geçmişi | Development olarak yeniden adlandır; yeni holdout |
| Arşiv çok parçalı | Üye listesi/açma testi | Eksik parça olmadan tam içerik varsayma |

Bu liste bütün geleceği garanti etmez. Yeni sorun aynı biçimde belirti→kanıt→karar→test→sürüm kaydı olarak eklenir. Bilinmeyeni açık bırakmak, yanlış kesinlikten daha doğru planlama davranışıdır.

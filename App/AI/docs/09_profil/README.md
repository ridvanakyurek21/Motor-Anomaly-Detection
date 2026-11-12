# Profil ve motor başına kişiselleştirme

[Doküman haritasına dön](../README.md) · Plan sürümü 1 · 18 Ekim 2026

## Profil ekranı tasarımı
Kullanıcı her alanı bilmek zorunda değil. Bilinmiyor seçeneği vardır. Profil, desteklenmeyen sensör/fiziksel anlamı uyumlu hale getirmez.

| Alan | Nereden | Ne için |
|---|---|---|
| motor_id, installation_id | Uygulama oluşturur | Fiziksel motor ve kurulum geçmişi |
| Aile, marka/model | Kullanıcı/etiket; kanıtlılık kaydı | Uygun modülü seçme; marka özellik olarak zorunlu değil |
| Nominal V/A/W/RPM | Motor etiketi ve birim | Bağlam ve tutarlılık; nominal değer otomatik güvenlik sınırı değil |
| Redüktör, oran, ölçülen mil | Kullanıcı ve doğrulama | Çıkış/motor devri ayrımı |
| Yük/iş şekli, yön, çalışma çevrimi | Kullanıcı + ölçüm | Koşul kapsamı ve rejim |
| Sensör, ölçek, hız, firmware | SDK/cihaz | Gerçek kanal uyumluluğu |
| Montaj yeri/ekseni, prob teması | Kurulum kaydı/foto referansı | Referans geçerliliği |
| Sağlıklı onay ve bakım geçmişi | Gerekçeli insan kaydı | Referans adaylarının kabulü |

Her değer value/unit/provenance/source/recorded_at ve gerekli yerde uncertainty taşır. Kullanıcı beyanı ölçülmüş değer değildir. Çelişki varsa iki kaynak korunur ve etkin değer gerekçeli seçilir. Profil revizyonu veri zaman aralığına bağlanır; bugünkü profil eski kayıtlara geriye dönük uygulanmaz.

## Referans yaşam döngüsü
`draft → acquisition_ready → collecting_reference → validation_pending → active → stale/suspended → retired` hedef durumlarıdır. Geçiş sebebi ve tarih tutulur. `active` için: kalite/kalibrasyon geçerli, sağlıklılık gerekçesi var, çalışma koşulu kapsamı kaydedilmiş ve ayrı oturum doğrulaması geçmiş olmalı.

Aynı motorun farklı hız/yüklerinde normal davranışı farklı olabilir. Önce desteklenen küçük koşul alanında topla; her alanda birden fazla oturum ve ayrı gün/termal başlangıç kontrolü planla. “10 dakika kaydettik, öğrendi” evrensel eşiği yok. Veri süresi, değişkenlik ve 11'deki yanlış alarm kanıtına göre artırılır.

## Kişiselleştirme neyi değiştirir?
Ortak özellik çıkarımı/model sürümü sabit kalabilir. Kurulumun merkez/ölçek/eşik ve kapsanan koşul dağılımı ayrı reference paketi olur. Ortak model + referans uyarlaması, sadece ortak model ve sadece yerel referansa karşı test edilir. Profil tek başına, profil+referans ve referanssız durum ablation deneylerinde karşılaştırılır.

## Değişiklik yönetimi
Sensör taşınması, gevşeyen montaj, başka motor, bakım/rulman değişimi, shunt veya kalibrasyon revizyonu referansı incelemeye alır. Her değişiklik tüm referansı otomatik silmez; etkilenen dal stale olur. Eski baseline saklanır; yenisi ayrı doğrulanır. Motor arızalanırken artan titreşimi otomatik normalleştirmek yasaktır.

Çalışırken veri toplamak otomatik eğitim değildir. Aday yeni normal kayıtlar ayrı kuyruğa gider; alarm dönemleri ve bakıma yakın şüpheli dönemler dışlanır. İnsan onayı, kapsam/kalite kontrolü ve ayrılmış doğrulama sonrası version bump yapılır. İlk sürümde ağırlıkların kontrolsüz online güncellenmesi yok.

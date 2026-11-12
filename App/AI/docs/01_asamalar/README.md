# Uçtan uca aşamalar ve geçiş kapıları

[Doküman haritasına dön](../README.md) · Plan sürümü 1 · 18 Ekim 2026

## Bağımlılık sırası
P0 kapsam → P1 kaynak kabulü → P2 okuyucu/şema → P3 ayrım ve kalite → P4 baseline → P5 yerel referans → P6 canlı gölge çalışma → P7 sınırlı sürüm. P8 aile genişletme ayrı dal. Elektrik ve termal dallar P2'den sonra kendi verileriyle ilerleyebilir; başarısız bir dal diğerinin başarısını sahiplenemez.

| Aşama | Somut iş | Çıktı | Geçiş koşulu | Başarısızsa |
|---|---|---|---|---|
| P0 Kapsam | Motor ailesi, gerçek sensörler, karar türü, hedef kullanım ve kayıp maliyetini yaz | scope-v1, destek matrisi | İlk iddia bir cümleyle sınanabiliyor; bilinmeyenler açık | Kapsamı tek kurulum ve kararlı rejime daralt |
| P1 Kaynak kabulü | Dosya boyutu/hash, arşiv, kaynak sürümü, lisans ve içerik örneklemesi | manifest, kaynak kartı, quarantine raporu | Seçilen dosyalarda doğrulama durumu belli; ölçüm anlamı biliniyor | Sorunlu kaynağı ertele, diğerleriyle sürdür |
| P2 Ortak okuyucu | Kaynak alanlarını fiziksel anlamlarıyla eşle; birimleri kanıtla | sürümlü adapter ve şema, küçük fixture | Beklenen örnek sayısı, zaman, birim ve etiket testleri geçiyor | Tahminle dönüştürme; araştırma karantinası |
| P3 Deney tasarımı | Bağımlı kayıtları grupla, holdout kilitle, kaliteyi ölç | split manifest, kalite raporu | Grup/kopya sızıntısı yok; test kapsamı yazılı | Bağımsızlık iddiasını düşür veya veri topla |
| P4 Model deneyi | Basit kıyaslar, özellikler, eşik ve alarm politikası | deney kartları, model adayı | Geliştirme verisinde fayda ve kaynak bütçesi gösterilmiş | Önce veri/ölçüm hatasını araştır; kör karmaşıklık ekleme |
| P5 Yerel uyarlama | Kalibre sensör ve sağlıklı onaylı farklı oturumlar | installation reference ve coverage | Ayrı yerel doğrulama oturumunda referans çalışıyor | Kalibrasyonu/montajı düzelt; profil tek başına yeterli değil |
| P6 Gölge çalışma | Canlı kararı kaydet, kullanıcıya kontrol yetkisi verme | replay/canlı eşlik, gecikme ve kararlılık raporu | Veri yolu etkilenmiyor; kabul metrikleri geçiyor | AI dalını kapat, kayıt akışı sürsün |
| P7 Sınırlı sürüm | Kilitli test, model kartı, geri dönüş ve kullanıcı mesajları | release paketi | 11 ve 14 belgelerindeki tüm zorunlu kapılar geçiyor | Araştırma sürümü olarak tut |
| P8 Genişletme | Yeni motor, yük, montaj veya sensör | yeni destek satırı ve sürüm | Yeni bağımsız test kanıtı var | Mevcut destek kapsamına dahil etme |

## Teslimlerin anlamı
D0: veri ve deney planı hazır. D1: tekrar üretilebilir dış veri araştırması. D2: tek gerçek kurulumda doğrulanmış anomali izleme. D3: birden fazla fiziksel motorla sınanmış aile modülü. D4: birden fazla aileyi yöneten ürün. D1'i D4 diye sunmayacağız. AI'ın ilk bitiş çizgisi D2/P7; D3 ve D4 ayrı genişletme hedefidir.

## Zaman ve kaynak planlaması
Takvim garantisi yerine iş ve kanıt kapıları kullanılır. P1/P2 küçük kaynak alt kümesiyle başlar; tüm 41 GB'ı açmak önkoşul değildir. İlk adapter süresi ölçüldükten sonra kalan iş tahmini güncellenir. Saha süresini eğitim süresi belirlemez: yeterli normal çalışma ve bağımsız arıza kanıtı birikmeden başarı açıklanmaz. Haftalık kapanışta tamamlanan çıktı, engel, sonraki tek iş ve kapsam değişikliği yazılır.

Aynı anda en fazla bir yeni veri okuyucu ve bir model deneyi aktif tutulur. Bir günde çok model denemek test setinin tekrar tekrar görülmesini haklı çıkarmaz. Uzun işler kaldığı yerden devam edebilir, güç kesintisi yarım çıktıyı tamamlanmış yapmaz.

# Gerçek motorda veri toplama ve uyarlama

[Doküman haritasına dön](../README.md) · Plan sürümü 1 · 18 Ekim 2026

## İlk masaüstü işler
UART açmadan mevcut SQLite snapshot'ında zaman, boşluk ve birim audit'i çalışılır. Geçmiş sağlık unknown kalır. Cihaz UID eşittir motor kimliği varsayımı düzeltilmeden fiziksel motor genellemesi yapılmaz. Donanım test raporundaki açık I2C BUSY ve kalibrasyon işleri izlenir.

## Yeni kayıt protokolü
Her oturum: motor/installation/mount/config kimliği, tarih, besleme, ortam, başlangıç sıcaklığı, yük açıklaması, ölçülen mil, operatör gözlemi ve olay zamanları. Önce hareketsiz sensör kontrolü; sonra yalnız doğrulanmış donanım çalışma sınırlarında planlı normal çalışma. Kontrol komutları bu AI planının otomatik parçası değildir; mevcut donanım test prosedürü kullanılır.

Koşul matrisi: desteklenen hız seviyeleri × gerçekten mevcut yük durumları × yön × soğuk/sıcak başlangıç × bağımsız oturumlar. Var olmayan yük düzeneğine sayısal tork uydurulmaz. İlk matris küçük tutulur; hangi hücrelerin train/reference, calibration ve test olacağı önceden seçilir. Aynı seferin kesilmiş parçaları bağımsız gün/oturum sayılmaz.

## Sağlıklı olmanın kanıtı
Kaynak/üretici bilgisi, görsel/işitsel kontrol, bakım geçmişi, ölçüm tutarlılığı ve görev davranışı kaydedilir. Bunlar kusursuzluk garantisi değildir; referans “kontrol edilen koşullarda normal kabul edilmiş” diye etiketlenir. Şüpheli motorla baseline kurulursa model yalnız onun alışılmış davranışını öğrenebilir.

## Anomali kanıtı nasıl edinilecek?
Sensör bağlantı/gap replay testleri yazılım sağlamlığını gösterir. Güvenli normal koşul değişiklikleri yanlış alarm ayrımını test eder; gerçek arıza recall'ı sayılmaz. Dış veri arızaları laboratuvar model sınamasıdır; kendi motorundaki arızayı kanıtlamaz. Gerçek arıza için uygun deney düzeneği/uzman protokolü veya doğal bakım olayı gerekir. Bu plan kullanıcıdan motora tehlikeli kusur oluşturmasını istemez.

Gerçek arıza örneği yoksa D2 teslimi “normal referanstan sapma izleme” ile sınırlanır; saha arıza yakalama oranı `not_measured`. Fault classifier ve RUL dalı bekler. Bu eksikliği sentetik arıza üreterek başarı yüzdesiyle kapatmayız.

## Kayıt sonu
DB commit sürekliliğini koru, tutarlı SQLite backup API ile snapshot al; canlı WAL veritabanını yalnız ana dosya kopyalayarak yedekleme. Snapshot hash, metadata ve oturum notunu birlikte sakla. Motor kontrol oturumu kapandıktan sonra analizi yap; uzun eğitim SDK poll döngüsüne konulmaz.

# Uygulama görevleri ve ilk sprint

[Doküman haritasına dön](../README.md) · Plan sürümü 1 · 18 Ekim 2026

## Öncelik ve bağımlılık
| İş | Bağımlılık | Somut teslim ve kabul |
|---|---|---|
| T01 | Yok | scope-v1: ilk yerel motor, sensör, rejim, kullanıcı kararı ve metrik gereksinimleri |
| T02 | T01 | OpenBLDC tam havuz/pilot eşdeğerlik + kaynak commit manifesti |
| T03 | T02 | Motor/kusur kimlik tablosu; çözülemeyenler için sınırlı iddia kararı |
| T04 | T01 | Telefon v1 için tek healthy/tek farklı durum parse, MAT/CSV eşleşmesi |
| T05 | T02/T04 | Şema 2 tasarımı ve mevcut pilotu bozmayan migration testleri |
| T06 | T05 | Kaynak kalite/etiket raporu; tüm hariç tutma nedenleri |
| T07 | T03/T06 | Sızıntısız split manifesti ve kilitli yeni test |
| T08 | T07 | Batch/chunk/causal özellik eşliği ve filtre raporu |
| T09 | T08 | E01/E02 kıyas, calibration politikası, model kartı |
| T10 | T01 | Yerel kalibrasyon ve motor/kurulum kimliği planı |
| T11 | T10 | Sağlıklı referans ve bağımsız yerel doğrulama oturumları |
| T12 | T09/T11 | Uygun aileye ait yerel baseline/uyarlama kıyası; BLDC modeli fırçalıya zorla uygulanmaz |
| T13 | T12 | Salt okunur replay worker, cursor/restart/tazelik testleri |
| T14 | T13 | Profil/reference sürümleme ve UI durum sözleşmesi |
| T15 | T13/T14 | Gölge çalışma, yük/latency/DB etkisi ve hata senaryoları |
| T16 | T15 | Kilitli saha testi, release veya kapsam daraltma kararı |
| T17 | T05 sonrası | CARTIF/GearedDC elektrik-termal kabulü; bağımsız araştırma dalı |
| T18 | P7 sonrası | KAIST/UOttawa AC-PMSM dalı ve yeni fiziksel motor testleri |

## İlk sprintin sınırı
T01–T07'nin küçük gerçek alt kümesi hedeflenir. İlk somut adım kaynak kartı ve dosya/deney kimliği manifestidir; yeniden toplu indirme veya büyük sinir ağı eğitimi değildir. OpenBLDC kimlik engeli çözülmezse T03 sınırlı iddia kararıyla kapanabilir, “yeni motor genellemesi” kapısı açık kalır. Yerel DC kolu bu sırada kendi sağlıklı referansını hazırlayabilir.

## Şu an kullanılabilir komutlar
Proje kökünden salt envanter:
```bash
python3 datasheet/tools/catalog.py
```
Mevcut pilotun yazılım sınır testleri:
```bash
python3 -m unittest discover -s Tests/Application -p test_ai.py -v
```
Bunlar yeni kapsamın bütün işlerini gerçekleştirmez. Gelecekteki import/train/release komutları henüz yazılmadığından çalışıyormuş gibi verilmedi. `python3 -m App.AI.run pilot` mevcut araştırma çıktısını yeniden üretebilir; mevcut kanıtı korumadan rutin plan okuma sırasında çalıştırılmaz.

## Her görev kapanış kaydı
Ne değişti? Hangi raw hash/sürüm? Hangi test çalıştı? Beklenen ve gerçek çıktı? Hangi iddia hâlâ kapalı? Sonraki iş? Başarısız deney sonuçları silinmez. Model seçimi kullanıcıya danışmayı gerektirmeyen rutin araştırma olabilir; ürünün vaat ettiği kullanım ve kabul maliyeti açık gereksinim olarak kayda alınmalıdır.

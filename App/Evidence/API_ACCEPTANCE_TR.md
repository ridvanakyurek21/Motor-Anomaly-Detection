# UART API v1.1 kabul kararı

**Kabul: v1.1 komut/paket sözleşmesi, tanımlı sınırlar içinde sabitlendi.**
Firmware 1.0.0-rc1 olarak kalır; bu karar ürün güvenliği/kalibrasyon sertifikası değildir.

Gerçek kart kanıtı: `App/Evidence/api-v1-acceptance.json`.
UID: 004100173235510c36363436. Boot: 3909402999. Test: --motor-test.
74 rapor kaydı, FAIL yok. OBSERVED ve UNVERIFIED kayıtlar onaylanmış fiziksel
ölçüm doğruluğuna yükseltilmedi. Rapordaki ELF SHA256 değerleri yerel Debug/Firmware
ve yazılım test manifestindeki ELF'lerle eşleşiyor; flash içeriğini bağımsız
GDB compare-sections ile doğrulama yerine geçmez.

## Geçen gerçek API denetimleri

- Yetenek/sensör tanımları; birim/ölçek/hız seçenekleri.
- Geçersiz ayarın revision'ı değiştirmemesi.
- Yayın hızları: ADXL 50 hedef/48.496 Hz, INA 2/1.995 Hz, NTC 1/0.921 Hz,
  BME 1/0.921 Hz, encoder 5/4.911 Hz. Kısa pencere ölçümü ve toleransları içinde PASS.
- Yalnız BME280 sensör seçimi; varsayılan ayarlara dönüş.
- ARMED durumunda ayar değişikliğinin reddi.
- Beş sensörde geçerli akış, diagnostics error_samples=0.
- ARM olmadan DUTY reddi, +/-20% fiziksel hareket ve encoder yön değişimi.
- STOP/ESTOP/heartbeat kesilince durma; yeni ARM olmadan hareket reddi.
- Heartbeat zaman aşımı ARMED 517 ms, hareket sırasında 527 ms.
- 30 saniye varsayılan akışta sıra kaybı/sürücü hatası yok; SQLite integrity=ok.
- STOP_ACQ sonrası yeni örnek yok; son durum disarmed/duty0/faults0/token0.
- Capability müzakeresinden sonra yeni host parser/CRC hatası=0.

## Açık bulgular

Önceki boot'ta ortak I2C cihazları BUSY/I2C hatası vermişti. Bu koşul bu
çalıştırmada yok. Güç/reset sonrası I2C toparlanma sorununun nedeni ve kalıcı
çözümü kanıtlanmadı. Bu, dahili firmware düzeltmesi gerektirebilir; mevcut UART
komutlarının/alanlarının anlamı değiştirilmeden ele alınmalıdır.

Başlangıç müzakeresinde host invalid_payloads=1; sonraki artış=0. Firmware
boot toplam retransmits=364, stabil 30 s pencerede tekrar/duplicate/hata artışı=0.
Başlangıçtaki resync/PC hazırlığı ve tekrar gönderimler incelenmeden bütün sayaçlar
sıfır veya iletişim her koşulda hatasız denmez.

NTC/encoder kalibrasyonu, INA ölçüm doğruluğu, PWM dalga şekli ve yük altında
çalışma UNVERIFIED kalır. Ayarlar RAM-only; firmware'de sensör eşiklerine bağlı
bağımsız akım/sıcaklık/stall trip politikası yok. UART kimlik doğrulama/şifreleme yok.

## Sabitleme

Uygulama bu sözleşmeyle geliştirilebilir. Mevcut opcode, alan yerleşimi,
birim, ölçek ve hata anlamları değiştirilmez. Yeni özellikler capabilities ile
bildirilir ve geriye uyumlu eklenir. Uyumsuz değişiklik ayrı major/API uyumluluk
katmanı gerektirir. Firmware iyileştirmeleri için API'nin değiştirilmesi gerekmez.

`manifest.json` güncel sözleşme ve derlenmiş ELF hash'lerini içerir. Önceki
manifest/başarısız gerçek test silinmedi; kabul geçmişi korunur.

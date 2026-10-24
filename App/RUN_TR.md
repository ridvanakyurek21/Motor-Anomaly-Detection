# Kartı çalıştırma ve doğrulama

Proje kökünde çalışın. Mimari [README.md](README.md), uygulama API/SDK rehberi
[PC/README.md](PC/README.md), sabit tel sözleşmesi [API_V1.md](API_V1.md).
Gerçek kart sonuçları ve açık konular [Evidence/README.md](Evidence/README.md).

## Bağlantılar

| İşlev | Pin / ayar |
|---|---|
| UART2 | PA2 TX → USB–UART RX, PA3 RX ← USB–UART TX, ortak GND; 115200 8N1 |
| SWV | PB3/TRACESWO, ST-LINK; ITM port 0; çekirdek 168 MHz |
| I2C1 | PB6 SCL, PB9 SDA; 100 kHz, open-drain; sensörler ortak mutex kullanır |
| ADXL345 | 0x53, alternatif 0x1D |
| INA226 | 0x40; R100 = 0.1 Ω, varsayılan yaklaşık ±0.8 A ölçüm aralığı |
| BME280 | 0x76, alternatif 0x77 |
| NTC | PA0 ADC1_IN0, 12 bit |
| Encoder | PC6 TIM3_CH1 A, PB5 TIM3_CH2 B; x4, ARR=65535 |
| Motor | PE9 TIM1_CH1 RPWM, PE11 TIM1_CH2 LPWM; 20 kHz |
| Enable | PB0 R_EN, PB1 L_EN; açılış LOW |

NTC: 10 kΩ NTC, 10 kΩ seri direnç, low-side, Beta3950 varsayımı.
Encoder: çıkış mili turu başına 3960 x4 count varsayımı. Bu iki ölçek referansla
kalibre edilene kadar uyarı bayrağı taşır. Sürücü mantık beslemesi, motor beslemesi
ve ortak GND kart düzeniyle uyumlu olmalıdır. USB–UART, native USB CDC değildir.

## Derleme, yükleme ve SWV

1. CubeIDE'de `STM32_Motor_Monitoring` projesinin Debug yapılandırmasını derleyin.
2. `STM32_Motor_Monitoring.launch` içindeki C/C++ Application ve yükleme dosyasının
   `Debug/STM32_Motor_Monitoring.elf` olduğunu kontrol edin.
3. Karta Debug ile yükleyin ve Resume yapın.
4. SWV ITM Data Console'da çekirdek saatini 168000000, stimulus portunu 0 seçin;
   trace kaydını başlatın. INIT/BOOT/RTOS/HEALTH loglarını inceleyin.

Bağımsız derleme:

```sh
python3 App/build_firmware.py
```

Bu yol `Firmware/STM32_Motor_Monitoring.elf` üretir; CubeIDE Debug ELF'inden ayrı
bir çıktıdır ve otomatik flash yapmaz. Derleyici `ARM_CC` ile seçilebilir.
CubeMX kod üretiminden sonra `python3 App/restore_cubemx.py`, CubeIDE Refresh ve
Clean/Build uygulayın. `.cproject` dosyasındaki `<?fileVersion 4.0.0?>` satırını
silmeyin; FreeRTOS include/source yollarının makefile'lara aktarımı buna bağlıdır.
Geliştirme kontrolleri: [Tests/README.md](../Tests/README.md).

## PC bağlantısı

```sh
python3 -m pip install -r requirements.txt
python3 -m serial.tools.list_ports
python3 App/PC/console.py /dev/ttyUSB0
```

Port izni yoksa `sudo usermod -aG dialout "$USER"` sonrasında oturumu yeniden açın
veya aynı terminalde `newgrp dialout` kullanın. Tek portta tek konsol/test açık olsun.
Keşifte UID, boot/session ve ACK görülmelidir.

Konsol komutları:

| Komut | İşlem |
|---|---|
| `status`, `statusx` | Motor durumu ve geniş uygulama durumu |
| `caps`, `config`, `diag`, `sensor 1` | Yetenekler, RAM ayarları, tanı ve descriptor |
| `start`, `stopacq` | Sensör akışını aç/kapat; motor başlatmaz |
| `arm`, `duty 20`, `duty -20` | Ayrı ARM sonrası işaretli PWM yüzdesi |
| `stop`, `disarm` | PWM sıfır, ARM tokenı geçersiz |
| `estop`, `clear` | Kilitli fault oluştur / neden incelendikten sonra temizle |
| `set adxl_hz 50`, `defaults` | Uygun koşullarda RAM ayarı / varsayılanlar |
| `hb on`, `hb off` | PC'nin otomatik heartbeat'ini aç/kapat |
| `quit` | Konsoldan çıkış; durdurma denenir |

`duty 89` desteklenir; konsol 89'u wire üzerinde 8900 olarak kodlar.
Heartbeat ARM/RUNNING durumunda 500 ms kesilirse fault oluşur. CLEAR hareket
başlatmaz. Konsolu Ctrl+C ile kapatmak sonraki oturumda ESTOP fault'u bırakabilir.
FAULTED durumunda ARM denemeden önce sebebi inceleyin.

## Otomatik kart testleri

Tek yönlü 80 saniyelik PWM profili (ön kontrol süresi hariç):

```sh
python3 App/PC/hardware_test.py /dev/ttyUSB0 --ramp-80s
```

Motor sabitlenmişken ve başında durularak çalıştırılır. Önce üç saniyelik
sensör/besleme kontrolü yapılır; INA226/VBS gerilimi doğrulanmadan hareket
başlamaz. Ön darbe veya yön değiştirme yoktur: PWM t=0'da %0, t=1'de %2,
t=5'te %10, t=50'de %100 olur; %100'de en az 30 saniyeden sonra STOP gönderilir.
UART yanıt gecikmeleri nedeniyle fiziksel süre milisaniye düzeyinde tam 80 saniye
garanti edilmez; cihaz zamanları rapora yazılır. Takvim gecikmesi, sensör hatası,
veri kesintisi, reset, INA226 R100 akım sınırı veya %30 ve üstünde encoder
hareketinin görülmemesi testi keser. Önceki kilitli fault otomatik temizlenmez.
Raporlar mevcut `App/Validation/hardware-*/` düzeninde saklanır. Sanal zaman testi:
`python3 -m unittest discover -s Tests/Application -p test_ramp_80s.py`.

Motor hareketi istemeyen API kontrolü:

```sh
python3 App/PC/api_acceptance.py /dev/ttyUSB0
```

Yaklaşık üç dakikalık son kabul, motor sabitlenmişken ve başında durularak:

```sh
python3 App/PC/api_acceptance.py /dev/ttyUSB0 --final-3min
```

API/ayar/sensörler, kısa ±20% hareket, yön/STOP/ESTOP/heartbeat, kademeli
70/80/90/100% PWM ve 100%'de 10 saniye tutma içerir. Kalan süre motor kapalı akış
kontrolüdür. Bu profil STOP/CLEAR/STOP_ACQ ile güvenli hazırlık yapıp RAM ayarlarını
varsayılana döndürebilir. Normal kabul modu özel RAM ayarlarını otomatik silmez;
varsayılan ayar bekler. Hata olursa erken durur. Sonunda STOP ve STOP_ACQ dener.

100%'de 30 saniyelik ayrı profil:

```sh
python3 App/PC/hardware_test.py /dev/ttyUSB0 --high-speed-30s
```

Bu profil 20%'den yumuşak başlar, 70/71/.../100% kademeleri kullanır. R100 ile
sert kalkışta INA226 ölçüm taşması görüldüğü için rampa korunmalıdır. Test kodundaki
akım/hata denetimlerini atlamayın. Host örneklemesi çok kısa kalkış akımını kaçırabilir.

Uzun akış ve referansla fiziksel ölçüm: [QUALIFICATION_TR.md](QUALIFICATION_TR.md).
Yazılım testi kalibrasyon veya osiloskop ölçümü yerine geçmez.

## Raporlar ve geçmiş

Yeni raporlar ve DB'ler `App/Validation/` altında üretilir. Kaynak kontrolüne dahil
edilmez. Önceki ölçümler tek `App/Data/bench-history.sqlite` dosyasına birleştirilmiştir;
aynı boot'ta kalıcı kayıt onayının ilerlemesi için bu geçmiş korunur.
Konsol/SDK uygulaması da kendi DB'sini yeniden bağlantıda tekrar kullanmalıdır.
Yalnız gerekli gerçek kart raporları `App/Evidence/` içinde saklanır.

Sensör hata kodu, sıfır yeni örnek veya ilerlemeyen sequence varsa motor testini
başarılı saymayın. Önceki bir reset sonrasında I2C BUSY gözlendi; güç döngüsünden
sonra kabul geçti. Tekrarında SWV ve tanı raporunu kaydedin; yalnız tekrar denemek
kök nedeni çözdüğümüz anlamına gelmez.

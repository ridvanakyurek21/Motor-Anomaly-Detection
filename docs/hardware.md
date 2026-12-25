# Donanım

## Ana bileşenler

| İşlev | Bağlantı | Açıklama |
|---|---|---|
| MCU | STM32F407VGT6 | STM32F4 Discovery, 168 MHz |
| Motor | JGB37-520, 12 V, 110 rpm | Redüktörlü DC motor |
| Motor sürücü | BTS7960 | RPWM/LPWM; yön ve enable |
| UART | USART2 PA2/PA3 | 115200, 8N1, harici USB–UART |
| I2C | I2C1 PB6/PB9, 100 kHz | ADXL345 + INA226 + BME280 ortak hat |
| ADXL345 | I2C 0x53 | İvme; fiziksel sensör söküldü, testte sanal ADXL |
| INA226 | I2C 0x40, R100 = 0.1 Ω | 12 V hattı akım/gerilim/güç |
| NTC | ADC1_IN0 PA0 | 10 kΩ, Beta3950 varsayımı |
| BME280 | I2C 0x76 | Sıcaklık, basınç, bağıl nem |
| Enkoder | TIM3 PC6/PB5 | Devrede kırık; sanal hız kullanılır |
| Motor PWM | TIM1 PE9/PE11 | 20 kHz |
| Sürücü enable | PB0/PB1 | R_EN/L_EN |

## Motor güvenliği

- Açılış durumu: motor durur.
- Hareket için ayrı `ARM` ve `DUTY` gerekir; `DUTY` hız geri beslemesi değil PWM oranıdır.
- Heartbeat 500 ms içinde gelmezse firmware motoru durdurur ve fault kilitlenir.
- Sunucu tarafında PIN'li kontrol, ölü adam ve yazılım E-stop vardır.
- **Fiziksel acil durdurma donanımı yoktur.** Bu, üretim için açık bir risktir.

## Ölçüm sınırları

- Enkoder kırık olduğu için RPM değeri titreşimden tahmin edilen sanal hızdır.
- Fiziksel ADXL345 söküldü. Güncel test düzeni `--virtual-adxl` ile sanal sinyal üretir;
  bu gerçek titreşim ölçümü değildir. Fiziksel sensörle alınmış eski gerçek kayıtlar
  veri arşivinde ayrı tutulur.
- INA226 ölçümü yaklaşık 800 mA üzerinde doyma yapabilir.
- NTC ve enkoder ölçekleri bağımsız referansla kalibre edilmemiştir.
- I2C hattı motor çalışırken kablo/EMI kaynaklı kopma yaşayabilir; firmware I2C kurtarma
  ve sensör arızası tespiti içerir.

## Veri etiketleri

Ham örneklerde sınıf etiketi yoktur. `healthy`, `overload`, `imbalance`, `encoder`
gibi oturum etiketleri `App/AI/work/faz-c-veri-v1/sessions.json` içinde tutulur.

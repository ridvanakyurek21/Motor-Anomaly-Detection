# 45 yerel kaynak için kullanım kararları

[Doküman haritasına dön](../README.md) · Plan sürümü 1 · 18 Ekim 2026

## Öncelik anlamı

P1: ilk iş; P2: ilk sağlam veri hattından sonra; P3: yardımcı/ertelenmiş; gated: doğrulama engeli var. Öncelik başarı puanı değildir. Listede olan her dosyanın modele girmesi hedeflenmez. Hiç dosyası olmayan kaynaklar ilk teslimi engellemez.

## Her kaynak için karar

### 01. Vibration and Current Dataset of Three-Phase Permanent Magnet Synchronous Motors with Stator Faults

- Kimlik: `mendeley:rgn5brrgrn`; katalog sürümü: `5`.

- Yerel anlık durum: 3/3 son dosya; 6.974 GB; yarım 0.000 GB. Bu sayım bütünlük kanıtı değil.

- Öncelik/rol: **P2** — Ayrı PMSM/AC titreşim ve faz akımı dalı.

- Açılacak kapı: Yerel sürüm v5; eski v2 açıklamaları yeniden kontrol edilmeli. Faz akımı INA DC giriş akımı değildir.

- [Yerel kaynak envanteri](../../../../datasheet/datasets/pmsm/kaist_stator_faults_rgn5brrgrn_v5/DATASET_README_TR.md)



### 02. Multi-Sensor Condition-Monitoring Dataset of a Brushed DC Servo Motor

- Kimlik: `mendeley:g28trvywnx`; katalog sürümü: `13`.

- Yerel anlık durum: 203/393 son dosya; 0.943 GB; yarım 0.005 GB. Bu sayım bütünlük kanıtı değil.

- Öncelik/rol: **P3** — Tek kanal şekil analizi.

- Açılacak kapı: v13 ile eski v12 farkını kontrol et; önceki açıklamadaki ardışık edinim ve bilinmeyen A dönüşümü çözülmeden füzyon yok.

- [Yerel kaynak envanteri](../../../../datasheet/datasets/dc_brushed/sofia_servo_g28trvywnx_v13/DATASET_README_TR.md)



### 03. A Smartphone-Based Acoustic Dataset for Permanent Magnet Debonding Diagnosis in Brushed DC Motors

- Kimlik: `mendeley:bxcnxfm94c`; katalog sürümü: `5`.

- Yerel anlık durum: 86/86 son dosya; 0.107 GB; yarım 0.000 GB. Bu sayım bütünlük kanıtı değil.

- Öncelik/rol: **P3 / kabul bekliyor** — Ses araştırması; mevcut STM32 sensör hattına doğrudan eğitim girdisi değil.

- Açılacak kapı: Kanal/birim/sağlık etiketi/fiziksel motor/bağımsızlık henüz bu plan kapsamında doğrulanmadı. Kaynak adına bakarak eğitim rolü atanmaz.

- [Yerel kaynak envanteri](../../../../datasheet/datasets/dc_brushed/magnet_debonding_audio_bxcnxfm94c_v5/DATASET_README_TR.md)



### 04. A smartphone-based vibration dataset for induction motor fault diagnosis under different speed and load conditions

- Kimlik: `mendeley:rs4vz8n3t5`; katalog sürümü: `1`.

- Yerel anlık durum: 72/72 son dosya; 0.319 GB; yarım 0.000 GB. Bu sayım bütünlük kanıtı değil.

- Öncelik/rol: **P1** — Düşük bant ikinci titreşim benchmarkı.

- Açılacak kapı: MAT/CSV aynı deney olabilir; yerçekimli/çıkarılmış alanları, birim ve motor kimliğini doğrula. Telefon ölçümü ADXL ile eşdeğer değil.

- [Yerel kaynak envanteri](../../../../datasheet/datasets/ac_induction/smartphone_vibration_rs4vz8n3t5_v1/DATASET_README_TR.md)



### 05. DUDU_BLDC_1_5

- Kimlik: `github:jerzybaranowski/dudu-bldc-1-5-dataset-v1.0.0`; katalog sürümü: `f2227530745bf7f554eacadd347f62fd8bfb8bf4`.

- Yerel anlık durum: 142/142 son dosya; 0.554 GB; yarım 0.000 GB. Bu sayım bütünlük kanıtı değil.

- Öncelik/rol: **P2** — BLDC akım şekli ve koşul/kimlik karışması araştırması.

- Açılacak kapı: Faz/ölçüm noktası, volt→A katsayısı, raw/özellik tekrarları ve motor×arıza karışmasını doğrula; DC bus ile otomatik birleştirme.

- [Yerel kaynak envanteri](../../../../datasheet/datasets/bldc/dudu_bldc_1_5/DATASET_README_TR.md)



### 06. MOTOR FAULT DETECTION DATA

- Kimlik: `figshare:27216219`; katalog sürümü: `1`.

- Yerel anlık durum: 22/22 son dosya; 5.539 GB; yarım 0.000 GB. Bu sayım bütünlük kanıtı değil.

- Öncelik/rol: **P2-gated** — Kaynak keşfi sonrası karar.

- Açılacak kapı: Başlık motor fault olsa da alan, motor, birim ve etiketler henüz bu planla doğrulanmadı; doğrudan eğitim yok.

- [Yerel kaynak envanteri](../../../../datasheet/datasets/ac_induction/motor_fault_detection_figshare_27216219/DATASET_README_TR.md)



### 07. Triaxial Bearing Vibration Dataset of Induction Motor under Varying Load Conditions

- Kimlik: `mendeley:fm6xzxnf36`; katalog sürümü: `2`.

- Yerel anlık durum: 38/38 son dosya; 0.159 GB; yarım 0.000 GB. Bu sayım bütünlük kanıtı değil.

- Öncelik/rol: **P2** — AC titreşim/yük araştırması.

- Açılacak kapı: Kayıt/asset/kusur kimliklerini doğrula; akım veri kümesiyle senkron eşleşme varsayma.

- [Yerel kaynak envanteri](../../../../datasheet/datasets/ac_induction/triaxial_bearing_load_fm6xzxnf36_v2/DATASET_README_TR.md)



### 08. Current Signature Dataset of Three-Phase Induction Motor under Varying Load Conditions

- Kimlik: `mendeley:gxdd74czwh`; katalog sürümü: `1`.

- Yerel anlık durum: 39/39 son dosya; 0.159 GB; yarım 0.000 GB. Bu sayım bütünlük kanıtı değil.

- Öncelik/rol: **P2** — AC faz akımı/yük araştırması.

- Açılacak kapı: Ölçüm noktası ve RMS/ham biçimi; INA aktarımı yok, benzer adlı titreşimle eşzamanlılık kanıtı şart.

- [Yerel kaynak envanteri](../../../../datasheet/datasets/ac_induction/current_signature_load_gxdd74czwh_v1/DATASET_README_TR.md)



### 09. Vibration, Acoustic, Temperature, and Motor Current Dataset of Rotating Machine Under Varying Load Conditions for Fault Diagnosis

- Kimlik: `mendeley:ztmf3m7h5x`; katalog sürümü: `6`.

- Yerel anlık durum: 3/3 son dosya; 4.255 GB; yarım 0.000 GB. Bu sayım bütünlük kanıtı değil.

- Öncelik/rol: **P2** — Yük ve çoklu sensör araştırması.

- Açılacak kapı: Akım/sıcaklık/titreşim/ses ortak zaman ve motor ailesi kanıtı gerekir. Ses mevcut kartın girdisi değil.

- [Yerel kaynak envanteri](../../../../datasheet/datasets/machine_type_unconfirmed/kaist_multisensor_load_ztmf3m7h5x_v6/DATASET_README_TR.md)



### 10. University of Ottawa Electric Motor Dataset – Vibration and Acoustic Faults under Constant and Variable Speed Conditions (UOEMD-VAFCVS)

- Kimlik: `mendeley:msxs4vj48g`; katalog sürümü: `1`.

- Yerel anlık durum: 257/257 son dosya; 3.245 GB; yarım 0.000 GB. Bu sayım bütünlük kanıtı değil.

- Öncelik/rol: **P2** — AC dış sınama ve kimlik/etiket analizi.

- Açılacak kapı: Sağlıklı birim sayısını ve her motorun etiketini özgün protokolle doğrula; tek başına yeni motor başarısı kanıtı yapma.

- [Yerel kaynak envanteri](../../../../datasheet/datasets/ac_induction/uottawa_eight_motors_msxs4vj48g_v1/DATASET_README_TR.md)



### 11. OpenBLDC_full

- Kimlik: `github:Atikas/OpenBLDCData`; katalog sürümü: `1ce35456f83be8f36aec183ab19d6e6e46603023`.

- Yerel anlık durum: 347/347 son dosya; 3.584 GB; yarım 0.000 GB. Bu sayım bütünlük kanıtı değil.

- Öncelik/rol: **P1** — İlk titreşim adapteri ve DC giriş elektrik/hız araştırması.

- Açılacak kapı: Pilot/full tekrarlarını ve commit farkını eşle; motor prefix ve ortak kusurlu parça bağımsızlığını çöz. Mevcut pilot yalnız titreşim kullanıyor.

- [Yerel kaynak envanteri](../../../../datasheet/datasets/bldc/openbldc/DATASET_README_TR.md)



### 12. ITSC_winding_faults

- Kimlik: `github:ibarram/ITSC`; katalog sürümü: `7f63a56e72b24de7a577d1597ac251abfe1a5ee2`.

- Yerel anlık durum: 31/37 son dosya; 0.008 GB; yarım 0.000 GB. Bu sayım bütünlük kanıtı değil.

- Öncelik/rol: **P3 / kabul bekliyor** — İçerik incelemesinden sonra ayrı araştırma adayı.

- Açılacak kapı: Kanal/birim/sağlık etiketi/fiziksel motor/bağımsızlık henüz bu plan kapsamında doğrulanmadı. Kaynak adına bakarak eğitim rolü atanmaz.

- [Yerel kaynak envanteri](../../../../datasheet/datasets/ac_induction/itsc_winding_faults/DATASET_README_TR.md)



### 13. Induction Motor-Thermal Images

- Kimlik: `mendeley:pymtdhfzbj`; katalog sürümü: `2`.

- Yerel anlık durum: 1/1 son dosya; 0.058 GB; yarım 0.000 GB. Bu sayım bütünlük kanıtı değil.

- Öncelik/rol: **P3 / kabul bekliyor** — Görüntü araştırması; NTC zaman serisinin yerine geçmez.

- Açılacak kapı: Kanal/birim/sağlık etiketi/fiziksel motor/bağımsızlık henüz bu plan kapsamında doğrulanmadı. Kaynak adına bakarak eğitim rolü atanmaz.

- [Yerel kaynak envanteri](../../../../datasheet/datasets/ac_induction/thermal_images_load_pymtdhfzbj_v2/DATASET_README_TR.md)



### 14. Vibration and Motor Current Dataset of Rolling Element Bearing Under Varying Speed Conditions for Fault Diagnosis: Subset2

- Kimlik: `mendeley:x3vhp8t6hg`; katalog sürümü: `7`.

- Yerel anlık durum: 1/1 son dosya; 5.529 GB; yarım 0.000 GB. Bu sayım bütünlük kanıtı değil.

- Öncelik/rol: **P2** — Değişken hız düşük bant kayıp analizi ve AC araştırması.

- Açılacak kapı: Subset2 kapsamı ve diğer subsetlerle bağımsızlığı doğrula; arşiv tamamlanması sensör uyumluluğu değildir.

- [Yerel kaynak envanteri](../../../../datasheet/datasets/ac_induction/kaist_variable_speed_bearings_x3vhp8t6hg_v7/DATASET_README_TR.md)



### 15. Thermal image of equipment (Induction Motor) + 40 Ground Truths added

- Kimlik: `mendeley:m4sbt8hbvk`; katalog sürümü: `3`.

- Yerel anlık durum: 3/3 son dosya; 0.011 GB; yarım 0.000 GB. Bu sayım bütünlük kanıtı değil.

- Öncelik/rol: **P3 / kabul bekliyor** — Görüntü araştırması; NTC zaman serisinin yerine geçmez.

- Açılacak kapı: Kanal/birim/sağlık etiketi/fiziksel motor/bağımsızlık henüz bu plan kapsamında doğrulanmadı. Kaynak adına bakarak eğitim rolü atanmaz.

- [Yerel kaynak envanteri](../../../../datasheet/datasets/ac_induction/thermal_images_ground_truth_m4sbt8hbvk_v3/DATASET_README_TR.md)



### 16. SKAB

- Kimlik: `github:waico/SKAB`; katalog sürümü: `b2c0d46c2971dcbfe71e26087b6d231998bb91c2`.

- Yerel anlık durum: 79/79 son dosya; 0.014 GB; yarım 0.000 GB. Bu sayım bütünlük kanıtı değil.

- Öncelik/rol: **P3** — Alarm olay değerlendirmesi.

- Açılacak kapı: Pompa ve hazır RMS kanalları; ham motor ivmesi değil. Veri/kod kullanım koşullarını ayır.

- [Yerel kaynak envanteri](../../../../datasheet/datasets/pump_test_rigs/skab/DATASET_README_TR.md)



### 17. HUST_multimodal

- Kimlik: `github:CHAOZHAO-1/HUSTmotor-multi-modal-dataset`; katalog sürümü: `d20b7bae7bf34e0b80b96ceed1d9c91348c5fe81`.

- Yerel anlık durum: 3/3 son dosya; 0.002 GB; yarım 0.000 GB. Bu sayım bütünlük kanıtı değil.

- Öncelik/rol: **P3 / kabul bekliyor** — İçerik incelemesinden sonra ayrı araştırma adayı.

- Açılacak kapı: Kanal/birim/sağlık etiketi/fiziksel motor/bağımsızlık henüz bu plan kapsamında doğrulanmadı. Kaynak adına bakarak eğitim rolü atanmaz.

- [Yerel kaynak envanteri](../../../../datasheet/datasets/machine_type_unconfirmed/hust_multimodal/DATASET_README_TR.md)



### 18. LIAS_MCSA

- Kimlik: `github:lias-laboratory/mcsa-dc`; katalog sürümü: `23e893197118b376190d0459d42f145e8d2d9b82`.

- Yerel anlık durum: 2/2 son dosya; 0.000 GB; yarım 0.000 GB. Bu sayım bütünlük kanıtı değil.

- Öncelik/rol: **P3 / kabul bekliyor** — İçerik incelemesinden sonra ayrı araştırma adayı.

- Açılacak kapı: Kanal/birim/sağlık etiketi/fiziksel motor/bağımsızlık henüz bu plan kapsamında doğrulanmadı. Kaynak adına bakarak eğitim rolü atanmaz.

- [Yerel kaynak envanteri](../../../../datasheet/datasets/ac_induction/lias_mcsa/DATASET_README_TR.md)



### 19. Permanent Magnet Direct Current Worm Geared Motor Data: Voltage, Current, and Speed

- Kimlik: `mendeley:2rkpsss6fd`; katalog sürümü: `2`.

- Yerel anlık durum: 1/1 son dosya; 0.029 GB; yarım 0.000 GB. Bu sayım bütünlük kanıtı değil.

- Öncelik/rol: **P1** — Yerel fırçalı redüktörlü DC için elektrik/hız yöntemi adayı.

- Açılacak kapı: XLSX birimleri, fiziksel iki motor bilgisi ve sağlık etiketi doğrulansın. Dinamik kayıt arıza etiketi değildir.

- [Yerel kaynak envanteri](../../../../datasheet/datasets/dc_brushed/two_geared_dc_motors_2rkpsss6fd_v2/DATASET_README_TR.md)



### 20. Motor Resistance Thermal Drift Dataset

- Kimlik: `mendeley:79swkks8rz`; katalog sürümü: `1`.

- Yerel anlık durum: 1/1 son dosya; 0.000 GB; yarım 0.000 GB. Bu sayım bütünlük kanıtı değil.

- Öncelik/rol: **P3 / kabul bekliyor** — İçerik incelemesinden sonra ayrı araştırma adayı.

- Açılacak kapı: Kanal/birim/sağlık etiketi/fiziksel motor/bağımsızlık henüz bu plan kapsamında doğrulanmadı. Kaynak adına bakarak eğitim rolü atanmaz.

- [Yerel kaynak envanteri](../../../../datasheet/datasets/ac_induction/winding_resistance_thermal_79swkks8rz_v1/DATASET_README_TR.md)



### 21. AC Motor Testbed under constant or varying speed (AC.z05)

- Kimlik: `mendeley:gr8c9ckhxh`; katalog sürümü: `3`.

- Yerel anlık durum: 0/1 son dosya; 0.000 GB; yarım 0.000 GB. Bu sayım bütünlük kanıtı değil.

- Öncelik/rol: **P3 / kabul bekliyor** — İçerik incelemesinden sonra ayrı araştırma adayı; indirme ilk teslim için zorunlu değil.

- Açılacak kapı: Kanal/birim/sağlık etiketi/fiziksel motor/bağımsızlık henüz bu plan kapsamında doğrulanmadı. Kaynak adına bakarak eğitim rolü atanmaz.

- [Yerel kaynak envanteri](../../../../datasheet/datasets/ac_induction/kaist_industrial_ac_part_z05_gr8c9ckhxh_v3/DATASET_README_TR.md)



### 22. PMSM_inverter_reported_experimental

- Kimlik: `github:bachaabdelkabir/PMSM-inverter-fault-diagnosis`; katalog sürümü: `f4d5fa0fb883c875bb27066d4f4c2e7ea99f7dea`.

- Yerel anlık durum: 30/30 son dosya; 0.008 GB; yarım 0.000 GB. Bu sayım bütünlük kanıtı değil.

- Öncelik/rol: **P3 / kabul bekliyor** — İçerik incelemesinden sonra ayrı araştırma adayı.

- Açılacak kapı: Kanal/birim/sağlık etiketi/fiziksel motor/bağımsızlık henüz bu plan kapsamında doğrulanmadı. Kaynak adına bakarak eğitim rolü atanmaz.

- [Yerel kaynak envanteri](../../../../datasheet/datasets/pmsm/pmsm_inverter_reported_experimental/DATASET_README_TR.md)



### 23. Induction Motor Vibration and Acoustic Cellular Device (IM-VACD)

- Kimlik: `mendeley:yc8yhg5xjd`; katalog sürümü: `2`.

- Yerel anlık durum: 256/256 son dosya; 3.681 GB; yarım 0.000 GB. Bu sayım bütünlük kanıtı değil.

- Öncelik/rol: **P2** — Telefon domain farkı için ek titreşim/ses araştırması.

- Açılacak kapı: Ses ve ivme üyelerini ayır; aynı kayıt türevlerini ve fiziksel motor kimliklerini doğrula.

- [Yerel kaynak envanteri](../../../../datasheet/datasets/ac_induction/im_vacd_smartphone_yc8yhg5xjd_v2/DATASET_README_TR.md)



### 24. ZZU-MCC5 motor fault diagnosis datasets

- Kimlik: `mendeley:r3yycxfyjf`; katalog sürümü: `1`.

- Yerel anlık durum: 0/1 son dosya; 0.000 GB; yarım 0.516 GB. Bu sayım bütünlük kanıtı değil.

- Öncelik/rol: **P3 / kabul bekliyor** — İçerik incelemesinden sonra ayrı araştırma adayı; indirme ilk teslim için zorunlu değil.

- Açılacak kapı: Kanal/birim/sağlık etiketi/fiziksel motor/bağımsızlık henüz bu plan kapsamında doğrulanmadı. Kaynak adına bakarak eğitim rolü atanmaz.

- [Yerel kaynak envanteri](../../../../datasheet/datasets/ac_induction/zzu_mcc5_multifault_r3yycxfyjf_v1/DATASET_README_TR.md)



### 25. Brushless DC Motor sound dataset for PdM

- Kimlik: `mendeley:j4yr5fmhv4`; katalog sürümü: `1`.

- Yerel anlık durum: 3/43 son dosya; 0.002 GB; yarım 0.000 GB. Bu sayım bütünlük kanıtı değil.

- Öncelik/rol: **P3 / kabul bekliyor** — Ses araştırması; mevcut STM32 sensör hattına doğrudan eğitim girdisi değil.

- Açılacak kapı: Kanal/birim/sağlık etiketi/fiziksel motor/bağımsızlık henüz bu plan kapsamında doğrulanmadı. Kaynak adına bakarak eğitim rolü atanmaz.

- [Yerel kaynak envanteri](../../../../datasheet/datasets/bldc/four_bldc_audio_j4yr5fmhv4_v1/DATASET_README_TR.md)



### 26. Data for: First endurance activity of a Brushless DC motor for aerospace applications - REPRISE project

- Kimlik: `mendeley:m58bdhy2df`; katalog sürümü: `2`.

- Yerel anlık durum: 1/1 son dosya; 4.480 GB; yarım 0.000 GB. Bu sayım bütünlük kanıtı değil.

- Öncelik/rol: **P2-gated** — BLDC dayanıklılık zaman çizgisi araştırması.

- Açılacak kapı: Arşiv okunabilirliği doğrulanmış olsa da gerçek failure endpoint, sansürleme, etiket ve kanallar ayrıca incelenir; endurance adı RUL etiketi değildir.

- [Yerel kaynak envanteri](../../../../datasheet/datasets/bldc/aerospace_endurance_m58bdhy2df_v2/DATASET_README_TR.md)



### 27. A New Scheme for Fault Detection and Classification Applied to DC Motor

- Kimlik: `figshare:7102385`; katalog sürümü: `1`.

- Yerel anlık durum: 0/15 son dosya; 0.000 GB; yarım 0.000 GB. Bu sayım bütünlük kanıtı değil.

- Öncelik/rol: **P3 / kabul bekliyor** — İçerik incelemesinden sonra ayrı araştırma adayı; indirme ilk teslim için zorunlu değil.

- Açılacak kapı: Kanal/birim/sağlık etiketi/fiziksel motor/bağımsızlık henüz bu plan kapsamında doğrulanmadı. Kaynak adına bakarak eğitim rolü atanmaz.

- [Yerel kaynak envanteri](../../../../datasheet/datasets/dc_brushed/fault_detection_dc_motor_figshare_7102385/DATASET_README_TR.md)



### 28. Thermal data 2024-04-20.zip

- Kimlik: `figshare:25658493`; katalog sürümü: `1`.

- Yerel anlık durum: 1/1 son dosya; 0.000 GB; yarım 0.000 GB. Bu sayım bütünlük kanıtı değil.

- Öncelik/rol: **P3 / kabul bekliyor** — İçerik incelemesinden sonra ayrı araştırma adayı.

- Açılacak kapı: Kanal/birim/sağlık etiketi/fiziksel motor/bağımsızlık henüz bu plan kapsamında doğrulanmadı. Kaynak adına bakarak eğitim rolü atanmaz.

- [Yerel kaynak envanteri](../../../../datasheet/datasets/bldc/uas_thermal_measurements_figshare_25658493/DATASET_README_TR.md)



### 29. Sizing data 2024-06-26

- Kimlik: `figshare:26107465`; katalog sürümü: `1`.

- Yerel anlık durum: 1/1 son dosya; 0.000 GB; yarım 0.000 GB. Bu sayım bütünlük kanıtı değil.

- Öncelik/rol: **P3 / kabul bekliyor** — İçerik incelemesinden sonra ayrı araştırma adayı.

- Açılacak kapı: Kanal/birim/sağlık etiketi/fiziksel motor/bağımsızlık henüz bu plan kapsamında doğrulanmadı. Kaynak adına bakarak eğitim rolü atanmaz.

- [Yerel kaynak envanteri](../../../../datasheet/datasets/bldc/uas_sizing_measurements_figshare_26107465/DATASET_README_TR.md)



### 30. Electric Motor Temperature

- Kimlik: `kaggle:wkirgsn/electric-motor-temperature`; katalog sürümü: `3`.

- Yerel anlık durum: 1/1 son dosya; 0.122 GB; yarım 0.000 GB. Bu sayım bütünlük kanıtı değil.

- Öncelik/rol: **P2** — Termal beklenen değer yöntemi.

- Açılacak kapı: dq/faz akımı DC bus değildir; sıcaklık ölçüm noktaları NTC ile aynı değil. Sürüm ve veri kullanım koşulları kayda alınmalı.

- [Yerel kaynak envanteri](../../../../datasheet/datasets/pmsm/electric_motor_temperature/DATASET_README_TR.md)



### 31. Vibration and Motor Current Dataset of Rolling Element Bearing Under Varying Speed Conditions for Fault Diagnosis: Subset1

- Kimlik: `mendeley:vxkj334rzv`; katalog sürümü: `7`.

- Yerel anlık durum: 0/1 son dosya; 0.000 GB; yarım 0.000 GB. Bu sayım bütünlük kanıtı değil.

- Öncelik/rol: **P3 / kabul bekliyor** — İçerik incelemesinden sonra ayrı araştırma adayı; indirme ilk teslim için zorunlu değil.

- Açılacak kapı: Kanal/birim/sağlık etiketi/fiziksel motor/bağımsızlık henüz bu plan kapsamında doğrulanmadı. Kaynak adına bakarak eğitim rolü atanmaz.

- [Yerel kaynak envanteri](../../../../datasheet/datasets/ac_induction/kaist_variable_speed_part1_vxkj334rzv_v7/DATASET_README_TR.md)



### 32. Multi-mode Fault Diagnosis Datasets of Three-phase Asynchronous Motor Under Variable Working Conditions

- Kimlik: `mendeley:6s3dggj9mw`; katalog sürümü: `2`.

- Yerel anlık durum: 0/1 son dosya; 0.000 GB; yarım 0.000 GB. Bu sayım bütünlük kanıtı değil.

- Öncelik/rol: **P3 / kabul bekliyor** — İçerik incelemesinden sonra ayrı araştırma adayı; indirme ilk teslim için zorunlu değil.

- Açılacak kapı: Kanal/birim/sağlık etiketi/fiziksel motor/bağımsızlık henüz bu plan kapsamında doğrulanmadı. Kaynak adına bakarak eğitim rolü atanmaz.

- [Yerel kaynak envanteri](../../../../datasheet/datasets/ac_induction/mcc5_thu_variable_conditions_6s3dggj9mw_v2/DATASET_README_TR.md)



### 33. HUST bearing: a practical dataset for ball bearing fault diagnosis

- Kimlik: `mendeley:cbv7jyx4p9`; katalog sürümü: `3`.

- Yerel anlık durum: 0/101 son dosya; 0.000 GB; yarım 0.000 GB. Bu sayım bütünlük kanıtı değil.

- Öncelik/rol: **P3 / kabul bekliyor** — İçerik incelemesinden sonra ayrı araştırma adayı; indirme ilk teslim için zorunlu değil.

- Açılacak kapı: Kanal/birim/sağlık etiketi/fiziksel motor/bağımsızlık henüz bu plan kapsamında doğrulanmadı. Kaynak adına bakarak eğitim rolü atanmaz.

- [Yerel kaynak envanteri](../../../../datasheet/datasets/bearing_test_rigs/hust_bearings_cbv7jyx4p9_v3/DATASET_README_TR.md)



### 34. University of Ottawa Ball-bearing Vibration and Acoustic Fault Data under Constant Load and Speed Conditions (UODS-VAFDC)

- Kimlik: `mendeley:y2px5tg92h`; katalog sürümü: `1`.

- Yerel anlık durum: 0/60 son dosya; 0.000 GB; yarım 0.000 GB. Bu sayım bütünlük kanıtı değil.

- Öncelik/rol: **P3 / kabul bekliyor** — İçerik incelemesinden sonra ayrı araştırma adayı; indirme ilk teslim için zorunlu değil.

- Açılacak kapı: Kanal/birim/sağlık etiketi/fiziksel motor/bağımsızlık henüz bu plan kapsamında doğrulanmadı. Kaynak adına bakarak eğitim rolü atanmaz.

- [Yerel kaynak envanteri](../../../../datasheet/datasets/bearing_test_rigs/ottawa_rotating_element_y2px5tg92h_v1/DATASET_README_TR.md)



### 35. Vibration and Motor Current Dataset of Rolling Element Bearing Under Varying Speed Conditions for Fault Diagnosis: Subset3

- Kimlik: `mendeley:j8d8pfkvj2`; katalog sürümü: `7`.

- Yerel anlık durum: 0/1 son dosya; 0.000 GB; yarım 0.000 GB. Bu sayım bütünlük kanıtı değil.

- Öncelik/rol: **P3 / kabul bekliyor** — İçerik incelemesinden sonra ayrı araştırma adayı; indirme ilk teslim için zorunlu değil.

- Açılacak kapı: Kanal/birim/sağlık etiketi/fiziksel motor/bağımsızlık henüz bu plan kapsamında doğrulanmadı. Kaynak adına bakarak eğitim rolü atanmaz.

- [Yerel kaynak envanteri](../../../../datasheet/datasets/ac_induction/kaist_variable_speed_part3_j8d8pfkvj2_v7/DATASET_README_TR.md)



### 36. CWRU official complete linked MAT files

- Kimlik: `cwru:official`; katalog sürümü: `commit/source metadata kontrolü gerekli`.

- Yerel anlık durum: 161/161 son dosya; 0.688 GB; yarım 0.000 GB. Bu sayım bütünlük kanıtı değil.

- Öncelik/rol: **P3** — Rulman literatür/regresyon benchmarkı.

- Açılacak kapı: Yüksek frekans, yapay kusur ve ortak düzenek; düşük bant/ürün başarısı iddiası ayrı. Kullanım kanıtı tamamlanmalı.

- [Yerel kaynak envanteri](../../../../datasheet/datasets/bearing_test_rigs/cwru/DATASET_README_TR.md)



### 37. MAFAULDA physical fault experiments

- Kimlik: `mafaulda:official`; katalog sürümü: `commit/source metadata kontrolü gerekli`.

- Yerel anlık durum: 0/1 son dosya; 0.000 GB; yarım 0.000 GB. Bu sayım bütünlük kanıtı değil.

- Öncelik/rol: **P3 / kabul bekliyor** — İçerik incelemesinden sonra ayrı araştırma adayı; indirme ilk teslim için zorunlu değil.

- Açılacak kapı: Kanal/birim/sağlık etiketi/fiziksel motor/bağımsızlık henüz bu plan kapsamında doğrulanmadı. Kaynak adına bakarak eğitim rolü atanmaz.

- [Yerel kaynak envanteri](../../../../datasheet/datasets/dc_rotor_test_rigs/mafaulda/DATASET_README_TR.md)



### 38. CARTIF_FAIR

- Kimlik: `zenodo:4314249`; katalog sürümü: `commit/source metadata kontrolü gerekli`.

- Yerel anlık durum: 2/2 son dosya; 0.483 GB; yarım 0.000 GB. Bu sayım bütünlük kanıtı değil.

- Öncelik/rol: **P1-gated** — DC elektrik ve termal davranış adayı.

- Açılacak kapı: Lisans, fiziksel motor/oturum, ham-işlenmiş zaman eşlemesi ve hızlandırılmış aşınma protokolü doğrulanmadan ürün eğitimine girmez.

- [Yerel kaynak envanteri](../../../../datasheet/datasets/dc_brushed/cartif_dc_wear/DATASET_README_TR.md)



### 39. DUDU_BLDC_original

- Kimlik: `zenodo:15522163`; katalog sürümü: `commit/source metadata kontrolü gerekli`.

- Yerel anlık durum: 1/1 son dosya; 0.294 GB; yarım 0.000 GB. Bu sayım bütünlük kanıtı değil.

- Öncelik/rol: **P3** — Önce DUDU 1.5 ile örtüşme incelemesi.

- Açılacak kapı: Yeni bağımsız deney saymadan köken ve ortak kayıtları eşle.

- [Yerel kaynak envanteri](../../../../datasheet/datasets/bldc/dudu_bldc_original/DATASET_README_TR.md)



### 40. Lenze_MB

- Kimlik: `zenodo:14762423`; katalog sürümü: `commit/source metadata kontrolü gerekli`.

- Yerel anlık durum: 3/4 son dosya; 0.001 GB; yarım 0.603 GB. Bu sayım bütünlük kanıtı değil.

- Öncelik/rol: **P3 / kabul bekliyor** — İçerik incelemesinden sonra ayrı araştırma adayı.

- Açılacak kapı: Kanal/birim/sağlık etiketi/fiziksel motor/bağımsızlık henüz bu plan kapsamında doğrulanmadı. Kaynak adına bakarak eğitim rolü atanmaz.

- [Yerel kaynak envanteri](../../../../datasheet/datasets/pmsm/lenze_motor_bearings/DATASET_README_TR.md)



### 41. Shanghai_motor_faults

- Kimlik: `zenodo:3553755`; katalog sürümü: `commit/source metadata kontrolü gerekli`.

- Yerel anlık durum: 1/1 son dosya; 0.021 GB; yarım 0.000 GB. Bu sayım bütünlük kanıtı değil.

- Öncelik/rol: **P3 / kabul bekliyor** — İçerik incelemesinden sonra ayrı araştırma adayı.

- Açılacak kapı: Kanal/birim/sağlık etiketi/fiziksel motor/bağımsızlık henüz bu plan kapsamında doğrulanmadı. Kaynak adına bakarak eğitim rolü atanmaz.

- [Yerel kaynak envanteri](../../../../datasheet/datasets/ac_induction/shanghai_motor_faults/DATASET_README_TR.md)



### 42. SOON_motor_vibrations

- Kimlik: `zenodo:6473455`; katalog sürümü: `commit/source metadata kontrolü gerekli`.

- Yerel anlık durum: 2/2 son dosya; 0.035 GB; yarım 0.000 GB. Bu sayım bütünlük kanıtı değil.

- Öncelik/rol: **P3 / kabul bekliyor** — İçerik incelemesinden sonra ayrı araştırma adayı.

- Açılacak kapı: Kanal/birim/sağlık etiketi/fiziksel motor/bağımsızlık henüz bu plan kapsamında doğrulanmadı. Kaynak adına bakarak eğitim rolü atanmaz.

- [Yerel kaynak envanteri](../../../../datasheet/datasets/motor_type_unconfirmed/soon_motor_vibrations/DATASET_README_TR.md)



### 43. Startup_currents_four_motors

- Kimlik: `zenodo:17048028`; katalog sürümü: `commit/source metadata kontrolü gerekli`.

- Yerel anlık durum: 1/1 son dosya; 0.011 GB; yarım 0.000 GB. Bu sayım bütünlük kanıtı değil.

- Öncelik/rol: **P3 / kabul bekliyor** — İçerik incelemesinden sonra ayrı araştırma adayı.

- Açılacak kapı: Kanal/birim/sağlık etiketi/fiziksel motor/bağımsızlık henüz bu plan kapsamında doğrulanmadı. Kaynak adına bakarak eğitim rolü atanmaz.

- [Yerel kaynak envanteri](../../../../datasheet/datasets/ac_induction/startup_currents_four_motors/DATASET_README_TR.md)



### 44. IDMT_ISA_ELECTRIC_ENGINE

- Kimlik: `zenodo:7551261`; katalog sürümü: `commit/source metadata kontrolü gerekli`.

- Yerel anlık durum: 0/1 son dosya; 0.000 GB; yarım 0.262 GB. Bu sayım bütünlük kanıtı değil.

- Öncelik/rol: **P3 / kabul bekliyor** — Ses araştırması; mevcut STM32 sensör hattına doğrudan eğitim girdisi değil; indirme ilk teslim için zorunlu değil.

- Açılacak kapı: Kanal/birim/sağlık etiketi/fiziksel motor/bağımsızlık henüz bu plan kapsamında doğrulanmadı. Kaynak adına bakarak eğitim rolü atanmaz.

- [Yerel kaynak envanteri](../../../../datasheet/datasets/bldc/idmt_electric_engine/DATASET_README_TR.md)



### 45. VBL_VA001

- Kimlik: `zenodo:7006575`; katalog sürümü: `commit/source metadata kontrolü gerekli`.

- Yerel anlık durum: 0/1 son dosya; 0.000 GB; yarım 0.366 GB. Bu sayım bütünlük kanıtı değil.

- Öncelik/rol: **P3 / kabul bekliyor** — İçerik incelemesinden sonra ayrı araştırma adayı; indirme ilk teslim için zorunlu değil.

- Açılacak kapı: Kanal/birim/sağlık etiketi/fiziksel motor/bağımsızlık henüz bu plan kapsamında doğrulanmadı. Kaynak adına bakarak eğitim rolü atanmaz.

- [Yerel kaynak envanteri](../../../../datasheet/datasets/rotor_test_rigs/vbl_va001/DATASET_README_TR.md)



## Kaynak başına ilk inceleme fişi

Her kaynak için 16 şablonu doldur: alınan sürüm → kaynak kanıtı → arşiv üye listesi → bir normal/bir diğer durum küçük örneği → birim/zaman/etiket → eşdeğer kopya → bağımsızlık → kullanım kararı. Tek normal/arıza örneği performans ölçümü değil, adapter keşfidir. Kaynak geçmezse diğerleriyle devam edilir; sırf indirilmiş diye modele katılmaz.

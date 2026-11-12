"""Human-readable labels and model-output audit, without changing the model."""
import argparse,csv,gzip,json,statistics
from collections import Counter,defaultdict
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from Backend.shared.anomaly import grade
NAMES={'normal':'Normal referans','normal_noise':'Küçük ölçüm oynaklığı','reduction':'Soğuma/azalan değişkenlik',
       'mild':'Küçük sapma','moderate':'Orta sapma','strong':'Büyük sapma','transient':'Tek pencere sapması',
       'paired':'İki sensör birlikte','missing':'Sensör verisi eksik','unsupported_pwm':'Referans dışı PWM'}
GRADES={'low':'Düşük','moderate':'Orta','high':'Yüksek','very_high':'Çok yüksek','extreme':'Çok güçlü','unavailable':'Değerlendirilemez'}
SEVERITY={'normal':'Normal','mild':'Küçük sapma','moderate':'Orta sapma','strong':'Büyük sapma','transient':'Kısa süreli sapma','unassessable':'Değerlendirilemez'}

def main():
 p=argparse.ArgumentParser();p.add_argument('directory',type=Path);a=p.parse_args();directory=a.directory
 report=json.loads((directory/'report.json').read_text())
 metrics=defaultdict(Counter);scores=defaultdict(list);count=0
 feature_names=['vibration_x_std','vibration_y_std','vibration_z_std','current_mean','current_std','voltage_mean','rpm_mean','rpm_std','ambient_temperature','temperature_above_ambient','motor_temperature']
 fields=['id','sensor','senaryo','PWM','beklenen_sapma','beklenen_buyukluk','model_sensor_puani','model_sensor_derecesi','model_genel_puani','hedef_sensorde_teyitli_alarm','herhangi_alarm','ilk_alarm_saniye','alarm_sensorleri','sinir_asimlari','model_sonuc_sinifi','enjeksiyonlar','kanit','pencere_puanlari']+['girdi_'+f for f in feature_names]+['kontrol_'+f for f in feature_names]
 with gzip.open(directory/'inputs.jsonl.gz','rt',encoding='utf-8') as source,gzip.open(directory/'outputs.jsonl.gz','rt',encoding='utf-8') as outputs,(directory/'senaryolar.csv').open('w',encoding='utf-8-sig',newline='') as out:
  writer=csv.DictWriter(out,fieldnames=fields);writer.writeheader()
  for input_line,output_line in zip(source,outputs,strict=True):
   case=json.loads(input_line);r=json.loads(output_line);assert case['id']==r['id']
   sensor=r['sensor'];m=metrics[sensor];m['total']+=1
   expected=case['expected_anomaly'];confirmed=r['target_confirmed']
   if expected is False:
    m['controls']+=1;m['false_alarms']+=bool(r['any_alarm'])
   elif case['expected_persistent_alarm'] is True:
    m['persistent_shifts']+=1;m['target_detected']+=confirmed;m['target_unconfirmed']+=not confirmed
   elif expected is None:
    m['unknown_cases']+=1;m['correct_abstentions']+=r['outcome']=='correct_abstention'
   else:
    m['mild_or_transient']+=1;m['mild_or_transient_confirmed']+=confirmed
   if r['target_peak_score'] is not None:scores[sensor+'/'+r['family']].append(r['target_peak_score'])
   evidence=[e for e in r['peak_evidence'] if e.get('sensor')==sensor]
   row={'id':r['id'],'sensor':sensor,'senaryo':NAMES[r['family']], 'PWM':r['pwm'],
        'beklenen_sapma':'Değerlendirilemez' if expected is None else 'Sapma enjekte edildi' if expected else 'Normal kontrol',
        'beklenen_buyukluk':SEVERITY[r['expected_severity']], 'model_sensor_puani':r['target_peak_score'],
        'model_sensor_derecesi':GRADES[grade(r['target_peak_score'])], 'model_genel_puani':r['overall_peak_score'],
        'hedef_sensorde_teyitli_alarm':confirmed,'herhangi_alarm':r['any_alarm'],'ilk_alarm_saniye':r['first_alarm_seconds'],
        'alarm_sensorleri':','.join(r['alarm_sensors']),'sinir_asimlari':'; '.join(r['limit_violations']),
        'model_sonuc_sinifi':r['outcome'],'enjeksiyonlar':json.dumps(case['shifts'],ensure_ascii=False),
        'kanit':json.dumps(evidence[:3],ensure_ascii=False),'pencere_puanlari':json.dumps(r['target_score_trajectory'])}
   for prefix,which in [('girdi_','intervention'),('kontrol_','control')]:
    row.update({prefix+f:case[which]['features'].get(f) for f in feature_names})
   writer.writerow(row);count+=1
 assert count==50000
 analysis={'scenarios':count,'per_sensor':dict(metrics),'model_tuned_after_audit':False,'real_fault_accuracy':None,
           'degree_note':'Expected magnitude bands and model score grades have different definitions; neither is a physical damage probability.'}
 (directory/'analysis.json').write_text(json.dumps(analysis,ensure_ascii=False,indent=2)+'\n')
 lines=['# Motor-1: 50.000 etiketli sentetik senaryo — 2 Kasım 2026','',
 '**Bu çalışma bir gözlem/denetim çalışmasıdır; model sonuçlara göre yeniden ayarlanmadı.**',
 'Etiketler model çıktısından önce sabitlendi. Motor, UART, üretim veritabanları ve aktif model eşlemesi değiştirilmedi.','',
 '## Sensör sonuçları','',
 '| Sensör | Normal kontrollerde alarm | Kalıcı orta/büyük/çift sapmada hedef tespit | Değerlendirilemezde doğru çekimserlik | Küçük/kısa sapmada teyit |',
 '|---|---:|---:|---:|---:|']
 for sensor,m in metrics.items():
  lines.append(f"| {sensor} | {m['false_alarms']}/{m['controls']} | {m['target_detected']}/{m['persistent_shifts']} | {m['correct_abstentions']}/{m['unknown_cases']} | {m['mild_or_transient_confirmed']}/{m['mild_or_transient']} |")
 lines+=['','Her sensör için 10.000 senaryo: on ailenin her birinde 1.000 örnek. Toplam 15.000 normal kontrol, 15.000 kalıcı orta/büyük/çift sapma, 10.000 küçük/kısa sapma ve 10.000 veri/referans yetersizliği durumu.',
         'Küçük sapmanın kaçırılması veya tek pencerenin teyit edilmemesi otomatik olarak arıza kaçırma sayılmaz; bu sınır durumlarının model davranışı ayrıca gösterilir.',
         '', '## Modelin hedef sensöre verdiği medyan puanlar','',
         '| Sensör | Küçük sapma | Orta sapma | Büyük sapma |','|---|---:|---:|---:|']
 for sensor in metrics:
  values=[statistics.median(scores[sensor+'/'+f]) for f in ('mild','moderate','strong')]
  lines.append('| '+sensor+' | '+' | '.join(f'{v:.2f}' for v in values)+' |')
 lines+=['','## Etiketler ve dereceler','',
 'Normal etiketleri, bu motorun kayıtlı referans merkezine yakın ölçüm oynaklıkları ve daha az titreşim/soğuma gibi kontrollerdir. Sapma etiketleri bilerek enjekte edilen değişimleri belirtir; fiziksel arıza tanısı değildir.',
 'Beklenen küçük/orta/büyük derece, enjekte edilen fiziksel özellik değişiminin büyüklük sınıfıdır. Modelin Düşük/Orta/Yüksek/Çok yüksek/Çok güçlü derecesi ise 0–100 sapma ölçeğidir. Bu iki sınıf aynı şey değildir; doğrudan derece eşleşme yüzdesi veya hasar olasılığı çıkarılmadı.',
 '', '| Sensör özelliği | Küçük | Orta | Büyük |','|---|---|---|---|',
 '| ADXL std artışı | 0,5–2 raw-count | 3–8 | 10–40 |',
 '| Akım artışı | 0,004–0,012 A | 0,025–0,08 A | 0,1–0,35 A |',
 '| Motor–ortam sıcaklık farkı artışı | 2–5°C | 7–15°C | 18–40°C |',
 '| Ortam sıcaklığı artışı | 2–5°C | 7–15°C | 18–30°C |',
 '| Devir değişimi | 1–4 RPM | 6–15 RPM | 20–50 RPM |',
 '', 'RPM azalışı sıfırda sınırlandı; durmuş motorda yalnız artış kullanıldı. BME senaryolarının bir bölümünde motor sıcaklığı sabit tutuldu, bir bölümünde ortam ve motor birlikte ısındı. Bu değerler üretici güvenlik sınırı değildir.',
 '', '## Dosyalar','',
 '- `senaryolar.csv`: 50.000 satırın her birinde beklenen etiket, büyüklük, sensör girdileri/kontrol değerleri, gerçek model puanı ve derecesi, alarm kararı, sensörler ve kanıtlar. LibreOffice ile açılabilir.',
 '- `inputs.jsonl.gz`: model çalışmadan önce dondurulmuş tam girdiler ve etiketler.',
 '- `outputs.jsonl.gz`: bütün model kanıtları, sensör puanları ve pencere dizileri.',
 '- `manifest.json`, `report.json`, `analysis.json`: tohum, model/kod/girdi hashleri, toplamlar ve dağılımlar.',
 '', '## Sınırlar','',
 '50.000 bağımsız fiziksel deney değildir. Sonlu kayıtlı referans merkezleri üzerine kontrollü değişiklikler eklendi; gerçek arıza doğruluğu ölçülmedi. Çoğu aile özellik katmanını dener; eksik kanal aileleri de özellik kaldırma yoluyla temsil edilir. Ham UART dalga biçimleri, firmware, frekans spektrumu ve gerçek sensör kopmasının bütün biçimleri bu çalışmada test edilmedi.',
 'Her senaryo 4 kontrol penceresi, 1 veya 3 müdahale penceresi ve 2 dönüş penceresi içerir. Kalıcı sapma yalnız 15 saniye izlenir. Daha uzun sürede oluşabilecek tespit veya gecikme bu sonuçlara dahil değildir.',
 'Referans bulunmayan PWM 1–39 ve eksik hedef sensör durumları zorla normal/anomali diye işaretlenmez: değerlendirilemez. Küçük sapmalar sınır durumlarıdır; beklenen etiketin klinik/fiziksel kesinliği yoktur.',
 'Yeni etiketli gerçek motor deneyleri olmadan bu rapordan üretim güvenliği veya %100 doğruluk sonucu çıkarılamaz.']
 (directory/'README.md').write_text('\n'.join(lines)+'\n')
 print(json.dumps(analysis,ensure_ascii=False,indent=2))
if __name__=='__main__':main()

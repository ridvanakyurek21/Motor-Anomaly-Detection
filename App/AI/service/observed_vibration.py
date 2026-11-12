"""Positive-only amplitude evidence from incomplete ADXL windows.
No interpolation, FFT, missing-sample imputation or claim of normality.
Frozen conservative coverage gates must pass before comparison with reference.
"""
import math
import statistics


def extract(samples,start,end):
    rows=[]
    for row in samples:
        if row['sensor']!=1:continue
        if row['status']!=0 or row['flags']&6:continue
        values=row.get('values')
        if not isinstance(values,dict):continue
        if not all(type(values.get(a+'_raw')) in (int,float) and math.isfinite(values[a+'_raw']) for a in 'xyz'):continue
        rows.append(row)
    rows.sort(key=lambda r:r['timestamp_us'])
    if len(rows)<100:return None
    if len({r['sequence'] for r in rows})!=len(rows):return None
    stamps=[r['timestamp_us'] for r in rows]
    if any(b<=a or b-a>500000 for a,b in zip(stamps,stamps[1:])):return None
    if stamps[0]-start>500000 or end-stamps[-1]>500000:return None
    bins=len({(stamp-start)//500000 for stamp in stamps})
    if bins<8:return None
    return {'features':{f'vibration_{a}_std':statistics.pstdev(r['values'][a+'_raw'] for r in rows) for a in 'xyz'},
            'sample_count':len(rows),'time_bins':bins,'span_us':stamps[-1]-stamps[0],
            'quality':'incomplete_positive_evidence_only','normality_assessed':False}


def merge(model,row,result):
    from .engine import residuals
    observed=row.get('observed_vibration')
    if not observed:return result
    evidence=residuals(model,{**row,'features':observed['features']})
    if not evidence:return result
    result['observed_vibration']={k:v for k,v in observed.items() if k!='features'}
    items=[]
    for feature,item in evidence.items():
        if not feature.startswith('vibration_'):continue
        z=max(0.,item['value']-item['expected'])/item['scale']/model.get('feature_scale_factors',{}).get(feature,1.)
        score=100*z/(z+model['calibration_scale'])
        items.append(dict(item,feature=feature,z=z,score=round(score,2),
            method='observed_amplitude_incomplete',quality='incomplete',
            description_tr='Eksik kayıtta geçerli örneklerde güçlü titreşim gözlendi; tam titreşim analizi yapılamadı.'))
    # No low score is exposed as normal. This conservative branch only reports
    # extreme positive evidence; default temporal/limit logic remains separate.
    strong=[i for i in items if i['score']>=90]
    if not strong:return result
    score=max(i['score'] for i in strong)
    result['anomaly_score']=max(result.get('anomaly_score') or 0,score)
    result.setdefault('sensor_scores',{})['ADXL345']=score
    result['review_required']=True
    if result.get('status')!='limit_exceeded':result['status']='review'
    result['explanations']=sorted(strong,key=lambda i:i['score'],reverse=True)+result.get('explanations',[])
    result['observed_vibration']['positive_evidence']=True
    return result

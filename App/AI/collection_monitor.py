"""Offline CLI for exported collection-training models, never motor control."""
import argparse
import json
from pathlib import Path
import numpy as np
from App.AI.tools.train_collection import OUT, FEATURE_NAMES, both, cachepath


def load(path):
    m=json.loads(Path(path).read_text())
    if m.get('schema')!='collection-vibration-v1' or m.get('features')!=FEATURE_NAMES:
        raise ValueError('Unsupported model/features')
    if m['band'] not in ('full','low100') or not 0<=m['threshold']<=1:raise ValueError('Invalid model profile')
    if not m['trees'] or not m['columns'] or any(not isinstance(i,int) or not 0<=i<len(FEATURE_NAMES) for i in m['columns']):
        raise ValueError('Invalid model columns')
    for t in m['trees']:
        n=len(t['left'])
        if not n or any(len(t[k])!=n for k in ('right','feature','threshold','positive')):raise ValueError('Invalid tree dimensions')
        for i,(a,b,f,cut,prob) in enumerate(zip(t['left'],t['right'],t['feature'],t['threshold'],t['positive'])):
            if not np.isfinite(cut) or not np.isfinite(prob) or not 0<=prob<=1:raise ValueError('Invalid tree value')
            if a==-1 and b==-1:continue
            if not i<a<n or not i<b<n or not 0<=f<len(m['columns']):raise ValueError('Invalid or cyclic tree')
    return m


def window_scores(model,x):
    x=np.asarray(x,dtype=float)
    if x.ndim!=2 or x.shape[1]!=len(FEATURE_NAMES) or not len(x) or not np.isfinite(x).all():
        raise ValueError('Invalid features, cannot infer health')
    x=x[:,model['columns']];out=np.zeros(len(x))
    for t in model['trees']:
        left=np.asarray(t['left']);right=np.asarray(t['right']);feature=np.asarray(t['feature']);cut=np.asarray(t['threshold']);positive=np.asarray(t['positive'])
        node=np.zeros(len(x),dtype=int)
        for _ in range(len(left)):
            active=np.flatnonzero(left[node]!=-1)
            if not len(active):break
            n=node[active];node[active]=np.where(x[active,feature[n]]<=cut[n],left[n],right[n])
        else:raise ValueError('Tree did not terminate')
        out+=positive[node]
    return out/len(model['trees'])


def predict(model,x):
    s=float(np.median(window_scores(model,x)))
    return dict(score=s,display_score_0_100=100*s,threshold=model['threshold'],alert=bool(s>=model['threshold']),
        score_is_failure_probability=False,deployment_approved=False,
        interpretation='Research fault-pattern vote; a negative result is not proof of motor health',windows=len(x))


def main():
    ap=argparse.ArgumentParser();ap.add_argument('command',choices=['status','replay','predict-csv'])
    ap.add_argument('--model',default='pooled_low100');ap.add_argument('--record');ap.add_argument('--csv');ap.add_argument('--fs',type=int)
    ap.add_argument('--columns',default='0,1,2');ap.add_argument('--skiprows',type=int,default=1)
    a=ap.parse_args()
    if a.command=='status':
        r=json.loads((OUT/'results.json').read_text());s=json.loads((OUT/'training_summary.json').read_text())
        print(json.dumps(dict(summary=s,held_domain_metrics={b:r[b]['domain_metrics'] for b in r},
                             deployment_approved=False,warning='Not field-approved. Source-condition tests do not establish unseen-motor accuracy.'),indent=2));return
    m=load(OUT/'models'/(a.model+'.json'))
    if a.command=='replay':
        jobs=json.loads((OUT/'protocol.json').read_text())['jobs'];j=next((j for j in jobs if j['id']==a.record),None)
        if j is None:raise ValueError('Unknown record')
        with np.load(cachepath(j),allow_pickle=False) as c:x=c[m['band']]
        print(json.dumps(dict(predict(m,x),record=a.record,seen_in_training=a.record in m['training_ids']),indent=2));return
    if not a.csv or not a.fs:raise ValueError('CSV and sample rate required')
    columns=[int(c) for c in a.columns.split(',')]
    if not columns or any(c<0 for c in columns):raise ValueError('Invalid axis indices')
    x=np.loadtxt(a.csv,delimiter=',',skiprows=a.skiprows,usecols=columns,ndmin=2)
    size=2*a.fs
    if a.fs<100 or len(x)<size:raise ValueError('Insufficient sampling/data')
    if m['band']=='full' and a.fs==100:raise ValueError('Full-band research model cannot be applied to 100Hz data')
    rows=[]
    for start in range(0,len(x)-size+1,size):
        if a.fs==100:
            from scipy.signal import butter,sosfiltfilt
            from App.AI.tools.train_collection import features
            low=sosfiltfilt(butter(6,35,fs=100,output='sos'),x[start:start+size],axis=0)[10:-10]
            rows.append(features(low,100))
        else:
            full,low=both(x[start:start+size],a.fs);rows.append(full if m['band']=='full' else low)
    print(json.dumps(dict(predict(m,rows),input_profile_verified=False,
        warning='Offline candidate only. CSV must contain uniformly sampled vibration axes; RPM, current and temperature are not acceleration axes.'),indent=2))


if __name__=='__main__':
    try:main()
    except (ValueError,OSError,KeyError) as e:raise SystemExit('Cannot evaluate: '+str(e))

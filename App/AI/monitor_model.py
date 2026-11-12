"""Portable research monitor: grouped-trained fault head + independent novelty head.
JSON only; no pickles, external APIs, device control, or online self-training.
"""
import hashlib,json
from pathlib import Path
import numpy as np
from scipy.special import expit,logsumexp
from App.AI.offline_knn import vector as validate_row

SCHEMA='motor-monitor-release-candidate-v1'
MODES=('legacy','energy','shape','energy_context')
KINDS=('knn3','knn5','svm','logistic','trees')
WIDE_MODES=('wide_legacy','wide_energy','wide_shape')
PERSONAL_MODES=('personal_legacy','personal_energy','personal_shape')

def vector(row,mode):
    if mode in PERSONAL_MODES:
        ref=row.get('reference')
        if not isinstance(ref,dict) or ref.get('label')!=0 or ref.get('load')!=38:raise ValueError('Approved healthy reference at anchor condition required')
        if ref.get('rpm')!=row.get('rpm') or ref.get('group')!=row.get('group'):raise ValueError('Reference profile/group mismatch')
        if ref.get('record_id')==row.get('record_id'):raise ValueError('Reference cannot evaluate itself')
        wide_mode=mode.replace('personal_','wide_')
        value=vector(row,wide_mode);baseline=vector(ref,wide_mode)
        value[:-2]-=baseline[:-2]
        return value
    wide=mode in WIDE_MODES
    if wide:
        x=np.asarray(row.get('low'),dtype=float)
        if x.ndim!=2 or x.shape[1]!=18 or not len(x) or not np.isfinite(x).all():raise ValueError('Invalid low-band features')
        if row.get('load')not in (19,38,64,128) or row.get('rpm')not in (500,1000,1500):raise ValueError('Unsupported operating condition')
        mode=mode.removeprefix('wide_')
    else:validate_row(row)
    if mode not in MODES and mode!='full_energy':raise ValueError('Unknown representation')
    band='full' if mode=='full_energy' else 'low';x=np.asarray(row[band],dtype=float)
    expected=30 if band=='full' else 18
    if x.ndim!=2 or x.shape[1]!=expected or not len(x) or not np.isfinite(x).all():raise ValueError('Invalid feature matrix')
    energy=logsumexp(x[:,9:].reshape(len(x),-1,3),axis=2)
    rms=.5*logsumexp(2*x[:,:3],axis=1)
    if mode=='legacy':a=np.column_stack([rms,x[:,3:6].max(axis=1),x[:,6:9].mean(axis=1),energy])
    elif mode=='shape':a=np.column_stack([rms,energy-logsumexp(energy,axis=1)[:,None]])
    else:a=np.column_stack([rms,energy])
    v=np.r_[np.median(a,axis=0),np.quantile(a,.75,axis=0)-np.quantile(a,.25,axis=0),row['load']/128.]
    if mode=='energy_context':
        c=row.get('context')
        if not isinstance(c,dict):raise ValueError('Measured context is required')
        if 'record_id' in c and c['record_id']!=row['record_id']:raise ValueError('Context identity mismatch')
        if 'source_sha256' in c and c['source_sha256']!=row['source_sha256']:raise ValueError('Context provenance mismatch')
        v=np.r_[v,[v for k in ('rpm','current_a','bus_voltage_v') for v in (c[k]['median'],c[k]['p95']-c[k]['p05'])]]
    if wide:v=np.r_[v,row['rpm']/1500.]
    if not np.isfinite(v).all():raise ValueError('Nonfinite record vector')
    return v


def fit_head(rows,candidate):
    from sklearn.preprocessing import RobustScaler,StandardScaler
    from sklearn.neighbors import KNeighborsClassifier
    from sklearn.svm import SVC
    from sklearn.linear_model import LogisticRegression
    from sklearn.ensemble import ExtraTreesClassifier
    mode,kind=candidate;X=np.asarray([vector(r,mode)for r in rows]);y=np.asarray([r['label']for r in rows])
    if set(y)!={0,1} or len({r['record_id']for r in rows})!=len(rows):raise ValueError('Unique records and both classes required')
    scaler=(StandardScaler()if kind=='svm'else RobustScaler()).fit(X);Z=scaler.transform(X)
    center=scaler.mean_ if kind=='svm'else scaler.center_
    if kind.startswith('knn'):est=KNeighborsClassifier(n_neighbors=int(kind[-1]),weights='distance').fit(Z,y)
    elif kind=='svm':est=SVC(C=10,gamma='scale',class_weight='balanced').fit(Z,y)
    elif kind=='logistic':est=LogisticRegression(C=1,class_weight='balanced',max_iter=2000).fit(Z,y)
    elif kind=='trees':est=ExtraTreesClassifier(n_estimators=128,max_depth=6,min_samples_leaf=2,class_weight='balanced',random_state=42,n_jobs=2).fit(Z,y)
    else:raise ValueError('Unknown model family')
    h=dict(mode=mode,kind=kind,center=center.tolist(),scale=scaler.scale_.tolist(),training_ids=[r['record_id']for r in rows])
    if kind.startswith('knn'):h.update(X=Z.tolist(),y=y.tolist(),k=int(kind[-1]))
    elif kind=='svm':h.update(support=est.support_vectors_.tolist(),dual=est.dual_coef_[0].tolist(),intercept=float(est.intercept_[0]),gamma=float(est._gamma))
    elif kind=='logistic':h.update(coef=est.coef_[0].tolist(),intercept=float(est.intercept_[0]))
    else:
        h['trees']=[dict(left=t.tree_.children_left.tolist(),right=t.tree_.children_right.tolist(),feature=t.tree_.feature.tolist(),threshold=t.tree_.threshold.tolist(),positive=(t.tree_.value[:,0,1]/t.tree_.value[:,0,:].sum(axis=1)).tolist())for t in est.estimators_]
    return h,est,scaler


def scores(head,rows):
    Z=(np.asarray([vector(r,head['mode'])for r in rows])-head['center'])/head['scale'];kind=head['kind']
    if kind.startswith('knn'):
        d=np.linalg.norm(Z[:,None,:]-np.asarray(head['X'])[None,:,:],axis=2)
        idx=np.argsort(d,axis=1,kind='stable')[:,:head['k']];ds=np.take_along_axis(d,idx,axis=1)
        zero=ds==0;w=1/np.maximum(ds,np.finfo(float).tiny);w[zero.any(axis=1)]=zero[zero.any(axis=1)]
        return (w*np.asarray(head['y'])[idx]).sum(axis=1)/w.sum(axis=1)
    if kind=='svm':
        d=((Z[:,None,:]-np.asarray(head['support'])[None,:,:])**2).sum(axis=2)
        return np.exp(-head['gamma']*d)@np.asarray(head['dual'])+head['intercept']
    if kind=='logistic':return Z@np.asarray(head['coef'])+head['intercept']
    predictions=[]
    for z in Z:
        values=[]
        for t in head['trees']:
            node=0
            while t['left'][node]!=-1:node=t['left'][node] if z[t['feature'][node]]<=t['threshold'][node]else t['right'][node]
            values.append(t['positive'][node])
        predictions.append(np.mean(values))
    return np.asarray(predictions)


def fit_novelty(rows,mode='energy'):
    from sklearn.preprocessing import RobustScaler
    healthy=[r for r in rows if r['label']==0]
    if len(healthy)<2:raise ValueError('At least two healthy reference records needed')
    X=np.asarray([vector(r,mode)for r in healthy]);scaler=RobustScaler().fit(X)
    # Avoid exploding distances when the few healthy references have a constant feature.
    scale=np.maximum(scaler.scale_,.05)
    return dict(mode=mode,center=scaler.center_.tolist(),scale=scale.tolist(),X=((X-scaler.center_)/scale).tolist(),ids=[r['record_id']for r in healthy])


def novelty_scores(head,rows):
    Z=(np.asarray([vector(r,head['mode'])for r in rows])-head['center'])/head['scale']
    return np.linalg.norm(Z[:,None,:]-np.asarray(head['X'])[None,:,:],axis=2).min(axis=1)/np.sqrt(Z.shape[1])


def display_index(raw,threshold,width):
    if not all(np.isfinite(x)for x in (raw,threshold,width)) or width<=0:raise ValueError('Invalid score transform')
    return float(100*expit((raw-threshold)/width))


def validate(model):
    if model.get('schema')!=SCHEMA or model.get('deployment_approved') is not False:raise ValueError('Unsupported release contract')
    h=model['fault_head'];mode=h['mode'];kind=h['kind']
    dimensions=dict(legacy=13,energy=9,shape=9,energy_context=15,full_energy=17,wide_legacy=14,wide_energy=10,wide_shape=10,personal_legacy=14,personal_energy=10,personal_shape=10)
    if mode not in MODES+WIDE_MODES+PERSONAL_MODES or kind not in KINDS:raise ValueError('Unsupported deployed head')
    def finite(a,shape):
        x=np.asarray(a,dtype=float)
        if x.shape!=shape or not np.isfinite(x).all():raise ValueError('Invalid model array')
        return x
    nd=10 if model['novelty_head']['mode']in('wide_energy','personal_energy') else 9
    if model['novelty_head']['mode']not in ('energy','wide_energy','personal_energy'):raise ValueError('Unsupported novelty representation')
    for head,d in ((h,dimensions[mode]),(model['novelty_head'],nd)):
        finite(head['center'],(d,));s=finite(head['scale'],(d,))
        if np.any(s<=0):raise ValueError('Invalid scale')
        if not np.isfinite(head['threshold']) or not np.isfinite(head['width']) or head['width']<=0:raise ValueError('Invalid calibration')
    if kind.startswith('knn'):
        X=np.asarray(h['X']);finite(X,(len(X),dimensions[mode]));y=finite(h['y'],(len(X),))
        if set(y)!={0,1} or type(h['k'])is not int or not 1<=h['k']<=len(X):raise ValueError('Invalid neighbors')
    elif kind=='svm':
        sv=np.asarray(h['support']);finite(sv,(len(sv),dimensions[mode]));finite(h['dual'],(len(sv),))
        if not np.isfinite(h['gamma'])or h['gamma']<=0 or not np.isfinite(h['intercept']):raise ValueError('Invalid SVM')
    elif kind=='logistic':finite(h['coef'],(dimensions[mode],));finite([h['intercept']],(1,))
    else:
        if not h['trees']:raise ValueError('Empty forest')
        for t in h['trees']:
            n=len(t['left'])
            for k in ('left','right','feature','threshold','positive'):finite(t[k],(n,))
            for i,(l,r)in enumerate(zip(t['left'],t['right'])):
                if l==-1 and r==-1:continue
                if type(l)is not int or type(r)is not int or not i<l<n or not i<r<n or not 0<=t['feature'][i]<dimensions[mode]:raise ValueError('Invalid/cyclic tree')
            if any(not 0<=p<=1 for p in t['positive']):raise ValueError('Invalid tree votes')
    nh=model['novelty_head'];X=np.asarray(nh['X']);finite(X,(len(X),nd))
    if len(X)<2 or len(nh['ids'])!=len(X):raise ValueError('Invalid healthy references')


def predict(model,row,display_threshold=50.):
    validate(model)
    if not isinstance(display_threshold,(int,float))or not np.isfinite(display_threshold)or not 0<=display_threshold<=100:raise ValueError('Display threshold must be 0..100')
    profile=model.get('profile',{})
    allowed_rpm=profile.get('rpm_setpoints',[profile['rpm_setpoint']] if 'rpm_setpoint' in profile else None)
    if allowed_rpm is not None and row.get('rpm',1000)not in allowed_rpm:raise ValueError('Model RPM profile mismatch')
    if 'brake_settings'in profile and row.get('load')not in profile['brake_settings']:raise ValueError('Model load profile mismatch')
    f=model['fault_head'];n=model['novelty_head'];raw=float(scores(f,[row])[0]);nr=float(novelty_scores(n,[row])[0])
    fault=display_index(raw,f['threshold'],f['width']);novel=display_index(nr,n['threshold'],n['width'])
    fault_flag=raw>=f['threshold'];novel_flag=nr>n['threshold']
    z=(vector(row,n['mode'])-n['center'])/n['scale'];refs=np.asarray(n['X']);nearest=int(np.argmin(np.linalg.norm(refs-z,axis=1)));delta=np.abs(z-refs[nearest])
    names=['median_log_rms','median_log_power_1_10','median_log_power_10_20','median_log_power_20_35','iqr_log_rms','iqr_log_power_1_10','iqr_log_power_10_20','iqr_log_power_20_35','brake_setting']
    if n['mode']in('wide_energy','personal_energy'):names.append('speed_setpoint')
    evidence=[dict(feature=names[i],sensor='operating_condition'if i>=8 else 'vibration',scaled_reference_difference=float(delta[i]))for i in np.argsort(-delta)[:4]]
    decision='fault_pattern_detected'if fault_flag else 'novel_deviation_review'if novel_flag else 'reference_compatible'
    return dict(record_id=row.get('record_id'),decision=decision,fault_index=fault,novelty_index=novel,
        inspection_index=max(fault,novel),score_is_probability=False,fault_alert=bool(fault_flag),novelty_alert=bool(novel_flag),
        display_threshold=display_threshold,visible=bool(max(fault,novel)>=display_threshold),
        evidence=evidence,evidence_scope='Nearest healthy energy-reference difference, not causal model attribution',
        fault_raw=raw,novelty_raw=nr,reference_record=n['ids'][nearest],personal_reference_record=row.get('reference',{}).get('record_id'),
        measured_context_used=f['mode']=='energy_context',unavailable_sensors=['temperature'],
        status='OFFLINE_RESEARCH_ONLY',deployment_approved=False)


def save(model,path):
    validate(model);b=json.dumps(model,sort_keys=True,allow_nan=False).encode()
    Path(path).write_text(json.dumps(dict(sha256=hashlib.sha256(b).hexdigest(),model=model),indent=2,allow_nan=False))


def load(path):
    e=json.loads(Path(path).read_text());b=json.dumps(e['model'],sort_keys=True,allow_nan=False).encode()
    if hashlib.sha256(b).hexdigest()!=e['sha256']:raise ValueError('Model checksum mismatch')
    validate(e['model']);return e['model']

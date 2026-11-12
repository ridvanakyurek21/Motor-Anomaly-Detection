"""Frozen development search, matched counterfactual tests and no live deployment."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import copy,json,hashlib
from collections import defaultdict
from App.AI.service.build import ROOT,read_session,dump
from App.AI.service.engine import evaluate_features,quantile
from App.AI.service.simulation import KINDS,episode
from App.AI.service.decision import AlarmDecision
from App.AI.service.temporal_change import FLOORS


def prepare(model,background,seed,repeats):
    cases=[]
    for kind in KINDS[1:]:
        for severity in ('small','medium','large'):
            for n in range(repeats):
                number=seed+n+1000*KINDS.index(kind)+100*('small','medium','large').index(severity)
                pair={}
                for label,k in [('perturbed',kind),('control','nominal')]:
                    rows=episode(background,k,severity,number)
                    pair[label]=[dict(evaluate_features(model,r),temporal_features=r['features'],
                                      start_us=r['start_us'],end_us=r['end_us']) for r in rows]
                cases.append(dict(kind=kind,severity=severity,seed=number,**pair))
    return cases


def run(rows,policy):
    decision=AlarmDecision();alarms=[]
    for raw in rows:
        r=copy.deepcopy(raw)
        if policy:r['temporal_policy']=policy
        else:r.pop('temporal_policy',None)
        output=decision.apply(r)
        alarms.append(output['alarm_state'] in ('alarm','limit'))
    return dict(alarm=any(alarms[2:]),pre_alarm=any(alarms[:2]),
                latency_s=next(((i-1)*5 for i in range(2,len(alarms)) if alarms[i]),None))


def summary(cases,policy,details=False):
    groups=defaultdict(list);results=[]
    for c in cases:
        a=run(c['perturbed'],policy);b=run(c['control'],policy)
        groups[c['kind']+':'+c['severity']].append((a,b))
        if details:results.append(dict(kind=c['kind'],severity=c['severity'],seed=c['seed'],perturbed=a,control=b))
    out={}
    for key,pairs in groups.items():
        n=len(pairs);det=sum(a['alarm'] for a,b in pairs);clean=sum(not b['alarm'] for a,b in pairs)
        attributable=sum(a['alarm'] and not b['alarm'] and not a['pre_alarm'] for a,b in pairs)
        out[key]=dict(episodes=n,detected=det,control_clear=clean,matched_detected_without_control_alarm=attributable,
                      detection_percent=100*det/n,control_acceptance_percent=100*clean/n,
                      matched_detection_percent=100*attributable/n,
                      latencies_s=[a['latency_s'] for a,b in pairs if a['latency_s'] is not None])
    return out,results


def main():
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument('--version',default='motor-1-v5-temporal')
    parser.add_argument('--evaluation-seed',type=int,default=81029301)
    parser.add_argument('--robust',action='store_true')
    args=parser.parse_args()
    if Path(args.version).name!=args.version:raise ValueError('Version name required')
    output=ROOT/'App/AI/work'/args.version
    if output.exists():raise ValueError('Immutable candidate already exists')
    model=json.loads((ROOT/'App/AI/work/motor-1-v4-simulation-calibrated/model.json').read_text())
    _,cal,_,_=read_session('motor-reference-20261028T191728-798436Z')
    contract,test,_,_=read_session('motor-reference-20261028T193305-982308Z')
    assert model['contract']==contract
    # Estimate scales using successive real training windows only, no validation.
    by=defaultdict(list)
    for row in model['reference']:by[row['session']].append(row)
    differences=defaultdict(list)
    for rows in by.values():
        rows.sort(key=lambda r:int(r['id'].rsplit(':',1)[1]))
        for a,b in zip(rows,rows[1:]):
            if (a['state'],a['pwm'])!=(b['state'],b['pwm']) or a['state'] not in ('steady','stopped'):continue
            if int(b['id'].rsplit(':',1)[1])-int(a['id'].rsplit(':',1)[1])!=1:continue
            for key in FLOORS:differences[key].append(abs(a['features'][key]-b['features'][key]))
    scales={k:max(floor,quantile(differences[k],.9)) for k,floor in FLOORS.items()}
    development=prepare(model,cal,20261029,12)
    candidates=[]
    for fast in (.35,.6):
        for slow in (.02,.08):
            for change_scale in (1.5,2.5,4.):
                policy=dict(fast_alpha=fast,slow_alpha=slow,change_scale=change_scale,warmup_windows=3,scales=scales)
                if args.robust:policy.update(median_windows=3,require_change_persistence=True)
                s,_=summary(development,policy)
                worst=min(v['matched_detection_percent'] for v in s.values())
                avg=sum(v['matched_detection_percent'] for v in s.values())/len(s)
                fp=100-sum(v['control_acceptance_percent'] for v in s.values())/len(s)
                candidates.append(dict(policy=policy,worst_matched_percent=worst,mean_matched_percent=avg,
                                       control_false_alarm_percent=fp,objective=worst+avg-4*fp))
    best=max(candidates,key=lambda x:x['objective']);policy=best['policy']
    # Freeze parameters BEFORE evaluation. Held-out seed; same simulator family.
    model['temporal_policy']=policy;model['profile_id']=args.version
    evaluation=prepare(model,test,args.evaluation_seed,40)
    baseline,_=summary(evaluation,None)
    result,details=summary(evaluation,policy,True)
    real=[dict(evaluate_features(model,r),start_us=int(r['id'].rsplit(':',1)[1])*5000000,
               end_us=(int(r['id'].rsplit(':',1)[1])+1)*5000000) for r in test]
    decision=AlarmDecision();real_counts=defaultdict(int)
    for r in real:real_counts[decision.apply(r)['alarm_state']]+=1
    report=dict(selected=best,candidate_search=candidates,development_pairs=len(development),evaluation_pairs=len(evaluation),
        baseline=baseline,candidate=result,recorded_validation_states=dict(real_counts),
        all_synthetic_categories_at_least_90=all(v['matched_detection_percent']>=90 and v['control_acceptance_percent']>=90 for v in result.values()),
        real_fault_accuracy=None,recorded_test_previously_used=True,source_hashes_verified=True,
        active_model_changed=False,deployment_approved=False,
        limitation='Matched feature perturbations; not physical fault labels. Resampled background has no guaranteed real autocorrelation.')
    output.mkdir(parents=True);dump(output/'model.json',model);dump(output/'report.json',report);dump(output/'paired-results.json',details)
    dump(output/'provenance.json',{'model_sha256':hashlib.sha256((output/'model.json').read_bytes()).hexdigest(),
         'development_seed':20261029,'evaluation_seed':args.evaluation_seed,'algorithm_source_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest()})
    print('selected',best)
    print('real',dict(real_counts))
    for key,value in result.items():print(key,'baseline',baseline[key]['matched_detection_percent'],'new',value['matched_detection_percent'],'control',value['control_acceptance_percent'])
if __name__=='__main__':main()

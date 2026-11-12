"""Offline motor-monitor package CLI. Does not connect to hardware or external APIs."""
import argparse,json
from pathlib import Path
from App.AI import monitor_model as mm
ROOT=Path(__file__).resolve().parents[2]
DIRECTORIES={'personal':'personal-monitor-v1','generic':'wide-monitor-v1','narrow':'monitor-release-v1'}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--variant',choices=list(DIRECTORIES),default='personal');sub=p.add_subparsers(dest='command',required=True)
    sub.add_parser('status');replay=sub.add_parser('replay');replay.add_argument('--threshold',type=float,default=50)
    predict=sub.add_parser('predict');predict.add_argument('--record',required=True);predict.add_argument('--raw',action='store_true');predict.add_argument('--threshold',type=float,default=50)
    args=p.parse_args();OUT=ROOT/'App/AI/work'/DIRECTORIES[args.variant]
    try:
        model=mm.load(OUT/'model.json');result=json.loads((OUT/'results.json').read_text())
        if args.command=='status':
            answer=dict(status='OFFLINE_RESEARCH_PACKAGE',deployment_approved=False,
                model=[model['fault_head']['mode'],model['fault_head']['kind']],profile=model['profile'],
                nested_development_metrics=result['fault_metrics'],review_metrics=result['combined_review_metrics'],
                selection_metrics_not_independent=result['refit_selection_metrics'],
                blockers=['Independent physical motor validation missing','Field false alarms/hour and detection latency not measured',
                          'Known dataset profile only; live sensor adapter not approved'],score_is_probability=False)
        else:
            if not 0<=args.threshold<=100:raise ValueError('Threshold must be 0..100')
            if args.command=='replay':
                records=[]
                for r in result['records']:
                    records.append(dict(r,visible=r['inspection_index']>=args.threshold,display_threshold=args.threshold))
                answer=dict(status='HELD_OUT_DEVELOPMENT_REPLAY',independent_validation=False,records=records)
            else:
                if args.variant=='personal':
                    from App.AI.tools.personal_monitor_study import data
                    rows,_,_=data()
                elif args.variant=='generic':
                    from App.AI.tools.wide_monitor_study import data
                    rows,_=data()
                else:
                    from App.AI.tools.two_stage_study import data
                    rows,_=data()
                row=next((r for r in rows if r['record_id']==args.record),None)
                if row is None:raise ValueError('Only exposed source-profile records supported; reserved data and live motors rejected')
                if args.raw:
                    from App.AI.adapters_v2 import load_records
                    from App.AI.tools.multiload_study import extract
                    catalog={r.record_id:r for r in load_records(ROOT/'App/AI/work/manifests/records-v1/records.json')}
                    ref=row.get('reference');context=row.get('context');record=catalog[args.record]
                    row=extract(record);row['rpm']=record.conditions['speed_setpoint_rpm']
                    if context is not None:row['context']=context
                    if ref is not None:
                        reference_record=catalog[ref['record_id']];row['reference']=extract(reference_record);row['reference']['rpm']=reference_record.conditions['speed_setpoint_rpm']
                answer=dict(mm.predict(model,row,args.threshold),training_record=True,independent_evaluation=False,raw_reextraction=bool(args.raw))
        print(json.dumps(answer,indent=2,ensure_ascii=False,allow_nan=False))
    except (ValueError,KeyError,OSError,StopIteration)as exc:p.exit(2,f'Model işlemi durduruldu: {exc}\n')

if __name__=='__main__':main()

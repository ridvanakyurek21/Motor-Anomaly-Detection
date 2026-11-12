"""Offline development CLI; never opens a serial port or approves deployment."""
import argparse
import json
from pathlib import Path
from App.AI.offline_knn import load, score

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'App/AI/work/offline-candidate-v1'


def predict_record(model, record_id):
    from App.AI.adapters_v2 import load_records
    from App.AI.tools.multiload_study import extract
    # Exposed development cohort only. This command cannot consume the reserved test.
    if record_id not in model['training_ids']:
        raise ValueError('Only exposed development records supported; new source/motor needs a validated adapter and protocol')
    records = load_records(ROOT / 'App/AI/work/manifests/records-v1/records.json')
    record = next(r for r in records if r.record_id == record_id)
    if (record.source != 'OpenBLDCData' or record.acquisition_quality != 'clean'
        or record.conditions.get('speed_setpoint_rpm') != 1000
        or record.conditions.get('supply') != 'mait'
        or record.conditions.get('brake_setting_ma') not in (19, 64, 128)
        or record.files[0].sha256 != model['source_hashes'][record_id]):
        raise ValueError('Source contract mismatch')
    # The pinned reader verifies the original file hash before extracting features.
    row = extract(record)
    value = float(score(model, [row])[0])
    return dict(record_id=record_id, status='DEVELOPMENT_REPLAY', training_record=True,
                prediction='anomaly' if value >= model['threshold'] else 'healthy',
                score=value, threshold=model['threshold'], usable_windows=len(row['low']),
                score_is_calibrated_probability=False, independent_evaluation=False,
                deployment_approved=False)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest='command', required=True)
    sub.add_parser('status'); sub.add_parser('replay')
    predict = sub.add_parser('predict'); predict.add_argument('--record', required=True)
    args = p.parse_args()
    try:
        model = load(OUT / 'model.json')
        result = json.loads((OUT / 'results.json').read_text())
        if args.command == 'predict':
            report = predict_record(model, args.record)
        elif args.command == 'replay':
            report = dict(status='HELD_OUT_DEVELOPMENT_PREDICTIONS',
                          description='Saved outer-fold predictions, not predictions from the all-data refit',
                          metrics=result['nested'], records=result['records'], independent_validation=False)
        else:
            report = dict(status='OFFLINE_RESEARCH_READY', deployment_approved=False,
                          model=model['candidate'], development_metrics=result['nested'],
                          target_met=result['target_met'], physical_motor_accuracy=None,
                          blockers=['Both recall and specificity must exceed 85%',
                                    'Independent physical motor validation missing',
                                    'Streaming alarm-rate and detection-delay validation missing',
                                    'On-device sensor/installation calibration and reference missing'],
                          supported_input='Pinned OpenBLDC development records only; not live STM32 data')
        print(json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False))
    except (ValueError, KeyError, OSError, StopIteration) as exc:
        p.exit(2, f'AI işlem durduruldu: {exc}\n')


if __name__ == '__main__':
    main()

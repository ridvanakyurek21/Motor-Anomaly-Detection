"""Session-grouped evaluation for FazD v2 (LOSO).

Evaluation discipline mirrors real PdM projects (asset/time-based split):
a held-out *session* never leaks into training.  We report:

  * one-class anomaly: false-alarm rate on held-out healthy sessions and
    detection rate on fault sessions,
  * supervised classifier: window + session-level accuracy and confusion,
  * combined (hybrid): session-level decision,
  * binary ROC AUC from the anomaly score.
"""
import json
from collections import Counter

from . import config, stats
from .anomaly import AnomalyScorer
from .pipeline import _feature_groups
from .classifier import FaultClassifier


def roc_auc(y_true, scores):
    """Rank-based (Mann-Whitney) binary AUC, pure Python."""
    pairs = list(zip(y_true, scores))
    pos = sorted(s for t, s in pairs if t == 1)
    neg = sorted(s for t, s in pairs if t == 0)
    if not pos or not neg:
        return None
    total = len(pos) * len(neg)
    wins = 0.0
    for p in pos:
        wins += sum(1 for n in neg if n < p)
    ties = sum(1 for p in pos for n in neg if n == p)
    return (wins + 0.5 * ties) / total


def _anomaly_stats(rows, groups, sessions, pwm):
    sub = [r for r in rows if r['session_id'] in sessions and r['pwm_percent'] == pwm]
    stat = {}
    for f in groups['anomaly']:
        vals = [r['features'][f] for r in sub if r['features'].get(f) is not None]
        if not vals:
            continue
        m, s = stats.robust_scale(vals)
        if m is not None and s:
            stat[f] = (m, s)
    return stat


def evaluate_loso(rows):
    feature_names = list(rows[0]['features'])
    groups = _feature_groups(feature_names)
    healthy_sessions = sorted({r['session_id'] for r in rows if r['session_class'] == 'healthy'})
    fault_sessions = sorted({r['session_id'] for r in rows if r['session_class'] != 'healthy'})
    all_sessions = healthy_sessions + fault_sessions

    # --- one-class anomaly LOSO ------------------------------------------
    anomaly_report = []
    for test in healthy_sessions:
        train = [s for s in healthy_sessions if s != test]
        fas = []
        det = []
        auc_true = []
        auc_score = []
        for pwm in config.PWM_STEPS:
            stat = _anomaly_stats(rows, groups, train, pwm)
            scorer = AnomalyScorer({pwm: stat}, groups['anomaly'])
            tr_scores = [scorer.score(r['features'], r['pwm_percent'])
                         for r in rows
                         if r['session_id'] in train and r['pwm_percent'] == pwm]
            tr_scores = [s for s in tr_scores if s is not None]
            thr = stats.percentile(tr_scores, config.THRESHOLDS['anomaly_quantile'])
            if thr is None:
                continue
            for r in rows:
                if r['pwm_percent'] != pwm:
                    continue
                s = scorer.score(r['features'], pwm)
                if s is None:
                    continue
                if r['session_id'] == test:
                    fas.append(s >= thr)
                if r['session_id'] in fault_sessions:
                    det.append(s >= thr)
                    auc_true.append(1)
                    auc_score.append(s)
                if r['session_id'] in healthy_sessions:
                    auc_true.append(0)
                    auc_score.append(s)
        anomaly_report.append({
            'test': test,
            'fa': sum(fas) / len(fas) if fas else None,
            'detection': sum(det) / len(det) if det else None,
            'auc': roc_auc(auc_true, auc_score),
        })

    # --- supervised classifier LOSO --------------------------------------
    cls_window_acc = []
    cls_session_acc = []
    cls_confusion = Counter()
    for test in all_sessions:
        train_rows = [r for r in rows if r['session_id'] != test]
        test_rows = [r for r in rows if r['session_id'] == test]
        clf = FaultClassifier.fit(train_rows, groups['classifier'], config.CLASSES)
        preds = []
        truth = []
        for r in test_rows:
            if r['pwm_percent'] is None:
                continue
            label, _ = clf.predict(r['features'], r['pwm_percent'])
            t = r['session_class'] if r['session_class'] in config.CLASSES else 'healthy'
            preds.append(label)
            truth.append(t)
            cls_confusion[(t, label)] += 1
        cls_window_acc.append(sum(a == b for a, b in zip(preds, truth)) / len(preds) if preds else None)
        # session-level majority
        sp = Counter()
        for p, t in zip(preds, truth):
            sp[p] += 1
        cls_session_acc.append(1.0 if sp and sp.most_common(1)[0][0] == truth[0] else 0.0)

    return {
        'anomaly_loso': anomaly_report,
        'classifier_window_acc': cls_window_acc,
        'classifier_session_acc': cls_session_acc,
        'classifier_confusion': {f'{a}->{b}': n for (a, b), n in sorted(cls_confusion.items())},
    }


def evaluate_hybrid(rows):
    """Leave-one-session-out of the FULL hybrid decision (anomaly + rules +
    classifier), which is the system that actually runs."""
    from .pipeline import FazDV2
    feature_names = list(rows[0]['features'])
    all_sessions = sorted({r['session_id'] for r in rows})
    per_session = {}
    for test in all_sessions:
        train_rows = [r for r in rows if r['session_id'] != test]
        model = FazDV2.fit(train_rows, feature_names)
        test_rows = [r for r in rows
                     if r['session_id'] == test and r['pwm_percent'] is not None]
        test_rows = sorted(test_rows, key=lambda r: r.get('start_us', 0))
        alarms = []
        streak = 0
        sustained = False
        for r in test_rows:
            dec = model.assess(r['features'], r['pwm_percent'])
            alarm = bool(dec['alarm'])
            alarms.append(alarm)
            streak = streak + 1 if alarm else 0
            if streak >= config.THRESHOLDS['persistence_windows']:
                sustained = True
        truth = test_rows[0]['session_class'] if test_rows else 'healthy'
        per_session[test] = {
            'class': truth,
            'window_alarm_rate': sum(alarms) / len(alarms) if alarms else None,
            'session_alarm': sustained,
            'n': len(alarms),
        }
    return per_session


def summarize_hybrid(per_session):
    print('\n=== hybrid (anomaly + rules + classifier, LOO) ===')
    healthy = {k: v for k, v in per_session.items() if v['class'] == 'healthy'}
    fault = {k: v for k, v in per_session.items() if v['class'] != 'healthy'}
    for k, v in sorted(per_session.items()):
        rate = f"{v['window_alarm_rate']:.1%}" if v['window_alarm_rate'] is not None else 'n/a'
        print(f"  {k:12s} ({v['class']:9s}) window alarm {rate:8s} session {'ALARM' if v['session_alarm'] else 'ok'}")
    hfa = [v['session_alarm'] for v in healthy.values()]
    fdet = [v['session_alarm'] for v in fault.values()]
    print(f"  healthy sessions false-alarm: {sum(hfa)}/{len(hfa)}")
    print(f"  fault sessions detected:     {sum(fdet)}/{len(fdet)}")
    by_class = {}
    for v in fault.values():
        by_class.setdefault(v['class'], []).append(v['session_alarm'])
    for c, vals in sorted(by_class.items()):
        print(f"    {c}: detected {sum(vals)}/{len(vals)}")


def summarize(report):
    print('\n=== one-class anomaly (LOSO) ===')
    for r in report['anomaly_loso']:
        print(f"  {r['test']}: FA {r['fa']:.1%}  detection {r['detection']:.1%}  AUC {r['auc']:.3f}"
              if r['fa'] is not None else f"  {r['test']}: n/a")
    fas = [r['fa'] for r in report['anomaly_loso'] if r['fa'] is not None]
    dets = [r['detection'] for r in report['anomaly_loso'] if r['detection'] is not None]
    aucs = [r['auc'] for r in report['anomaly_loso'] if r['auc'] is not None]
    print(f"  -> FA range {min(fas):.1%}..{max(fas):.1%}, detection {min(dets):.1%}..{max(dets):.1%}, "
          f"AUC {min(aucs):.3f}..{max(aucs):.3f}")
    print('\n=== supervised classifier (LOSO) ===')
    print(f"  window acc: {[round(a, 3) for a in report['classifier_window_acc']]}")
    print(f"  session acc: {sum(report['classifier_session_acc'])}/{len(report['classifier_session_acc'])}")
    print('  confusion:', report['classifier_confusion'])


# --- baseline-paired evaluation (session commissioning baseline) -------------
BASELINE_KEYS = ('current_mean', 'current_std', 'speed_rpm_mean', 'thermal_rise')


def _setup_id(session):
    return (session.get('setup') or {}).get('setup_id', 'S1')


def baseline_pairs(registry_sessions):
    """Map session id -> baseline session id (or None).

    A baseline must be a healthy session of the same setup recorded in the same
    boot (the motor's operating point drifts across days: 26 vs 61 mA).  The
    bench setups S2..S4 (14 Nov 2026) were defined within hours, so for those a
    same-setup healthy session from another boot is allowed.  A baseline named
    in ``setup.baseline`` wins when it satisfies the same rule.
    """
    order = [s['session_id'] for s in registry_sessions]
    by_id = {s['session_id']: s for s in registry_sessions}

    def allowed(target, cand):
        a, b = by_id[target], by_id[cand]
        if cand == target or b['class'] != 'healthy' or _setup_id(a) != _setup_id(b):
            return False
        return a['boot'] == b['boot'] or _setup_id(a) != 'S1'

    out = {}
    for sid in order:
        note = (by_id[sid].get('setup') or {}).get('baseline')
        named = note.split()[0] if isinstance(note, str) and note.split() else None
        if named in by_id and allowed(sid, named):
            out[sid] = named
            continue
        cands = [c for c in order if allowed(sid, c)]
        same_boot = [c for c in cands if by_id[c]['boot'] == by_id[sid]['boot']]
        pool = same_boot or cands
        before = [c for c in pool if order.index(c) < order.index(sid)]
        out[sid] = (before[-1] if before else pool[0]) if pool else None
    return out


def session_baseline_from(rows, session_id):
    """Per-PWM medians of the rule baseline keys for one session."""
    base = {}
    for pwm in config.PWM_STEPS:
        sub = [r for r in rows if r['session_id'] == session_id and r['pwm_percent'] == pwm]
        row = {}
        for key in BASELINE_KEYS:
            vals = [r['features'][key] for r in sub if r['features'].get(key) is not None]
            if vals:
                row[key] = stats.median(vals)
        if row:
            base[pwm] = row
    return base


def evaluate_paired(rows, registry_sessions):
    """LOSO with a same-setup session baseline (the way the edge is meant to run).

    For every session that has a valid baseline the model is fit without the
    session, the baseline's per-PWM medians are passed as the commissioning
    baseline, and the rule decision (supply/thermal/encoder/current/vibration)
    and the pooled anomaly decision are reported separately: the pooled anomaly
    scorer is not setup-aware, so on setups other than the training majority it
    is reported, not trusted.
    """
    from .pipeline import FazDV2, RULE_KEYS
    feature_names = list(rows[0]['features'])
    pairs = baseline_pairs(registry_sessions)
    by_id = {s['session_id']: s for s in registry_sessions}
    present = {r['session_id'] for r in rows}
    out = {}
    for test, base_id in pairs.items():
        if test not in present or base_id is None or base_id not in present:
            continue
        train_rows = [r for r in rows if r['session_id'] != test]
        model = FazDV2.fit(train_rows, feature_names)
        baseline = session_baseline_from(rows, base_id)
        test_rows = sorted((r for r in rows if r['session_id'] == test
                            and r['pwm_percent'] is not None),
                           key=lambda r: r.get('start_us', 0))
        rule_alarms, anomaly_alarms, reasons = [], [], Counter()
        streak, sustained = 0, False
        for r in test_rows:
            dec = model.assess(r['features'], r['pwm_percent'], session_baseline=baseline)
            rule = any(dec['rules'].get(k) for k in RULE_KEYS)
            rule_alarms.append(rule)
            anomaly_alarms.append(bool(dec['anomaly_alarm']))
            for k in RULE_KEYS:
                if dec['rules'].get(k):
                    reasons[k] += 1
            streak = streak + 1 if rule else 0
            if streak >= config.THRESHOLDS['persistence_windows']:
                sustained = True
        out[test] = {
            'class': by_id[test]['class'],
            'setup': _setup_id(by_id[test]),
            'baseline': base_id,
            'n': len(rule_alarms),
            'rule_window_rate': sum(rule_alarms) / len(rule_alarms) if rule_alarms else None,
            'rule_session_alarm': sustained,
            'rule_reasons': dict(reasons),
            'pooled_anomaly_window_rate': (sum(anomaly_alarms) / len(anomaly_alarms)
                                           if anomaly_alarms else None),
        }
    return out


def summarize_paired(per_session):
    print('\n=== baseline-paired rules (same setup, LOSO) ===')
    for k, v in sorted(per_session.items(), key=lambda kv: (kv[1]['setup'], kv[0])):
        rate = f"{v['rule_window_rate']:.1%}" if v['rule_window_rate'] is not None else 'n/a'
        anom = (f"{v['pooled_anomaly_window_rate']:.0%}"
                if v['pooled_anomaly_window_rate'] is not None else 'n/a')
        print(f"  {k:18s} {v['setup']} ({v['class']:9s}) vs {v['baseline']:18s} "
              f"rule windows {rate:7s} session {'ALARM' if v['rule_session_alarm'] else 'ok':5s} "
              f"{v['rule_reasons']}  [pooled anomaly {anom}]")
    healthy = [v['rule_session_alarm'] for v in per_session.values() if v['class'] == 'healthy']
    by_class = {}
    for v in per_session.values():
        if v['class'] != 'healthy':
            by_class.setdefault(v['class'], []).append(v['rule_session_alarm'])
    print(f"  healthy sessions false-alarm (rules): {sum(healthy)}/{len(healthy)}")
    for c, vals in sorted(by_class.items()):
        print(f"    {c}: detected {sum(vals)}/{len(vals)}")

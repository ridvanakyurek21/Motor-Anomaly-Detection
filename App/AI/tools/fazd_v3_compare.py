"""Faz D v3 model comparison on the same LOSO folds (real = accuracy, synthetic = stress test).

Real data: every session with a CAUSAL baseline is held out in turn.  Inside the
fold every learned piece (Faz D v2 model, rule v2 thresholds, one-class
detectors and their alarm thresholds, supervised models) is fit on the other
sessions only.  Training residuals use the 'any' pairing, skipping any session
whose baseline is the test session.  E1-any reproduces the v2 table.

Synthetic data: all models fit on real data only, tested on the synthetic
sessions with a causal same-day baseline.  SYNTHETIC: sensitivity, not accuracy.

    Backend/.venv/bin/python -m App.AI.tools.fazd_v3_compare
"""
import json
import statistics
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from App.AI.fazd_v2.evaluate import session_baseline_from               # noqa: E402
from App.AI.fazd_v2.pipeline import FazDV2                              # noqa: E402
from App.AI.fazd_v3 import core                                         # noqa: E402

DATASET = ROOT / 'App/AI/work/faz-c-veri-v1/dataset.jsonl'
REGISTRY = ROOT / 'App/AI/work/faz-c-veri-v1/sessions.json'
EXTRA = ROOT / 'App/AI/work/faz-d-v3/extra_features.jsonl'
SYN = ROOT / 'App/AI/work/synthetic-v1'
OUT = ROOT / 'App/AI/work/faz-d-v3'
V1_LABEL = dict(supply='supply', encoder='encoder', thermal='thermal', current='overload', vibration='vibration')
SUPERVISED_CLASSES = ('healthy', 'overload', 'imbalance')

EXPERIMENTS = [
    ('E1-any', 'Kurallar v1 (mevcut), any baseline - regresyon'),
    ('E1', 'Kurallar v1 (mevcut)'),
    ('E1b', 'Kurallar v2'),
    ('E2', 'Robust MAD (tek sinif)'),
    ('E3', 'PCA-SPE (tek sinif)'),
    ('E4', 'Isolation Forest (tek sinif)'),
    ('E5', 'One-Class SVM (tek sinif)'),
    ('E6', 'Kurallar v2 + MAD (onerilen hibrit)'),
    ('E7', 'E6 + CART teshis'),
    ('E8', 'CART derinlik 3 (denetimli)'),
    ('E9', 'Random Forest (denetimli)'),
    ('E10', 'Lojistik regresyon (denetimli)'),
    ('E11', 'Gradient Boosting (denetimli, topluluk)'),
    ('E12', 'Cogunluk oylamasi: kurallar v2 + IF + MAD (>=2)'),
    ('E13', 'Kurallar v2 + order-tracked 1x akim'),
    ('E14', 'Kurallar v2 + order 1x + gevsek montaj titresim'),
    ('E15', 'E14 + titresimden aci (enkodersiz order 1x) + surtunme/dengesizlik ayrimi'),
]


def load_real():
    extra = {}
    for line in EXTRA.open():
        e = json.loads(line)
        extra[(e['session_id'], e['start_us'])] = e
    reg = json.loads(REGISTRY.read_text())['sessions']
    by_sid = defaultdict(list)
    for line in DATASET.open():
        r = json.loads(line)
        if r.get('label_status') != 'labeled' or not r.get('pwm_percent'):
            continue
        r['extra'] = extra.get((r['session_id'], r['start_us']), {})
        by_sid[r['session_id']].append(r)
    for v in by_sid.values():
        v.sort(key=lambda r: r['start_us'])
    return reg, dict(by_sid)


def load_synthetic():
    meta = json.loads((SYN / 'sessions.json').read_text())['sessions']
    by_sid = defaultdict(list)
    for line in (SYN / 'dataset.jsonl').open():
        r = json.loads(line)
        by_sid[r['session_id']].append(r)
    for v in by_sid.values():
        v.sort(key=lambda r: r['start_us'])
    reg = [dict(session_id=m['session_id'], **{'class': m['class']}, boot=m['boot'],
                setup=dict(setup_id=m['setup_id'], adxl='taped_to_motor')) for m in meta]
    return reg, dict(by_sid)


def residual_rows(by_sid, reg, sids, pairing):
    """[(session_id, class, window, residual)] for sessions with a baseline in `pairing`."""
    info = {s['session_id']: s for s in reg}
    out = []
    for sid in sids:
        base_id = pairing.get(sid)
        if not base_id or base_id not in by_sid or sid not in by_sid:
            continue
        base = core.baseline_stats(by_sid, base_id)
        vib_ok = core.adxl_on_motor(info[sid])
        for r in by_sid[sid]:
            res = core.residual(r, base, vib_ok)
            res['_sid'], res['_pwm'] = sid, r['pwm_percent']
            out.append((sid, info[sid]['class'], r, res))
    return out


class Fold:
    """Everything learned from the training sessions of one fold.

    seed drives the stochastic models (Isolation Forest, CART ties, Random
    Forest).  light=True skips the deterministic, slow parts (v2 model, OCSVM)
    for the seed-sensitivity reruns.
    """

    def __init__(self, train_rows, train_res, seed=0, light=False):
        healthy = [res for _, c, _, res in train_res if c == 'healthy']
        self.rules = core.RulesV2.fit(healthy)
        self.rules13 = core.RulesV2.fit(healthy, use_order=True)
        self.rules14 = core.RulesV2.fit(healthy, use_order=True, use_loose=True)
        self.rules15 = core.RulesV2.fit(healthy, use_order=True, use_loose=True, use_vib=True)
        Xh = np.array([core.vector(res) for res in healthy])
        self.detectors = []
        for det in core.make_detectors(seed):
            if light and det.name in ('OneClassSVM', 'PCA-SPE'):
                continue
            det.fit(Xh)
            self.detectors.append((det, core.threshold(det.score(Xh))))
        sup = [(c, res) for _, c, _, res in train_res if c in SUPERVISED_CLASSES]
        X = np.array([core.vector(res) for _, res in sup])
        y = np.array([c for c, _ in sup])
        from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
        from sklearn.linear_model import LogisticRegression
        from sklearn.pipeline import make_pipeline
        from sklearn.preprocessing import StandardScaler
        from sklearn.tree import DecisionTreeClassifier
        self.supervised = {
            'E8': DecisionTreeClassifier(max_depth=3, min_samples_leaf=20, class_weight='balanced',
                                         random_state=seed).fit(X, y),
            'E9': RandomForestClassifier(n_estimators=200, max_depth=4, min_samples_leaf=10,
                                         class_weight='balanced', random_state=seed).fit(X, y),
            'E10': make_pipeline(StandardScaler(), LogisticRegression(max_iter=2000, class_weight='balanced',
                                                                      C=0.5)).fit(X, y),
            'E11': HistGradientBoostingClassifier(max_depth=3, max_iter=150, learning_rate=0.1,
                                                  class_weight='balanced', random_state=seed).fit(X, y),
        }
        self.v2 = None if light or not train_rows else FazDV2.fit(train_rows, list(train_rows[0]['features']))


def window_labels(fold, rows, res_list, base, v1_base, v1_any_base, v2_model):
    """Per-experiment per-window labels (None = normal)."""
    X = np.array([core.vector(res) for res in res_list])
    out = {k: [] for k, _ in EXPERIMENTS}
    det_alarm = {name: np.zeros(len(rows), dtype=bool) for name in ('MAD', 'PCA-SPE', 'IsolationForest',
                                                                     'OneClassSVM')}
    for det, thr in fold.detectors:
        det_alarm[det.name] = det.score(X) > thr
    sup_pred = {k: m.predict(X) for k, m in fold.supervised.items()}
    for i, (r, res) in enumerate(zip(rows, res_list)):
        for key, b in (('E1', v1_base), ('E1-any', v1_any_base)):
            if b is None or v2_model is None:
                out[key].append(None)
                continue
            dec = v2_model.assess(r['features'], r['pwm_percent'], session_baseline=b)
            lab = next((V1_LABEL[k] for k in ('supply', 'encoder', 'thermal', 'current', 'vibration')
                        if dec['rules'].get(k)), None)
            out[key].append(lab)
        rule = core.rule_label(fold.rules.fired(r, res, base))
        out['E1b'].append(rule)
        for key, name in (('E2', 'MAD'), ('E3', 'PCA-SPE'), ('E4', 'IsolationForest'), ('E5', 'OneClassSVM')):
            out[key].append('unknown' if det_alarm[name][i] else None)
        mad = det_alarm['MAD'][i]
        out['E6'].append(rule or ('unknown' if mad else None))
        cart = sup_pred['E8'][i]
        out['E7'].append(rule or ((cart if cart != 'healthy' else 'unknown') if mad else None))
        for key in ('E8', 'E9', 'E10', 'E11'):
            p = sup_pred[key][i]
            out[key].append(None if p == 'healthy' else p)
        votes = [bool(rule), bool(det_alarm['IsolationForest'][i]), bool(mad)]
        out['E12'].append((rule or 'unknown') if sum(votes) >= 2 else None)
        out['E13'].append(core.rule_label(fold.rules13.fired(r, res, base)))
        out['E14'].append(core.rule_label(fold.rules14.fired(r, res, base)))
        out['E15'].append(core.rule_label(fold.rules15.fired(r, res, base)))
    return out


def evaluate_session(sid, cls, rows, labels):
    starts = [r['start_us'] for r in rows]
    label, first, events = core.session_decision(labels, starts)
    all_labels = core.session_labels(labels, starts)
    hours = (rows[-1]['end_us'] - rows[0]['start_us']) / 3.6e9
    return dict(session=sid, cls=cls, pred=label, labels=all_labels, first_alarm_s=first, events=events, hours=hours,
                windows=len(rows), alarm_windows=sum(1 for x in labels if x),
                typed_windows=sum(1 for x in labels if x == cls))


def summarize(results, classes):
    s = {}
    for c in classes:
        items = [x for x in results if x['cls'] == c]
        if not items:
            continue
        det = sum(1 for x in items if x['pred'])
        typed = sum(1 for x in items if x['pred'] == c)
        lo, hi = core.clopper_pearson(det, len(items))
        s[c] = dict(sessions=len(items), alarmed=det, typed=typed, ci95=[lo, hi],
                    windows=sum(x['windows'] for x in items), alarm_windows=sum(x['alarm_windows'] for x in items),
                    typed_windows=sum(x['typed_windows'] for x in items),
                    latency_s=(statistics.median([x['first_alarm_s'] for x in items if x['first_alarm_s'] is not None])
                               if det and c != 'healthy' else None))
    h = s.get('healthy')
    faults = [x for x in results if x['cls'] != 'healthy']
    spec = (1 - h['alarmed'] / h['sessions']) if h else None
    sens = (sum(1 for x in faults if x['pred']) / len(faults)) if faults else None
    from sklearn.metrics import f1_score
    y_true = [x['cls'] for x in results]
    y_pred = [x['pred'] or 'healthy' for x in results]
    labels = sorted(set(y_true))
    out = dict(by_class=s, specificity=spec, sensitivity_any_fault=sens,
               balanced_accuracy=(spec + sens) / 2 if spec is not None and sens is not None else None,
               macro_f1=float(f1_score(y_true, y_pred, labels=labels, average='macro', zero_division=0)),
               session_accuracy=sum(1 for t, p in zip(y_true, y_pred) if t == p) / len(y_true))
    if h:
        hh = sum(x['hours'] for x in results if x['cls'] == 'healthy')
        out['false_alarm_events_per_hour'] = sum(x['events'] for x in results if x['cls'] == 'healthy') / hh
    return out


def run_real(seed=0, light=False):
    reg, by_sid = load_real()
    causal = core.pairs(reg, 'causal')
    anyp = core.pairs(reg, 'any')
    info = {s['session_id']: s for s in reg}
    present = sorted(by_sid)          # fixed order: set order changes with PYTHONHASHSEED
    tests = [s['session_id'] for s in reg if s['session_id'] in present and causal.get(s['session_id']) in present]
    excluded = [dict(session=s['session_id'], cls=s['class'], any_baseline=anyp.get(s['session_id']))
                for s in reg if s['session_id'] in present and s['session_id'] not in tests]
    prev_boot = [dict(session=t, baseline=causal[t]) for t in tests if info[causal[t]]['boot'] != info[t]['boot']]
    results = {k: [] for k, _ in EXPERIMENTS}
    any_tests = {t for t in present if anyp.get(t) in present}
    for t in sorted(present):
        if t not in tests and t not in any_tests:
            continue
        train_sids = [s for s in present if s != t and anyp.get(s) != t]
        train_res = residual_rows(by_sid, reg, train_sids, anyp)
        train_rows = [r for s in present if s != t for r in by_sid[s]]
        fold = Fold(train_rows, train_res, seed, light)
        rows = by_sid[t]
        cb = causal.get(t) if t in tests else None
        base_id = cb or anyp[t]
        base = core.baseline_stats(by_sid, base_id)
        res_list = [core.residual(r, base, core.adxl_on_motor(info[t])) for r in rows]
        v1_base = session_baseline_from([r for s in (cb,) if s for r in by_sid[s]], cb) if cb else None
        v1_any = session_baseline_from(by_sid[anyp[t]], anyp[t]) if t in any_tests else None
        labels = window_labels(fold, rows, res_list, base, v1_base, v1_any, fold.v2)
        for key, _ in EXPERIMENTS:
            if key == 'E1-any':
                if t in any_tests:
                    results[key].append(evaluate_session(t, info[t]['class'], rows, labels[key]))
            elif t in tests:
                results[key].append(evaluate_session(t, info[t]['class'], rows, labels[key]))
        if not light:
            print('  fold %-18s %-9s causal baseline %-18s' % (t, info[t]['class'], cb), flush=True)
    return results, dict(tests=tests, excluded=excluded, previous_boot_baselines=prev_boot,
                         causal_pairs={t: causal[t] for t in tests})


def run_synthetic():
    reg_real, by_real = load_real()
    anyp = core.pairs(reg_real, 'any')
    present = sorted(by_real)
    train_res = residual_rows(by_real, reg_real, present, anyp)
    fold = Fold([r for s in present for r in by_real[s]], train_res)
    fold.v2 = FazDV2.load(ROOT / 'App/AI/work/faz-d-v2/model.json')
    reg, by_sid = load_synthetic()
    order = [s['session_id'] for s in reg]
    info = {s['session_id']: s for s in reg}
    results = {k: [] for k, _ in EXPERIMENTS}
    for sid in order:
        day = sid.split('-')[1]
        earlier = [c for c in order[:order.index(sid)] if info[c]['class'] == 'healthy' and c.split('-')[1] == day]
        if not earlier:
            continue
        b = earlier[-1]
        base = core.baseline_stats(by_sid, b)
        rows = by_sid[sid]
        res_list = [core.residual(r, base, True) for r in rows]
        v1 = session_baseline_from(by_sid[b], b)
        labels = window_labels(fold, rows, res_list, base, v1, v1, fold.v2)
        for key, _ in EXPERIMENTS:
            results[key].append(evaluate_session(sid, info[sid]['class'], rows, labels[key]))
    return results


SEEDS = (0, 1, 2, 3, 4)


def brief(s):
    b = s['by_class']
    return dict(healthy_fa=b['healthy']['alarmed'], overload=b['overload']['alarmed'],
                imbalance=b['imbalance']['alarmed'], bal_acc=s['balanced_accuracy'])


def run_order_only():
    """Baseline-free order-tracked 1x test on every real session where the encoder ran (no training)."""
    reg, by_sid = load_real()
    info = {s['session_id']: s for s in reg}
    out = []
    for sid in sorted(by_sid):
        rows = by_sid[sid]
        ps = [(r.get('extra') or {}).get('order1x_p') for r in rows]
        if not any(p is not None for p in ps) or info[sid]['class'] == 'encoder':
            continue
        labels = ['imbalance' if p is not None and p < core.ORDER_P else None for p in ps]
        res = evaluate_session(sid, info[sid]['class'], rows, labels)
        res['min_p'] = min(p for p in ps if p is not None)
        res['old_free_standing'] = sid in ('imbalance-01', 'imbalance-02', 'imbalance-03', 'healthy-01')
        out.append(res)
    return out


def fmt_ci(ci):
    return '%.0f-%.0f%%' % (100 * ci[0], 100 * ci[1]) if ci and ci[0] is not None else '-'


def table(summaries, classes, title):
    lines = ['\n### ' + title, '',
             '| Deney | Model | ' + ' | '.join(classes) + ' | Bal. acc | Macro-F1 | YA/saat |',
             '|---|---|' + '---|' * len(classes) + '---|---|---|']
    for key, name in EXPERIMENTS:
        if key not in summaries:
            continue
        s = summaries[key]
        cells = []
        for c in classes:
            b = s['by_class'].get(c)
            if not b:
                cells.append('-')
            elif c == 'healthy':
                cells.append('YA %d/%d' % (b['alarmed'], b['sessions']))
            else:
                cells.append('%d/%d (tip %d)' % (b['alarmed'], b['sessions'], b['typed']))
        fa = s.get('false_alarm_events_per_hour')
        lines.append('| %s | %s | %s | %s | %.2f | %s |' % (
            key, name, ' | '.join(cells),
            '%.2f' % s['balanced_accuracy'] if s['balanced_accuracy'] is not None else '-',
            s['macro_f1'], '%.2f' % fa if fa is not None else '-'))
    return '\n'.join(lines)


def main():
    print('real LOSO folds:')
    real, meta = run_real()
    classes_real = ['healthy', 'overload', 'imbalance']
    real_sum = {k: summarize(v, classes_real) for k, v in real.items() if v}
    order_only = run_order_only()
    report_order = dict(threshold_p=core.ORDER_P, sessions=order_only)
    print('synthetic stress test...')
    syn = run_synthetic()
    classes_syn = ['healthy', 'overload', 'imbalance', 'supply', 'thermal', 'encoder', 'loose_mount']
    syn_sum = {k: summarize(v, classes_syn) for k, v in syn.items() if v}
    report = dict(schema='fazd-v3-comparison-v1', generated_utc=datetime.now(timezone.utc).isoformat(timespec='seconds'),
                  real=dict(meta=meta, summary=real_sum, sessions=real, order1x_baseline_free=report_order),
                  synthetic=dict(note='SYNTHETIC stress test; models fit on real data only.', summary=syn_sum,
                                 sessions=syn))
    OUT.mkdir(parents=True, exist_ok=True)
    # seed sensitivity of the stochastic models on the real folds
    stochastic = ('E4', 'E7', 'E8', 'E9', 'E11', 'E12')
    sens = {k: [dict(seed=0, **brief(real_sum[k]))] for k in stochastic}
    for seed in SEEDS[1:]:
        res, _ = run_real(seed, light=True)
        for k in stochastic:
            sens[k].append(dict(seed=seed, **brief(summarize(res[k], classes_real))))
        print('  seed %d done' % seed, flush=True)
    report['real']['seed_sensitivity'] = sens
    (OUT / 'comparison.json').write_text(json.dumps(report, indent=1, default=float) + '\n')
    md = [table(real_sum, classes_real, 'GERCEK - causal baseline, LOSO (dogruluk)'),
          table(syn_sum, classes_syn, 'SENTETIK - stres testi (dogruluk degil)')]
    md.append('\n### GERCEK - seed duyarliligi (seed %s)\n' % ','.join(map(str, SEEDS)))
    md.append('| Deney | Saglikli YA | Asiri yuk | Dengesizlik | Bal. acc |')
    md.append('|---|---|---|---|---|')
    for k, items in sens.items():
        rng = lambda f: '%s-%s' % (min(f(x) for x in items), max(f(x) for x in items))
        md.append('| %s | %s /9 | %s /3 | %s /2 | %.2f-%.2f |' % (
            k, rng(lambda x: x['healthy_fa']), rng(lambda x: x['overload']), rng(lambda x: x['imbalance']),
            min(x['bal_acc'] for x in items), max(x['bal_acc'] for x in items)))
    md.append('\n### GERCEK - baseline gerektirmeyen order-tracked 1x testi (p < %g, egitim yok)\n' % core.ORDER_P)
    md.append('| Oturum | Sinif | Alarm | Esigi gecen pencere | en kucuk p |')
    md.append('|---|---|---|---|---|')
    for x in order_only:
        md.append('| %s%s | %s | %s | %d/%d | %.1e |' % (x['session'], ' (eski serbest montaj)' if x['old_free_standing'] else '',
                                                    x['cls'], 'ALARM' if x['pred'] else '-', x['alarm_windows'],
                                                    x['windows'], x['min_p']))
    (OUT / 'comparison.md').write_text('\n'.join(md) + '\n')
    print('\n'.join(md))
    print('\nexcluded (no causal baseline):', [(e['session'], e['cls']) for e in meta['excluded']])
    print('previous-boot causal baselines:', meta['previous_boot_baselines'])


if __name__ == '__main__':
    main()

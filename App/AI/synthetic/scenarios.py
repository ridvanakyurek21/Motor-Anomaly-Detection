"""Scenario catalogue for the synthetic bench (one entry = one synthetic boot/day).

Setups:
  S4  motor taped to the table, sensor board (ADXL/BME) taped to the motor,
      no encoder - the last real bench configuration (14 Nov 2026).
  S5  as S4 with the encoder connected (planned next configuration).

Fault magnitudes and where they come from:
  overload (hand)   0.0145 N m = overload-02 (measured), 0.022 N m ~ overload-04;
                    stick-slip 21 % (measured ripple x4-7), small hand heating.
  overload (brake)  smooth friction pad, no stick-slip (ASSUMED rig).
  imbalance         75 g mm ~ imbalance-04, 290 g mm ~ imbalance-06 (masses were
                    not weighed: estimates), 1000 g mm = proposed rig; shaft
                    horizontal unless stated.
  loose mount       tape partly released: higher transfer + rattling impacts (ASSUMED).
  thermal           motor wrapped in cloth (R_th x2.5, ASSUMED) at 80 % for 40 min;
                    wrapped + heavy smooth brake (0.06 N m) for 45 min.
  supply            weak adapter (11.4 / 10.6 V) and real-style 12 V dropouts.
  encoder           dead / intermittent / partial (10 % of the pulses).
  confounders       cold start, sun/air-conditioning ambient step, other adapter,
                    hand touching the housing without load - all healthy.
"""

STEPS = ((40, 60.0), (60, 60.0), (80, 60.0))


def S(sid, cls, faults=None, phases=STEPS, idle=90.0, notes=''):
    return dict(session_id=sid, cls=cls, faults=faults or {}, phases=phases, idle_before_s=idle, notes=notes)


HAND_LIGHT = dict(load=dict(torque_nm=0.0145, stick_slip=0.21, drift=0.08, hand_heat=0.02, runout=0.2))
HAND_STRONG = dict(load=dict(torque_nm=0.022, stick_slip=0.25, drift=0.12, hand_heat=0.05, runout=0.2))
BRAKE_LIGHT = dict(load=dict(torque_nm=0.012, stick_slip=0.03))
BRAKE_HEAVY = dict(load=dict(torque_nm=0.030, stick_slip=0.03))


def imbalance(mass_g, radius_mm, shaft='horizontal'):
    return dict(imbalance=dict(mass_g=mass_g, radius_mm=radius_mm, shaft=shaft))


DAYS = [
    dict(day_id='D01', setup='S4', boot=900000001, seed=101,
         environment=dict(ambient_c=24.0, humidity_pct=35.0, pressure_pa=89450.0, supply_v=12.68,
                          ambient_drift_c_per_h=0.4),
         sessions=[S('syn-d01-healthy-a', 'healthy', idle=30.0), S('syn-d01-healthy-b', 'healthy'),
                   S('syn-d01-overload-hand-light', 'overload', HAND_LIGHT),
                   S('syn-d01-healthy-post1', 'healthy'),
                   S('syn-d01-overload-hand-strong', 'overload', HAND_STRONG),
                   S('syn-d01-healthy-post2', 'healthy')]),
    dict(day_id='D02', setup='S4', boot=900000002, seed=202,
         environment=dict(ambient_c=17.0, humidity_pct=48.0, pressure_pa=89620.0, supply_v=12.71),
         sessions=[S('syn-d02-healthy-cold', 'healthy', idle=20.0, notes='cold start'),
                   S('syn-d02-healthy-b', 'healthy'),
                   S('syn-d02-overload-brake-light', 'overload', BRAKE_LIGHT),
                   S('syn-d02-healthy-post1', 'healthy'),
                   S('syn-d02-overload-brake-heavy', 'overload', BRAKE_HEAVY),
                   S('syn-d02-healthy-post2', 'healthy')]),
    dict(day_id='D03', setup='S4', boot=900000003, seed=303,
         environment=dict(ambient_c=31.0, humidity_pct=28.0, pressure_pa=89310.0, supply_v=12.60,
                          ambient_drift_c_per_h=0.8),
         sessions=[S('syn-d03-healthy-a', 'healthy', idle=30.0),
                   S('syn-d03-imbalance-75gmm', 'imbalance', imbalance(5.0, 15.0)),
                   S('syn-d03-imbalance-290gmm', 'imbalance', imbalance(16.0, 18.0)),
                   S('syn-d03-healthy-post1', 'healthy'),
                   S('syn-d03-imbalance-290gmm-vertical', 'imbalance', imbalance(16.0, 18.0, 'vertical')),
                   S('syn-d03-imbalance-1000gmm', 'imbalance', imbalance(25.0, 40.0)),
                   S('syn-d03-healthy-post2', 'healthy')]),
    dict(day_id='D04', setup='S4', boot=900000004, seed=404,
         environment=dict(ambient_c=23.0, humidity_pct=40.0, pressure_pa=89500.0, supply_v=12.68),
         sessions=[S('syn-d04-healthy-a', 'healthy', idle=30.0),
                   S('syn-d04-loose-mild', 'loose_mount', dict(loose=dict(severity=0.3))),
                   S('syn-d04-loose-severe', 'loose_mount', dict(loose=dict(severity=0.7))),
                   S('syn-d04-healthy-post', 'healthy')]),
    dict(day_id='D05', setup='S4', boot=900000005, seed=505,
         environment=dict(ambient_c=25.0, humidity_pct=33.0, pressure_pa=89410.0, supply_v=12.68),
         sessions=[S('syn-d05-healthy-a', 'healthy', idle=30.0),
                   S('syn-d05-supply-11v4', 'supply', dict(supply=dict(nominal_v=11.4))),
                   S('syn-d05-supply-10v6', 'supply', dict(supply=dict(nominal_v=10.6))),
                   S('syn-d05-supply-dropouts', 'supply',
                     dict(supply=dict(dropouts=((22.0, 2.0), (78.0, 4.0), (140.0, 1.5))))),
                   S('syn-d05-healthy-post', 'healthy')]),
    dict(day_id='D06', setup='S4', boot=900000006, seed=606,
         environment=dict(ambient_c=22.0, humidity_pct=38.0, pressure_pa=89480.0, supply_v=12.68),
         sessions=[S('syn-d06-healthy-a', 'healthy', idle=30.0),
                   S('syn-d06-thermal-wrapped', 'thermal', dict(cooling=dict(r_factor=2.5)),
                     phases=((80, 2400.0),), notes='wrapped in cloth, 80 % for 40 min')]),
    dict(day_id='D07', setup='S4', boot=900000007, seed=707,
         environment=dict(ambient_c=26.0, humidity_pct=30.0, pressure_pa=89400.0, supply_v=12.66),
         sessions=[S('syn-d07-healthy-a', 'healthy', idle=30.0),
                   S('syn-d07-thermal-wrapped-brake', 'thermal',
                     dict(cooling=dict(r_factor=2.5), load=dict(torque_nm=0.06, stick_slip=0.03)),
                     phases=((80, 2700.0),), notes='wrapped + heavy smooth brake, 80 % for 45 min')]),
    dict(day_id='D08', setup='S5', boot=900000008, seed=808,
         environment=dict(ambient_c=25.0, humidity_pct=36.0, pressure_pa=89440.0, supply_v=12.68),
         sessions=[S('syn-d08-healthy-a', 'healthy', idle=30.0), S('syn-d08-healthy-b', 'healthy'),
                   S('syn-d08-encoder-dead', 'encoder', dict(encoder=dict(mode='dead'))),
                   S('syn-d08-encoder-intermittent', 'encoder',
                     dict(encoder=dict(mode='intermittent', mean_s=4.0))),
                   S('syn-d08-encoder-partial', 'encoder', dict(encoder=dict(mode='partial', fraction=0.1))),
                   S('syn-d08-healthy-post', 'healthy')]),
    dict(day_id='D09', setup='S5', boot=900000009, seed=909,
         environment=dict(ambient_c=20.0, humidity_pct=60.0, pressure_pa=89700.0, supply_v=12.70),
         sessions=[S('syn-d09-healthy-a', 'healthy', idle=30.0),
                   S('syn-d09-overload-hand-light', 'overload', HAND_LIGHT),
                   S('syn-d09-healthy-post1', 'healthy'),
                   S('syn-d09-overload-brake-heavy', 'overload', BRAKE_HEAVY),
                   S('syn-d09-healthy-post2', 'healthy')]),
    dict(day_id='D11', setup='S5', boot=900000011, seed=1111,
         environment=dict(ambient_c=24.0, humidity_pct=37.0, pressure_pa=89460.0, supply_v=12.68),
         sessions=[S('syn-d11-healthy-a', 'healthy', idle=30.0), S('syn-d11-healthy-b', 'healthy'),
                   S('syn-d11-imbalance-15gmm', 'imbalance', imbalance(1.0, 15.0)),
                   S('syn-d11-imbalance-30gmm', 'imbalance', imbalance(2.0, 15.0),
                     notes='amplitude like real imbalance-05/06'),
                   S('syn-d11-imbalance-75gmm', 'imbalance', imbalance(5.0, 15.0)),
                   S('syn-d11-healthy-post1', 'healthy'),
                   S('syn-d11-imbalance-290gmm-vertical', 'imbalance', imbalance(16.0, 18.0, 'vertical')),
                   S('syn-d11-imbalance-290gmm', 'imbalance', imbalance(16.0, 18.0)),
                   S('syn-d11-overload-hand-light', 'overload', HAND_LIGHT),
                   S('syn-d11-loose-severe', 'loose_mount', dict(loose=dict(severity=0.7))),
                   S('syn-d11-healthy-post2', 'healthy')]),
    dict(day_id='D10', setup='S4', boot=900000010, seed=1010,
         environment=dict(ambient_c=19.0, humidity_pct=42.0, pressure_pa=89550.0, supply_v=12.68,
                          ambient_drift_c_per_h=1.0),
         sessions=[S('syn-d10-healthy-morning', 'healthy', idle=10.0, notes='cold motor, cold room'),
                   S('syn-d10-healthy-sun', 'healthy', dict(ambient_step=dict(at_s=20.0, delta_c=4.0)),
                     idle=600.0, notes='sun on the bench: ambient +4 C'),
                   S('syn-d10-healthy-other-adapter', 'healthy', dict(supply=dict(nominal_v=12.45)),
                     notes='second 12 V adapter'),
                   S('syn-d10-healthy-hand-touch', 'healthy',
                     dict(load=dict(torque_nm=0.0, hand_heat=0.15)),
                     notes='hand resting on the housing, no load')]),
]

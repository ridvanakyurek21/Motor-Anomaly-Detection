"""Physics + sensor simulator of the JGB37-520 bench (SYNTHETIC data).

It produces *raw sensor samples* in the same dict format the live tools build
from the bench database (``fazd_live_console.sample_from_row``), so synthetic
data goes through the real pipeline unchanged: TimeBaseWindows -> extract_features
-> labels -> Faz D v2.  Every sample is synthetic; the device id, boot ids and
session ids say so, and nothing here may enter the real registry.

Calibration (see CAL below; "measured" = bench database, 14 Nov 2026):
  * supply current = q + d * I_motor (PWM driver: the INA226 sits on the 12 V
    line).  Measured: overload-02 adds 10.2 / 15.1 / 20.8 mA at 40/60/80 %,
    i.e. 25.5 / 25.2 / 26.0 mA of *motor* current - one constant load torque.
  * no-load speed: the virtual encoder curve (952 real windows, LOSO MAE
    0.88 rpm); droop under load from an assumed armature resistance.
  * sensor rates, clock jitter, LSBs and noise per duty: measured.
  * ADXL on the motor (S4): motor-shaft tone at 90 x output speed, aliased by
    the ~96.5 Hz ADXL clock, amplitude table measured at 40/60/80 %.
  * thermal: one housing node, C and R_th sized to the measured warm-up slope
    (~0.18 degC/min at ~1 W).
Assumptions that are NOT measured are marked ASSUMED; they decide fault
magnitudes, so synthetic detection rates depend on them.
"""
import math
import random
from bisect import bisect_right

DEVICE = 'SYNTH-0000-bench-sim-v1'
G = 9.81

CAL = dict(
    gear_ratio=90.0,             # 3960 x4 counts/rev / (11 PPR x 4) on the motor shaft
    encoder_cpr=3960.0,
    # supply current I_s = q + d*(a + b*rpm): exact fit to healthy-08 phase means
    q_a=0.030150, im_a=0.051925, im_b=0.00049369,
    idle_a=0.0030,               # driver idle draw at duty 0 (ASSUMED)
    # virtual encoder: rpm = c0 + c1*V + c2*V^2, V = d*V_bus
    speed=(4.69846, 6.21594, 0.23365),
    ke_v_per_rpm=0.0995,         # local slope of the speed curve
    r_arm_ohm=6.0,               # armature resistance (ASSUMED, typical 37 mm 12 V)
    gear_eff=0.6,                # gearbox efficiency (ASSUMED)
    tau_mech_s=0.08,             # speed time constant (ASSUMED)
    r_source_ohm=0.17,           # measured: 8.0-9.1 mV bus droop for +49 mA (40 -> 80 %)
    ina_current_lsb=24.414e-6,   # measured steps 24/25/48/49 uA
    ina_bus_lsb=1.25e-3,
    # INA noise in *supply* mA by duty (white, AR(0.6) low-frequency, spike prob, spike sd)
    # (window medians measured on S4: current_std 0.39 / 0.47 / 1.9 mA, dips at 80 %)
    ina_noise={40: (0.31, 0.20, 0.00, 0.0), 60: (0.37, 0.23, 0.01, 3.0), 80: (0.80, 0.30, 0.08, 5.5)},
    spike_down=0.8,
    bus_noise_v=0.0006,
    # thermal (housing node)
    heat_c_j_per_k=330.0, r_th_k_per_w=14.0, friction_tempco=0.004, warm_gain=(0.0, 0.04),
    warm_tau_s=300.0,
    # NTC: 10 k / B3950 low side, 10 k pull-up, 12-bit ADC (measured codes 1754-1940)
    ntc_r25=10000.0, ntc_beta=3950.0, ntc_rfix=10000.0, ntc_noise_codes=6.5,
    # BME280
    bme_t_noise=0.05, bme_p_noise=3.5, bme_h_noise=0.5, bme_motor_coupling=0.03,
    # ADXL345 on the motor (S4), raw counts (~256 LSB/g)
    adxl_rate_hz=96.5, adxl_lsb_per_g=256.0,
    adxl_gravity=(245.0, 7.0, 136.0),
    # motor-shaft tone amplitude [counts] vs motor-shaft frequency [Hz] (measured 64.6/99/138.5 Hz)
    adxl_tone_f=(0.0, 40.0, 64.6, 99.0, 138.5, 170.0),
    adxl_tone=((0.0, 1.5, 3.9, 37.6, 34.8, 30.0), (0.0, 1.2, 3.0, 17.5, 14.8, 13.0),
               (0.0, 2.4, 7.0, 15.0, 19.5, 18.0)),
    # 1x-output amplitude modulation per axis (real x kurtosis 2.45 at 60 %, a pure tone mix gives 2.1)
    adxl_tone_am=(0.5, 0.5, 0.15),
    # broadband sd [counts] vs output rpm (measured 43/66/92 rpm; 0 rpm = board noise floor)
    adxl_bb_rpm=(0.0, 43.0, 66.0, 92.3, 120.0),
    adxl_bb=((1.4, 11.0, 15.9, 25.6, 30.0), (1.4, 10.0, 18.1, 30.0, 35.0), (2.0, 3.8, 7.3, 10.6, 12.5)),
    adxl_bb_rho=(0.0, 0.0, 0.25),
    mount_mass_kg=1.0,           # effective moving mass of a taped motor (ASSUMED)
    mount_k_rot=2.0,             # N m / rad, rocking stiffness of the taped mount (ASSUMED)
    skin_c=34.0,                 # hand temperature for hand-contact heating
    # per-setup speed / no-load friction relative to the virtual-encoder curve.
    # S4 had no encoder: its speed comes from the ADXL motor-shaft tone (alias
    # peaks 30.1 / 4.3 / 42.1 Hz at 96.46 Hz -> 44.3 / 67.2 / 92.4 rpm).
    # S5 (S4 + encoder) uses the real S1 encoder speeds 43.06 / 66.07 / 92.25.
    setup_speed={'S4': {40: 1.049, 60: 1.026, 80: 1.007}, 'S5': {40: 1.019, 60: 1.009, 80: 1.006}},
    setup_friction={'S4': 1.025, 'S5': 1.025},   # S4 currents 2-4 % above S1 (measured)
    bus_ref_a=0.062,             # supply_v in scenarios = bus voltage seen at 40 % (~62 mA)
)


def interp(xs, ys, x):
    if x <= xs[0]:
        return ys[0]
    if x >= xs[-1]:
        return ys[-1]
    i = bisect_right(xs, x) - 1
    f = (x - xs[i]) / (xs[i + 1] - xs[i])
    return ys[i] + (ys[i + 1] - ys[i]) * f


def duty_table(table, duty):
    keys = sorted(table)
    cols = list(zip(*(table[k] for k in keys)))
    return [interp(keys, col, duty) for col in cols]


class AR1:
    def __init__(self, rng, rho, sd):
        self.rng, self.rho, self.sd, self.x = rng, rho, sd, 0.0

    def step(self, sd=None):
        sd = self.sd if sd is None else sd
        self.x = self.rho * self.x + math.sqrt(1 - self.rho ** 2) * self.rng.gauss(0, 1)
        return self.x * sd


def no_load_rpm(v_eff):
    c0, c1, c2 = CAL['speed']
    return max(0.0, c0 + c1 * v_eff + c2 * v_eff * v_eff) if v_eff > 0.8 else 0.0


def kt_output():
    """Output-shaft torque per motor amp [N m / A] incl. gearbox efficiency."""
    return CAL['ke_v_per_rpm'] * 60.0 / (2 * math.pi) * CAL['gear_eff']


class Bench:
    """One synthetic boot: continuous motor/thermal state, sensors with own clocks."""

    def __init__(self, day, seed):
        self.rng = rng = random.Random(seed)
        self.day = day
        self.boot = day['boot']
        env = day['environment']
        self.t = 0.0
        self.amb0 = env['ambient_c']
        self.amb_drift = env.get('ambient_drift_c_per_h', 0.0)
        self.amb_ar = AR1(rng, math.exp(-0.01 / 600.0), 0.12)
        self.rh0, self.p0 = env.get('humidity_pct', 35.0), env.get('pressure_pa', 89450.0)
        self.v_nom = self.source_v(env.get('supply_v', 12.68))
        self.setup = day.get('setup', 'S4')
        self.house = self.amb0 + env.get('motor_start_above_ambient_c', 0.0)
        self.ntc_offset = env.get('ntc_offset_c', rng.gauss(0.0, 0.4))
        self.friction_day = math.exp(rng.gauss(0.0, 0.03)) * CAL['setup_friction'].get(day.get('setup'), 1.0)
        self.speed_day = rng.gauss(1.0, 0.006)
        self.warm_gain = rng.uniform(*CAL['warm_gain'])
        self.run_s = 0.0
        self.rpm = 0.0
        self.theta_out = rng.uniform(0, 2 * math.pi)
        self.theta_m = 0.0
        self.gear_phase = rng.uniform(0, 2 * math.pi)
        self.hand = 0.0
        gx, gy, gz = CAL['adxl_gravity']
        tilt = [rng.gauss(0, 3.0) for _ in range(3)]
        self.gravity = (gx + tilt[0], gy + tilt[1], gz + tilt[2])
        self.tone_gain = [math.exp(rng.gauss(0, 0.15)) for _ in range(3)]
        self.bb_gain = [math.exp(rng.gauss(0, 0.10)) for _ in range(3)]
        self.tone_phase = [rng.uniform(0, 2 * math.pi) for _ in range(3)]
        self.am_phase = rng.uniform(0, 2 * math.pi)
        self.enc_jitter = AR1(rng, 0.98, 0.004)   # kinematic speed jitter seen by the encoder (tau ~0.5 s)
        self.bb_ar = [AR1(rng, r, 1.0) for r in CAL['adxl_bb_rho']]
        self.ina_lf = AR1(rng, 0.6, 1.0)
        self.slip = AR1(rng, 0.75 ** 0.1, 1.0)   # rho 0.75 per 100 ms (overload-02 ac1 0.6-0.7), stepped at 10 ms
        self.record = 0
        self.seq = {s: rng.randrange(1, 1 << 20) for s in (1, 2, 3, 4, 5)}
        self.next_t = {}
        self.enc_pos = 0.0
        self.enc_last = None
        self.ring = []          # loose-mount impacts: (t0, amplitude, axis weights)
        self.state = {}

    @staticmethod
    def source_v(bus_v):
        """Open-circuit source voltage for a bus reading taken at 40 % duty."""
        return bus_v + CAL['r_source_ohm'] * CAL['bus_ref_a']

    # ---- environment ------------------------------------------------------
    def ambient(self, faults):
        amb = self.amb0 + self.amb_drift * self.t / 3600.0 + self.amb_ar.x * 0.12
        step = faults.get('ambient_step')
        if step and self.session_t >= step['at_s']:
            k = 1 - math.exp(-(self.session_t - step['at_s']) / step.get('tau_s', 120.0))
            amb += step['delta_c'] * k
        return amb

    def supply_source(self, faults):
        sup = faults.get('supply') or {}
        v = self.source_v(sup['nominal_v']) if 'nominal_v' in sup else self.v_nom
        for start, dur in sup.get('dropouts', ()):
            if start <= self.session_t < start + dur:
                return sup.get('dropout_v', 0.15)
        return v

    # ---- motor step ---------------------------------------------------------
    def motor_step(self, dt, duty, faults):
        d = duty / 100.0
        v_src = self.supply_source(faults)
        load = faults.get('load') or {}
        torque = 0.0
        rpm_now = self.rpm
        if load and duty:
            slip_sd = load.get('stick_slip', 0.0)
            if rpm_now > 70:
                slip_sd *= max(0.35, 1 - (rpm_now - 70) / 35.0)
            drift = 1 + load.get('drift', 0.0) * math.sin(2 * math.pi * self.session_t / 45.0)
            # shaft runout modulates a rubbing contact once per turn (real overload-01/02: shaft-locked
            # 1x of ~20 % of the mean load current, p < 1e-8)
            runout = 1 + load.get('runout', 0.0) * math.sin(self.theta_out + self.gear_phase + 1.3)
            torque = max(0.0, load['torque_nm'] * drift * runout * (1 + slip_sd * self.slip.step()))
        released = load.get('release_s') is not None and self.session_t >= load['release_s']
        if released:
            torque = 0.0
        imb = faults.get('imbalance')
        t_imb = 0.0
        if imb and imb.get('shaft', 'horizontal') == 'horizontal':
            t_imb = imb['mass_g'] * 1e-3 * G * imb['radius_mm'] * 1e-3 * math.sin(self.theta_out)
        temp_f = 1 + CAL['friction_tempco'] * (27.0 - self.house)
        warm_f = 1 + self.warm_gain * math.exp(-self.run_s / CAL['warm_tau_s'])
        fric = self.friction_day * temp_f * warm_f
        d_im = (torque + t_imb) / kt_output()
        # supply estimate from the previous current for the bus droop
        i_s_prev = self.state.get('i_s', 0.0)
        v_bus = max(0.0, v_src - CAL['r_source_ohm'] * i_s_prev) if v_src > 1 else v_src
        v_eff = d * v_bus
        corr = CAL['setup_speed'].get(self.setup)
        n0 = no_load_rpm(v_eff) * self.speed_day * (interp((40, 60, 80), [corr[k] for k in (40, 60, 80)], duty)
                                                      if corr else 1.0)
        droop = CAL['r_arm_ohm'] / CAL['ke_v_per_rpm']
        target = max(0.0, n0 - droop * max(d_im, -0.5 * (CAL['im_a'] + CAL['im_b'] * n0)))
        if v_eff <= 0.8:
            target = 0.0
        self.rpm += (target - self.rpm) * min(1.0, dt / CAL['tau_mech_s'])
        im0 = (CAL['im_a'] + CAL['im_b'] * self.rpm) * fric if duty and v_bus > 1 else 0.0
        # back-EMF deficit during spin-up / after a dropout (inrush)
        inrush = max(0.0, (target - self.rpm)) * CAL['ke_v_per_rpm'] / CAL['r_arm_ohm']
        i_m = max(0.0, im0 + d_im + inrush) if duty and v_bus > 1 else 0.0
        if duty and v_bus > 1:
            i_s = CAL['q_a'] * fric + d * i_m
        else:
            i_s = CAL['idle_a'] if v_bus > 1 else 0.0
        v_bus = max(0.0, v_src - CAL['r_source_ohm'] * i_s) if v_src > 1 else v_src
        # kinematics
        w_out = self.rpm * 2 * math.pi / 60.0
        self.theta_out += w_out * dt
        self.theta_m += w_out * CAL['gear_ratio'] * dt
        enc = faults.get('encoder') or {}
        frac = 1.0
        if enc:
            mode = enc['mode']
            if mode == 'dead' or (mode == 'intermittent' and self.state.get('enc_off')):
                frac = 0.0
            elif mode == 'partial':
                frac = enc['fraction']
            if mode == 'intermittent' and self.rng.random() < dt / enc.get('mean_s', 4.0):
                self.state['enc_off'] = not self.state.get('enc_off')
        # gear transmission error: 0.9 % at 1x output + jitter (real S1 block std 0.33-0.6 rpm, ripple ~3.5 %)
        gear_mod = 1 + 0.009 * math.sin(self.theta_out + self.gear_phase) + self.enc_jitter.step()
        rate = w_out * gear_mod / (2 * math.pi) * CAL['encoder_cpr'] * frac
        self.enc_pos += rate * dt
        self.state['enc_rate'] = rate
        # thermal
        p_in = v_eff * i_m if duty and v_bus > 1 else 0.0
        p_heat = max(0.0, p_in - torque * w_out) + load.get('extra_heat_w', 0.0)
        cool = (faults.get('cooling') or {}).get('r_factor', 1.0)
        amb = self.ambient(faults)
        self.house += dt * (p_heat - (self.house - amb) / (CAL['r_th_k_per_w'] * cool)) / CAL['heat_c_j_per_k']
        hand = load.get('hand_heat', 0.0) if (load and duty and not released) else 0.0
        self.hand += dt * (hand * (CAL['skin_c'] - self.house) - self.hand) / 240.0
        if duty and v_bus > 1:
            self.run_s += dt
        self.amb_ar.step()
        self.state.update(i_s=i_s, i_m=i_m, v_bus=v_bus, duty=duty, amb=amb, torque=torque)

    # ---- sensors ------------------------------------------------------------
    def _emit(self, out, sensor, t_us, values, status=0):
        self.seq[sensor] = (self.seq[sensor] + 1) & 0xffffffff
        self.record += 1
        out.append(dict(boot=self.boot, record=self.record, sensor=sensor, flags=1, timestamp_us=t_us,
                        sequence=self.seq[sensor], status=status, raw_values=[0, 0, 0], values=values))

    def _stamp(self, t, jitter_ms):
        return int(math.floor(t * 1000.0) + jitter_ms) * 1000

    def adxl(self, out, t, faults, lag=0.0):
        """One ADXL sample at true time t; lag = seconds before the end of the current motor step."""
        rng = self.rng
        f_m = self.rpm * CAL['gear_ratio'] / 60.0
        w_out = self.rpm * 2 * math.pi / 60.0
        th_out = self.theta_out - w_out * lag
        th_m = self.theta_m - w_out * CAL['gear_ratio'] * lag
        loose = (faults.get('loose') or {}).get('severity', 0.0)
        vals = []
        imb = faults.get('imbalance')
        w = self.rpm * 2 * math.pi / 60.0
        a_imb = t_tilt = 0.0
        if imb:
            mr = imb['mass_g'] * 1e-3 * imb['radius_mm'] * 1e-3
            a_imb = mr * w * w / (CAL['mount_mass_kg'] * (1 - 0.7 * loose)) / G * CAL['adxl_lsb_per_g']
            if imb.get('shaft', 'horizontal') == 'horizontal':
                torque = mr * G * math.sin(th_out)
                t_tilt = torque / (CAL['mount_k_rot'] * (1 - 0.85 * loose)) * CAL['adxl_lsb_per_g']
        if loose and self.rpm > 5 and rng.random() < (4 + 25 * loose) * (self.rpm / 92.0) / CAL['adxl_rate_hz']:
            amp = rng.expovariate(1.0 / (25 * loose)) * (self.rpm / 92.0) ** 2
            self.ring.append((t, amp, [rng.uniform(0.3, 1) for _ in range(3)]))
        self.ring = [r for r in self.ring if t - r[0] < 0.08]
        for axis in range(3):
            tone = interp(CAL['adxl_tone_f'], CAL['adxl_tone'][axis], f_m) * self.tone_gain[axis]
            am = CAL['adxl_tone_am'][axis]
            tone *= (1 + 1.2 * loose) * (1 + am * math.sin(th_out + self.am_phase)) / math.sqrt(1 + am * am / 2)
            bb = interp(CAL['adxl_bb_rpm'], CAL['adxl_bb'][axis], self.rpm) * self.bb_gain[axis]
            bb *= 1 + 1.5 * loose
            v = self.gravity[axis] + tone * math.sin(th_m + self.tone_phase[axis])
            v += self.bb_ar[axis].step(bb)
            if axis == 0:
                v += a_imb * math.cos(th_out)
            elif axis == 2:
                v += a_imb * math.sin(th_out) + t_tilt
            for t0, amp, wts in self.ring:
                dt = t - t0
                v += amp * wts[axis] * math.exp(-dt / 0.015) * math.sin(2 * math.pi * 27.0 * dt)
            vals.append(int(round(v)))
        jitter = rng.choices((0, 1, -1, 2, -2, 3), (85, 6, 6, 1.5, 1.0, 0.5))[0]
        stamp = self._stamp(t, jitter)
        last = self.state.get('adxl_last', -1)
        if stamp <= last:
            stamp = last + 1000
        self.state['adxl_last'] = stamp
        self._emit(out, 1, stamp, dict(x_raw=vals[0], y_raw=vals[1], z_raw=vals[2]))

    def ina(self, out, t):
        rng, st = self.rng, self.state
        duty = st['duty']
        white, lf, p_spike, sd_spike = duty_table(CAL['ina_noise'], duty if duty else 40)
        if not duty:
            white, lf, p_spike = 0.05, 0.02, 0.0
        i = st['i_s'] + (rng.gauss(0, white) + self.ina_lf.step(lf)) * 1e-3
        if p_spike and rng.random() < p_spike:
            down = rng.random() < CAL['spike_down']
            i += (-abs(rng.gauss(0, sd_spike)) if down else abs(rng.gauss(0, 0.5 * sd_spike))) * 1e-3
        if st['v_bus'] < 1:
            i = rng.gauss(0, 0.05e-3)
        i = round(i / CAL['ina_current_lsb']) * CAL['ina_current_lsb']
        v = st['v_bus'] + rng.gauss(0, CAL['bus_noise_v'])
        v = round(round(max(0.0, v) / CAL['ina_bus_lsb']) * CAL['ina_bus_lsb'], 3)
        self._emit(out, 2, self._stamp(t, rng.choice((0, 0, 0, 1, -1))),
                   dict(current_a=round(i, 6), voltage_v=v, power_w=round(abs(i) * v, 3)))

    def ntc(self, out, t):
        rng = self.rng
        temp = self.house + self.ntc_offset + self.hand
        r = CAL['ntc_r25'] * math.exp(CAL['ntc_beta'] * (1 / (temp + 273.15) - 1 / 298.15))
        code = int(round(4095 * r / (r + CAL['ntc_rfix']) + rng.gauss(0, CAL['ntc_noise_codes'])))
        code = min(4094, max(1, code))
        r_meas = CAL['ntc_rfix'] * code / (4095 - code)
        t_meas = 1 / (1 / 298.15 + math.log(r_meas / CAL['ntc_r25']) / CAL['ntc_beta']) - 273.15
        self._emit(out, 3, self._stamp(t, rng.choice((0, 0, 1))),
                   dict(temperature_c=round(t_meas, 3), adc_code=code, resistance_ohm=int(round(r_meas))))

    def bme(self, out, t):
        rng, st = self.rng, self.state
        amb = st['amb'] + CAL['bme_motor_coupling'] * (self.house - st['amb'])
        rh = self.rh0 - 1.5 * (amb - self.amb0) + rng.gauss(0, CAL['bme_h_noise'])
        p = self.p0 + 40.0 * math.sin(2 * math.pi * self.t / 7200.0) + rng.gauss(0, CAL['bme_p_noise'])
        self._emit(out, 4, self._stamp(t, 0),
                   dict(temperature_c=round(amb + rng.gauss(0, CAL['bme_t_noise']), 2),
                        pressure_pa=int(round(p)), humidity_percent=round(max(5.0, min(95.0, rh)), 3)))

    def encoder(self, out, t, lag=0.0):
        stamp = self._stamp(t, self.rng.choice((0, 0, 1, -1)))
        rate = self.state.get('enc_rate', 0.0)
        pos = int(math.floor(self.enc_pos - rate * lag))
        rpm = 0.0
        if self.enc_last is not None:
            dt = 0.0515   # the firmware divides by its nominal interval
            rpm = (pos - self.enc_last) / dt * 60.0 / CAL['encoder_cpr']
        self.enc_last = pos
        self._emit(out, 5, stamp, dict(rpm=round(rpm, 3), position_counts=pos))

    # ---- driver -------------------------------------------------------------
    def idle(self, seconds, faults=None):
        """Advance motor-off time without sampling (thermal state continues)."""
        faults = faults or {}
        self.session_t = 0.0
        step = 1.0
        n = int(seconds / step)
        for _ in range(n):
            self.motor_step(step, 0, faults)
            self.t += step

    def run(self, phases, faults, encoder_present, pre_s=1.0, post_s=0.5):
        """Simulate phases [(duty, hold_s)]; return (samples, phase intervals in us)."""
        out, intervals = [], []
        dt = 0.01
        rates = {1: 1.0 / CAL['adxl_rate_hz'], 2: 0.1, 3: 0.2, 4: 1.0}
        if encoder_present:
            rates[5] = 0.0515
        start = self.t
        for s, period in rates.items():
            self.next_t[s] = self.t + self.rng.uniform(0, period)
        timeline, t_rel = [], pre_s
        for duty, hold in phases:
            timeline.append((start + t_rel, start + t_rel + hold, duty))
            intervals.append((duty, int((start + t_rel) * 1e6), int((start + t_rel + hold) * 1e6)))
            t_rel += hold
        end = start + t_rel + post_s
        self.session_start = start
        trace, k = [], 0
        while self.t < end:
            duty = next((d for a, b, d in timeline if a <= self.t < b), 0)
            self.session_t = self.t - start
            self.motor_step(dt, duty, faults)
            k += 1
            if k % 10 == 0:
                st = self.state
                trace.append((int(self.t * 1e6), self.rpm, st['torque'], self.house, st['v_bus'], st['amb']))
            t_next = self.t + dt
            for s, period in rates.items():
                while self.next_t[s] < t_next:
                    tt = self.next_t[s]
                    if s == 1:
                        self.adxl(out, tt, faults, t_next - tt)
                    elif s == 2:
                        self.ina(out, tt)
                    elif s == 3:
                        self.ntc(out, tt)
                    elif s == 4:
                        self.bme(out, tt)
                    else:
                        self.encoder(out, tt, t_next - tt)
                    jitter = period * (1 + self.rng.gauss(0, 0.002)) if s != 1 else period
                    self.next_t[s] += jitter
            self.t = t_next
        out.sort(key=lambda r: (r['timestamp_us'], r['sensor']))
        for i, r in enumerate(out):
            r['record'] = self.record - len(out) + i + 1
        self.trace = trace
        return out, intervals

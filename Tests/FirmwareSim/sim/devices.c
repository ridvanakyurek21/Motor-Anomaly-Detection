/* Board devices of the firmware simulator, at register level, as seen through I2C1 / ADC1 / TIM3:
 *   ADXL345 (0x53, alt 0x1D): registers, BW_RATE output data rate with oscillator tolerance (the bench part runs
 *           at ~96.5 Hz), 32-entry FIFO (bypass / FIFO / stream), DATA_READY / WATERMARK / OVERRUN, offsets,
 *           range + full resolution clipping.
 *   INA226  (0x40): CONFIG (reset, averaging, conversion times, triggered / continuous modes), CALIBRATION,
 *           SHUNT / BUS / CURRENT / POWER computed like the chip, MASK/ENABLE with CVRF / AFF / OVF (cleared by
 *           reading MASK), alert functions, manufacturer / die id.
 *   BME280  (0x76, alt 0x77): chip id, soft reset with NVM copy (im_update), calibration NVM, forced / normal
 *           mode with datasheet measurement time, raw ADC values obtained by inverting the Bosch compensation.
 *   NTC     on ADC1 channel 0 (10 k NTC low side, 10 k series, 3.0 V ratiometric), with noise.
 *   Encoder pulses into TIM3 (3960 counts / output revolution), healthy or broken.
 * Physical inputs: a feed from the supervisor (recorded bench data played at the commanded duty) or a small
 * internal plant (12 V supply, motor current ~ duty, vibration at the shaft and rotor frequency, warm-up).
 * Fault injection per device: NACK, flaky NACK, SCL stretching, data corruption; SDA stuck low; NTC open/short. */
#define _GNU_SOURCE
#include <math.h>
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "cpu.h"
#include "mcu.h"

static pthread_mutex_t dm = PTHREAD_RECURSIVE_MUTEX_INITIALIZER_NP;
static uint64_t rnd = 0x853c49e6748fea9bULL;
static double urand(void)
{
    rnd ^= rnd << 13;
    rnd ^= rnd >> 7;
    rnd ^= rnd << 17;
    return (double)(rnd >> 11) / 9007199254740992.0;
}
static double nrand(void)
{
    double u = urand() + 1e-12, v = urand();
    return sqrt(-2 * log(u)) * cos(2 * M_PI * v);
}

enum
{
    F_OK,
    F_NACK,
    F_STRETCH,
    F_FLAKY,
    F_CORRUPT
};
typedef struct
{
    int mode;
    double p;
    unsigned long nacks, corrupted;
} Fault;

static bool feed_mode;
static bool i2c_trace;
static int sda_low; /* 0 free, 1 slave holds SDA mid-byte (released by 9 SCL clocks), 2 hard short */
static int scl_pulses;

/* ---------------------------------------------------------------------------------- motor state ---- */
static int32_t m_duty;
static bool m_en, m_brake;
static double m_speed;   /* output shaft rpm (signed) */
static double m_temp_c = 24.0, m_amb_c = 23.5;
static uint64_t m_last_ns;

static void plant(uint64_t now)
{
    if (!m_last_ns)
        m_last_ns = now;
    double dt = (double)(now - m_last_ns) / 1e9;
    if (dt <= 0)
        return;
    m_last_ns = now;
    double target = m_en ? 110.0 * (double)m_duty / 10000.0 : 0.0;
    if (m_brake)
        target = 0;
    double tau = m_en ? 0.15 : 0.6; /* coasting stops slower */
    m_speed += (target - m_speed) * (1 - exp(-dt / tau));
    double heat = fabs(m_speed) / 110.0;
    double t_eq = m_amb_c + 18.0 * heat * heat + 4.0 * heat;
    m_temp_c += (t_eq - m_temp_c) * (1 - exp(-dt / 600.0));
}

void dev_motor(int32_t duty, bool en, bool brake, uint64_t now)
{
    pthread_mutex_lock(&dm);
    plant(now);
    m_duty = duty;
    m_en = en;
    m_brake = brake;
    pthread_mutex_unlock(&dm);
}

/* ------------------------------------------------------------------------------------- encoder ---- */
static int enc_mode; /* 0 ok, 1 broken (no pulses), 2 glitches */
static bool enc_override;
static double enc_rpm_override;
static uint64_t enc_last;

double dev_encoder_delta(uint64_t now)
{
    pthread_mutex_lock(&dm);
    double d = 0;
    if (enc_last)
    {
        double dt = (double)(now - enc_last) / 1e9;
        double rpm = enc_override ? enc_rpm_override : m_speed;
        if (enc_mode == 0)
            d = rpm / 60.0 * 3960.0 * dt;
        else if (enc_mode == 2 && urand() < dt * 2.0)
            d = (urand() - 0.5) * 4000.0;
    }
    enc_last = now;
    pthread_mutex_unlock(&dm);
    return d;
}

/* ------------------------------------------------------------------------------------- ADXL345 ---- */
static struct
{
    uint8_t addr, reg[64], ptr;
    int16_t fifo[32][3];
    int head, count;
    int16_t data[3]; /* bypass-mode data registers */
    bool overrun, dready;
    uint64_t next_ns;
    double tol;
    int16_t q[1024][3];
    int qh, qt;
    unsigned feed_skips; /* feed mode: recorded values skipped because the feeder ran ahead */
    int16_t last_in[3];
    bool have_in, frozen;
    Fault f;
    unsigned long produced, lost;
} ax = {.addr = 0x53, .tol = -0.035};

static void adxl_reset(void)
{
    memset(ax.reg, 0, sizeof ax.reg);
    ax.reg[0x00] = 0xE5;
    ax.reg[0x2C] = 0x0A;
    ax.reg[0x30] = 0x02;
    ax.head = ax.count = 0;
    ax.overrun = ax.dready = false;
    ax.next_ns = 0;
}

static double adxl_period_ns(void)
{
    unsigned code = ax.reg[0x2C] & 0xFU;
    double odr = 3200.0 / (double)(1U << (15U - code));
    return 1e9 / (odr * (1.0 + ax.tol));
}

static void adxl_input(double out[3], uint64_t now)
{
    if (feed_mode)
    {
        if (ax.qh - ax.qt > 24) /* feeder ahead of the sensor clock (feeder stall): skip ONE value, not a burst */
        {
            ax.qt++;
            ++ax.feed_skips;
        }
        if (ax.qt != ax.qh)
        {
            memcpy(ax.last_in, ax.q[ax.qt % 1024], sizeof ax.last_in);
            ax.qt++;
            ax.have_in = true;
        }
        for (int i = 0; i < 3; ++i)
            out[i] = ax.have_in ? ax.last_in[i] : (i == 2 ? 256.0 : 0.0);
        return;
    }
    double t = (double)now / 1e9;
    double shaft = fabs(m_speed) / 60.0, rotor = shaft * 90.0;
    double a = fabs(m_speed) / 110.0;
    out[0] = 3.0 + 6.0 * a * sin(2 * M_PI * shaft * t) + 4.0 * a * sin(2 * M_PI * rotor * t) + 1.2 * nrand();
    out[1] = -4.0 + 5.0 * a * cos(2 * M_PI * shaft * t) + 3.0 * a * sin(2 * M_PI * rotor * t + 1) + 1.2 * nrand();
    out[2] = 252.0 + 3.0 * a * sin(2 * M_PI * rotor * t + 2) + 1.5 * nrand();
}

static void adxl_sample(uint64_t now)
{
    double g[3];
    adxl_input(g, now);
    uint8_t fmt = ax.reg[0x31];
    unsigned range = fmt & 3U;
    int16_t s[3];
    for (int i = 0; i < 3; ++i)
    {
        double v = g[i] + (double)(int8_t)ax.reg[0x1E + i] * 4.0; /* 15.6 mg/LSB offsets */
        double lim;
        if (fmt & 0x08)
            lim = 512.0 * (1U << range); /* full resolution: 3.9 mg/LSB */
        else
        {
            v /= (double)(1U << range);
            lim = 512.0;
        }
        v = round(v);
        if (v > lim - 1)
            v = lim - 1;
        if (v < -lim)
            v = -lim;
        s[i] = (int16_t)v;
    }
    if (ax.frozen && ax.produced)
        memcpy(s, ax.data, sizeof s);
    ++ax.produced;
    memcpy(ax.data, s, sizeof s);
    ax.dready = true;
    unsigned mode = ax.reg[0x38] >> 6;
    if (mode == 0)
        return;
    if (ax.count == 32)
    {
        if (mode == 1) /* FIFO mode: stops collecting when full */
        {
            ax.overrun = true;
            ++ax.lost;
            return;
        }
        ax.head = (ax.head + 1) % 32; /* stream / trigger: oldest overwritten */
        --ax.count;
        ax.overrun = true;
        ++ax.lost;
    }
    memcpy(ax.fifo[(ax.head + ax.count) % 32], s, sizeof s);
    ++ax.count;
}

static uint8_t adxl_int_source(void)
{
    unsigned mode = ax.reg[0x38] >> 6, wm = ax.reg[0x38] & 0x1FU;
    uint8_t v = 0;
    if (mode == 0 ? ax.dready : ax.count > 0)
        v |= 0x80;
    if (mode != 0 && ax.count >= (int)wm && wm)
        v |= 0x02;
    if (ax.overrun)
        v |= 0x01;
    return v;
}

static uint8_t adxl_read_reg(uint8_t r, bool *data_read)
{
    if (r >= 0x32 && r <= 0x37)
    {
        *data_read = true;
        unsigned mode = ax.reg[0x38] >> 6;
        const int16_t *s = mode && ax.count ? ax.fifo[ax.head] : ax.data;
        int16_t v = s[(r - 0x32) / 2];
        return (r & 1) ? (uint8_t)((uint16_t)v >> 8) : (uint8_t)v;
    }
    if (r == 0x30)
        return adxl_int_source();
    if (r == 0x39)
        return (uint8_t)(ax.count & 0x3F);
    return r < 64 ? ax.reg[r] : 0;
}

static void adxl_write_reg(uint8_t r, uint8_t v)
{
    if (r <= 0x1C || r == 0x30 || (r >= 0x32 && r <= 0x37) || r >= 0x39)
        return; /* read-only / reserved */
    uint8_t old = ax.reg[r];
    ax.reg[r] = v;
    if (r == 0x38 && (v >> 6) == 0)
    {
        ax.count = 0;
        ax.head = 0;
    }
    if (r == 0x2D && (v & 0x08) && !(old & 0x08))
        ax.next_ns = 0; /* first sample one period (+1.1 ms) after entering measurement */
}

/* --------------------------------------------------------------------------------------- INA226 ---- */
static struct
{
    uint8_t addr, ptr;
    uint16_t config, cal, mask, limit;
    int16_t shunt, current;
    uint16_t bus, power;
    bool converting, cvrf, aff, ovf;
    uint64_t done_ns;
    double ua, mv;
    bool have_in;
    double shunt_ohm;
    Fault f;
    unsigned long conversions;
} in = {.addr = 0x40, .shunt_ohm = 0.1};

static const uint16_t ina_avg[8] = {1, 4, 16, 64, 128, 256, 512, 1024};
static const uint16_t ina_ct[8] = {140, 204, 332, 588, 1100, 2116, 4156, 8244};

static void ina_reset(void)
{
    in.config = 0x4127;
    in.cal = in.mask = in.limit = 0;
    in.shunt = in.current = 0;
    in.bus = in.power = 0;
    in.converting = in.cvrf = in.aff = in.ovf = false;
}

static uint64_t ina_conv_ns(void)
{
    unsigned mode = in.config & 7U, avg = ina_avg[(in.config >> 9) & 7U];
    unsigned bct = ina_ct[(in.config >> 6) & 7U], sct = ina_ct[(in.config >> 3) & 7U];
    double us = 0;
    if (mode & 1U)
        us += sct;
    if (mode & 2U)
        us += bct;
    return (uint64_t)(us * avg * 1000.0);
}

static void ina_start(uint64_t now)
{
    unsigned mode = in.config & 7U;
    in.cvrf = false;
    if (mode == 0 || mode == 4)
    {
        in.converting = false;
        return;
    }
    in.converting = true;
    in.done_ns = now + ina_conv_ns();
}

/* Feed mode: recorded INA values stamped on arrival; a conversion takes the value interpolated at a CONSTANT
 * delay behind it.  Using simply the newest value would add an age of 0..100 ms that drifts with the beat of the
 * recorded and the simulated 10 Hz clocks: a varying current/vibration timing error that smears the order-1x
 * (imbalance) test, which a real board does not have. */
#define INA_FEED_DELAY_NS 150000000ULL
static struct
{
    uint64_t t[64];
    double ua[64], mv[64];
    unsigned n; /* total pushed */
} inq;
static uint64_t ina_now_ns;

static void ina_feed(double ua, double mv)
{
    unsigned k = inq.n % 64U;
    inq.t[k] = sim_now_ns();
    inq.ua[k] = ua;
    inq.mv[k] = mv;
    inq.n++;
}

static bool ina_feed_value(uint64_t now, double *ua, double *mv)
{
    if (!inq.n)
        return false;
    uint64_t target = now > INA_FEED_DELAY_NS ? now - INA_FEED_DELAY_NS : 0;
    unsigned first = inq.n > 64U ? inq.n - 64U : 0U;
    unsigned newest = inq.n - 1U;
    if (target >= inq.t[newest % 64U]) /* feeder late: hold the newest */
    {
        *ua = inq.ua[newest % 64U];
        *mv = inq.mv[newest % 64U];
        return true;
    }
    for (unsigned i = newest; i > first; --i)
    {
        unsigned b = i % 64U, a = (i - 1U) % 64U;
        if (inq.t[a] <= target)
        {
            double span = (double)(inq.t[b] - inq.t[a]);
            double f = span > 0 ? (double)(target - inq.t[a]) / span : 1.0;
            *ua = inq.ua[a] + (inq.ua[b] - inq.ua[a]) * f;
            *mv = inq.mv[a] + (inq.mv[b] - inq.mv[a]) * f;
            return true;
        }
    }
    *ua = inq.ua[first % 64U];
    *mv = inq.mv[first % 64U];
    return true;
}

static void ina_inputs(double *ua, double *mv)
{
    if (feed_mode && ina_feed_value(ina_now_ns, ua, mv))
        return;
    if (feed_mode && in.have_in)
    {
        *ua = in.ua;
        *mv = in.mv;
        return;
    }
    double a = fabs((double)m_duty) / 10000.0;
    double i = m_en ? (0.02 + 0.30 * a + 0.05 * a * sin((double)m_last_ns / 1e9 * 2 * M_PI * 1.83 * a)) : 0.004;
    i += 0.002 * nrand();
    *ua = i * 1e6;
    *mv = 12050.0 - 350.0 * i + 4.0 * nrand();
}

static void ina_complete(void)
{
    double ua, mv;
    ina_inputs(&ua, &mv);
    unsigned mode = in.config & 7U;
    in.ovf = false;
    if (mode & 1U)
    {
        double sh = round(ua * 1e-6 * in.shunt_ohm / 2.5e-6 + 0.6 * nrand());
        if (sh > 32767)
            sh = 32767;
        if (sh < -32768)
            sh = -32768;
        in.shunt = (int16_t)sh;
    }
    if (mode & 2U)
    {
        double b = round(mv / 1.25 + 0.6 * nrand());
        in.bus = (uint16_t)(b < 0 ? 0 : b > 0x7FFF ? 0x7FFF : b);
    }
    long cur = (long)in.shunt * (long)in.cal / 2048L;
    if (cur > 32767 || cur < -32768)
    {
        in.ovf = true;
        cur = cur > 0 ? 32767 : -32768;
    }
    in.current = (int16_t)cur;
    unsigned long pw = (unsigned long)labs(cur) * in.bus / 20000UL;
    if (pw > 0xFFFF)
    {
        in.ovf = true;
        pw = 0xFFFF;
    }
    in.power = (uint16_t)pw;
    in.cvrf = true;
    ++in.conversions;
    /* alert functions (MASK bits 15..10: SOL SUL BOL BUL POL CNVR) */
    uint16_t fn = in.mask & 0xFC00U;
    bool alert = false;
    if (fn & 0x8000U)
        alert = in.shunt > (int16_t)in.limit;
    else if (fn & 0x4000U)
        alert = in.shunt < (int16_t)in.limit;
    else if (fn & 0x2000U)
        alert = in.bus > in.limit;
    else if (fn & 0x1000U)
        alert = in.bus < in.limit;
    else if (fn & 0x0800U)
        alert = in.power > in.limit;
    else if (fn & 0x0400U)
        alert = true;
    if (alert)
        in.aff = true;
}

static uint16_t ina_read16(uint8_t r)
{
    switch (r)
    {
    case 0:
        return in.config;
    case 1:
        return (uint16_t)in.shunt;
    case 2:
        return in.bus;
    case 3:
        return in.power;
    case 4:
        return (uint16_t)in.current;
    case 5:
        return in.cal;
    case 6:
    {
        uint16_t v = (uint16_t)((in.mask & 0xFC03U) | (in.aff ? 0x10U : 0) | (in.cvrf ? 0x08U : 0) |
                                (in.ovf ? 0x04U : 0));
        in.cvrf = false; /* cleared by reading MASK/ENABLE */
        if (!(in.mask & 1U))
            in.aff = false; /* transparent mode */
        else
            in.aff = false; /* latch mode: cleared by reading too */
        return v;
    }
    case 7:
        return in.limit;
    case 0xFE:
        return 0x5449;
    case 0xFF:
        return 0x2260;
    default:
        return 0xFFFF;
    }
}

static void ina_write16(uint8_t r, uint16_t v, uint64_t now)
{
    switch (r)
    {
    case 0:
        if (v & 0x8000U)
        {
            ina_reset();
            return;
        }
        in.config = (uint16_t)((v & 0x0FFFU) | 0x4000U);
        ina_start(now);
        break;
    case 5:
        in.cal = v & 0x7FFFU;
        break;
    case 6:
        in.mask = v & 0xFC03U;
        break;
    case 7:
        in.limit = v;
        break;
    default:
        break; /* read-only */
    }
}

/* --------------------------------------------------------------------------------------- BME280 ---- */
static struct
{
    uint8_t addr, ptr, reg[256];
    bool measuring;
    uint64_t done_ns, nvm_until, next_normal;
    double t_c, p_pa, rh;
    bool have_in;
    Fault f;
    unsigned long measurements;
} bm = {.addr = 0x76, .t_c = 23.5, .p_pa = 100650.0, .rh = 41.0};

/* calibration of a real BME280 part (plausible NVM values) */
static const uint16_t T1 = 28485;
static const int16_t T2 = 26735, T3 = 50;
static const uint16_t P1 = 36738;
static const int16_t P2 = -10635, P3 = 3024, P4 = 7174, P5 = -102, P6 = -7, P7 = 9900, P8 = -10230, P9 = 4285;
static const uint8_t H1 = 75, H3 = 0;
static const int16_t H2 = 363, H4 = 309, H5 = 50;
static const int8_t H6 = 30;

static double comp_t(int32_t adc, double *t_fine)
{
    double v1 = ((double)adc / 16384.0 - (double)T1 / 1024.0) * (double)T2;
    double v2 = ((double)adc / 131072.0 - (double)T1 / 8192.0);
    v2 = v2 * v2 * (double)T3;
    *t_fine = v1 + v2;
    return (v1 + v2) / 5120.0;
}

static double comp_p(int32_t adc, double t_fine)
{
    double v1 = t_fine / 2.0 - 64000.0;
    double v2 = v1 * v1 * (double)P6 / 32768.0;
    v2 = v2 + v1 * (double)P5 * 2.0;
    v2 = v2 / 4.0 + (double)P4 * 65536.0;
    v1 = ((double)P3 * v1 * v1 / 524288.0 + (double)P2 * v1) / 524288.0;
    v1 = (1.0 + v1 / 32768.0) * (double)P1;
    if (v1 == 0.0)
        return 0;
    double p = 1048576.0 - (double)adc;
    p = (p - v2 / 4096.0) * 6250.0 / v1;
    v1 = (double)P9 * p * p / 2147483648.0;
    v2 = p * (double)P8 / 32768.0;
    return p + (v1 + v2 + (double)P7) / 16.0;
}

static double comp_h(int32_t adc, double t_fine)
{
    double h = t_fine - 76800.0;
    h = ((double)adc - ((double)H4 * 64.0 + (double)H5 / 16384.0 * h)) *
        ((double)H2 / 65536.0 * (1.0 + (double)H6 / 67108864.0 * h * (1.0 + (double)H3 / 67108864.0 * h)));
    h = h * (1.0 - (double)H1 * h / 524288.0);
    return h;
}

static int32_t invert(double target, int32_t lo, int32_t hi, bool increasing, double (*f)(int32_t, double),
                      double tf)
{
    while (lo < hi)
    {
        int32_t mid = lo + (hi - lo) / 2;
        double v = f(mid, tf);
        if (increasing ? v < target : v > target)
            lo = mid + 1;
        else
            hi = mid;
    }
    return lo;
}

static double comp_t_wrap(int32_t adc, double unused)
{
    (void)unused;
    double tf;
    return comp_t(adc, &tf);
}

static void bme_nvm(void)
{
    uint8_t *r = bm.reg;
    memset(r, 0, sizeof bm.reg);
    r[0xD0] = 0x60;
    uint16_t tp[12] = {T1, (uint16_t)T2, (uint16_t)T3, P1, (uint16_t)P2, (uint16_t)P3,
                       (uint16_t)P4, (uint16_t)P5, (uint16_t)P6, (uint16_t)P7, (uint16_t)P8, (uint16_t)P9};
    for (int i = 0; i < 12; ++i)
    {
        r[0x88 + 2 * i] = (uint8_t)tp[i];
        r[0x89 + 2 * i] = (uint8_t)(tp[i] >> 8);
    }
    r[0xA1] = H1;
    r[0xE1] = (uint8_t)H2;
    r[0xE2] = (uint8_t)((uint16_t)H2 >> 8);
    r[0xE3] = H3;
    r[0xE4] = (uint8_t)(H4 >> 4);
    r[0xE5] = (uint8_t)((H4 & 0x0F) | ((H5 & 0x0F) << 4));
    r[0xE6] = (uint8_t)(H5 >> 4);
    r[0xE7] = (uint8_t)H6;
    r[0xF7] = 0x80; /* reset values: skipped / not measured */
    r[0xFA] = 0x80;
    r[0xFD] = 0x80;
}

static double os_mult(unsigned code)
{
    static const double m[8] = {0, 1, 2, 4, 8, 16, 16, 16};
    return m[code & 7U];
}

static uint64_t bme_meas_ns(void)
{
    double t = os_mult(bm.reg[0xF4] >> 5), p = os_mult(bm.reg[0xF4] >> 2), h = os_mult(bm.reg[0xF2]);
    double ms = 1.25 + 2.3 * t + (p ? 2.3 * p + 0.575 : 0) + (h ? 2.3 * h + 0.575 : 0);
    return (uint64_t)(ms * 1e6);
}

static void bme_inputs(double *t, double *p, double *h)
{
    if (feed_mode && bm.have_in)
    {
        *t = bm.t_c;
        *p = bm.p_pa;
        *h = bm.rh;
        return;
    }
    *t = m_amb_c + 0.3 * (m_temp_c - m_amb_c) + 0.01 * nrand();
    *p = 100650.0 + 1.5 * nrand();
    *h = 41.0 - 0.4 * (m_temp_c - m_amb_c) + 0.05 * nrand();
}

static void bme_complete(void)
{
    double t, p, h, tf;
    bme_inputs(&t, &p, &h);
    unsigned ot = bm.reg[0xF4] >> 5, op = (bm.reg[0xF4] >> 2) & 7U, oh = bm.reg[0xF2] & 7U;
    int32_t at = invert(t, 0, (1 << 20) - 1, true, comp_t_wrap, 0);
    comp_t(at, &tf);
    int32_t ap = invert(p, 0, (1 << 20) - 1, false, comp_p, tf);
    int32_t ah = invert(h, 0, 65535, true, comp_h, tf);
    if (!ot)
        at = 0x80000;
    if (!op)
        ap = 0x80000;
    if (!oh)
        ah = 0x8000;
    bm.reg[0xF7] = (uint8_t)(ap >> 12);
    bm.reg[0xF8] = (uint8_t)(ap >> 4);
    bm.reg[0xF9] = (uint8_t)((ap & 0xF) << 4);
    bm.reg[0xFA] = (uint8_t)(at >> 12);
    bm.reg[0xFB] = (uint8_t)(at >> 4);
    bm.reg[0xFC] = (uint8_t)((at & 0xF) << 4);
    bm.reg[0xFD] = (uint8_t)(ah >> 8);
    bm.reg[0xFE] = (uint8_t)ah;
    ++bm.measurements;
}

static void bme_write_reg(uint8_t r, uint8_t v, uint64_t now)
{
    if (r == 0xE0)
    {
        if (v == 0xB6)
        {
            bme_nvm();
            bm.measuring = false;
            bm.nvm_until = now + 2000000ULL; /* NVM copy after reset, ~2 ms */
        }
        return;
    }
    if (r == 0xF2)
        bm.reg[0xF2] = v & 7U; /* takes effect with the next CTRL_MEAS write */
    else if (r == 0xF5)
        bm.reg[0xF5] = v & 0xFDU;
    else if (r == 0xF4)
    {
        bm.reg[0xF4] = v;
        unsigned mode = v & 3U;
        if (mode == 1 || mode == 2)
        {
            bm.measuring = true;
            bm.done_ns = now + bme_meas_ns();
        }
        else if (mode == 3)
            bm.next_normal = now;
    }
}

static uint8_t bme_read_reg(uint8_t r, uint64_t now)
{
    if (r == 0xF3)
        return (uint8_t)((bm.measuring ? 0x08 : 0) | (now < bm.nvm_until ? 0x01 : 0));
    return bm.reg[r];
}

static void bme_tick(uint64_t now)
{
    unsigned mode = bm.reg[0xF4] & 3U;
    if (bm.measuring && now >= bm.done_ns)
    {
        bme_complete();
        bm.measuring = false;
        if (mode == 1 || mode == 2)
            bm.reg[0xF4] &= ~3U; /* back to sleep */
    }
    if (mode == 3 && !bm.measuring && now >= bm.next_normal)
    {
        static const double sb[8] = {0.5, 62.5, 125, 250, 500, 1000, 10, 20};
        bm.measuring = true;
        bm.done_ns = now + bme_meas_ns();
        bm.next_normal = bm.done_ns + (uint64_t)(sb[bm.reg[0xF5] >> 5] * 1e6);
    }
}

/* ---------------------------------------------------------------------------------------- NTC ------ */
static int ntc_mode; /* 0 ok, 1 open, 2 short */
static double ntc_code_in = -1;

uint16_t dev_adc(unsigned channel)
{
    pthread_mutex_lock(&dm);
    double code = 0;
    if (channel == 0)
    {
        if (ntc_mode == 1)
            code = 4095;
        else if (ntc_mode == 2)
            code = 0;
        else
        {
            if (feed_mode && ntc_code_in >= 0)
                code = ntc_code_in; /* recorded code already carries the bench noise */
            else
            {
                double tk = m_temp_c + 273.15;
                double r = 10000.0 * exp(3950.0 * (1.0 / tk - 1.0 / 298.15));
                code = 4095.0 * r / (r + 10000.0) + 2.0 * nrand();
            }
        }
    }
    else if (channel == 17)
        code = 1490; /* VREFINT */
    pthread_mutex_unlock(&dm);
    long c = lround(code);
    return (uint16_t)(c < 0 ? 0 : c > 4095 ? 4095 : c);
}

/* -------------------------------------------------------------------------------------- I2C bus ---- */
static Fault *fault_of(uint8_t a7)
{
    if (a7 == ax.addr)
        return &ax.f;
    if (a7 == in.addr)
        return &in.f;
    if (a7 == bm.addr)
        return &bm.f;
    return NULL;
}

int dev_i2c_address(uint8_t a7, bool read)
{
    (void)read;
    pthread_mutex_lock(&dm);
    Fault *f = fault_of(a7);
    int r = 0;
    if (!f || sda_low)
        r = 1;
    else if (f->mode == F_NACK || (f->mode == F_FLAKY && urand() < f->p))
        r = 1;
    else if (f->mode == F_STRETCH)
        r = 2;
    if (r == 1 && f)
        ++f->nacks;
    pthread_mutex_unlock(&dm);
    return r;
}

static uint8_t corrupt(Fault *f, uint8_t b)
{
    if (f->mode == F_CORRUPT && urand() < f->p)
    {
        ++f->corrupted;
        return (uint8_t)(b ^ (1U << (unsigned)(urand() * 8)));
    }
    return b;
}

void dev_i2c_write(uint8_t a7, const uint8_t *data, uint16_t n)
{
    if (!n)
        return;
    pthread_mutex_lock(&dm);
    uint64_t now = sim_now_ns();
    Fault *f = fault_of(a7);
    uint8_t buf[300];
    for (uint16_t i = 0; i < n && i < sizeof buf; ++i)
        buf[i] = f ? corrupt(f, data[i]) : data[i];
    if (i2c_trace)
    {
        fprintf(stderr, "[I2C] W %02x:", a7);
        for (uint16_t i = 0; i < n; ++i)
            fprintf(stderr, " %02x", buf[i]);
        fprintf(stderr, "\n");
    }
    if (a7 == ax.addr)
    {
        ax.ptr = buf[0];
        for (uint16_t i = 1; i < n; ++i)
            adxl_write_reg((uint8_t)(ax.ptr + i - 1), buf[i]);
    }
    else if (a7 == in.addr)
    {
        in.ptr = buf[0];
        if (n >= 3)
            ina_write16(in.ptr, (uint16_t)((buf[1] << 8) | buf[2]), now);
    }
    else if (a7 == bm.addr)
    {
        bm.ptr = buf[0];
        if (n >= 2)
            bme_write_reg(buf[0], buf[1], now); /* (register, value) pairs */
        for (uint16_t i = 2; i + 1 < n; i += 2)
            bme_write_reg(buf[i], buf[i + 1], now);
    }
    pthread_mutex_unlock(&dm);
}

void dev_i2c_read(uint8_t a7, uint8_t *data, uint16_t n)
{
    pthread_mutex_lock(&dm);
    uint64_t now = sim_now_ns();
    Fault *f = fault_of(a7);
    if (a7 == ax.addr)
    {
        bool data_read = false;
        for (uint16_t i = 0; i < n; ++i)
            data[i] = adxl_read_reg((uint8_t)(ax.ptr + i), &data_read);
        ax.ptr = (uint8_t)(ax.ptr + n);
        if (data_read)
        {
            unsigned mode = ax.reg[0x38] >> 6;
            if (mode && ax.count)
            {
                ax.head = (ax.head + 1) % 32;
                --ax.count;
            }
            ax.dready = false;
            ax.overrun = false;
        }
    }
    else if (a7 == in.addr)
    {
        uint16_t v = ina_read16(in.ptr);
        for (uint16_t i = 0; i < n; ++i)
            data[i] = (i & 1) ? (uint8_t)v : (uint8_t)(v >> 8);
    }
    else if (a7 == bm.addr)
    {
        for (uint16_t i = 0; i < n; ++i)
            data[i] = bme_read_reg((uint8_t)(bm.ptr + i), now);
        bm.ptr = (uint8_t)(bm.ptr + n);
    }
    else
        memset(data, 0xFF, n);
    if (f)
        for (uint16_t i = 0; i < n; ++i)
            data[i] = corrupt(f, data[i]);
    if (i2c_trace)
    {
        fprintf(stderr, "[I2C] R %02x:", a7);
        for (uint16_t i = 0; i < n; ++i)
            fprintf(stderr, " %02x", data[i]);
        fprintf(stderr, "\n");
    }
    pthread_mutex_unlock(&dm);
}

bool dev_i2c_sda_stuck(void)
{
    return sda_low != 0;
}

void dev_i2c_scl_pulse(void)
{
    pthread_mutex_lock(&dm);
    if (sda_low == 1 && ++scl_pulses >= 9)
    {
        sda_low = 0;
        scl_pulses = 0;
    }
    pthread_mutex_unlock(&dm);
}

/* ------------------------------------------------------------------------------------------ tick --- */
void dev_tick(uint64_t now)
{
    pthread_mutex_lock(&dm);
    plant(now);
    if (ax.reg[0x2D] & 0x08)
    {
        double per = adxl_period_ns();
        if (!ax.next_ns)
            ax.next_ns = now + (uint64_t)per + 1100000ULL;
        int guard = 0;
        while (now >= ax.next_ns && guard++ < 64)
        {
            adxl_sample(ax.next_ns);
            ax.next_ns += (uint64_t)per;
        }
        if (guard >= 64)
            ax.next_ns = now + (uint64_t)per;
    }
    if (in.converting && now >= in.done_ns)
    {
        ina_now_ns = now;
        ina_complete();
        unsigned mode = in.config & 7U;
        if (mode >= 5)
            in.done_ns = now + ina_conv_ns();
        else
            in.converting = false;
    }
    bme_tick(now);
    pthread_mutex_unlock(&dm);
}

void dev_init(void)
{
    const char *s = getenv("FWSIM_SEED");
    rnd ^= s ? strtoull(s, NULL, 0) * 0x9E3779B97F4A7C15ULL : (uint64_t)sim_now_ns();
    if (!rnd)
        rnd = 1;
    i2c_trace = getenv("FWSIM_I2C_TRACE") != NULL;
    adxl_reset();
    ina_reset();
    bme_nvm();
}

/* --------------------------------------------------------------------------------------- control --- */
static Fault *named(const char *n)
{
    if (!strcmp(n, "adxl"))
        return &ax.f;
    if (!strcmp(n, "ina"))
        return &in.f;
    if (!strcmp(n, "bme"))
        return &bm.f;
    return NULL;
}

bool dev_control(const char *line)
{
    char a[32] = "", b[32] = "";
    double x = 0, y = 0, z = 0;
    bool ok = true;
    pthread_mutex_lock(&dm);
    if (line[0] == 'A' && line[1] == ' ' && sscanf(line + 2, "%lf %lf %lf", &x, &y, &z) == 3)
    {
        if (ax.qh - ax.qt < 1024)
        {
            int16_t *q = ax.q[ax.qh % 1024];
            q[0] = (int16_t)x;
            q[1] = (int16_t)y;
            q[2] = (int16_t)z;
            ax.qh++;
        }
        else
            ++ax.lost;
    }
    else if (line[0] == 'I' && line[1] == ' ' && sscanf(line + 2, "%lf %lf", &x, &y) == 2)
    {
        in.ua = x;
        in.mv = y;
        in.have_in = true;
        ina_feed(x, y);
    }
    else if (line[0] == 'N' && line[1] == ' ' && sscanf(line + 2, "%lf", &x) == 1)
        ntc_code_in = x;
    else if (line[0] == 'B' && line[1] == ' ' && sscanf(line + 2, "%lf %lf %lf", &x, &y, &z) == 3)
    {
        bm.t_c = x / 1000.0;
        bm.p_pa = y;
        bm.rh = z / 1000.0;
        bm.have_in = true;
    }
    else if (sscanf(line, "plant %31s", a) == 1)
        feed_mode = !strcmp(a, "feed");
    else if (sscanf(line, "fault %31s %31s %lf", a, b, &x) >= 2 && named(a))
    {
        Fault *f = named(a);
        f->p = x;
        f->mode = !strcmp(b, "nack") ? F_NACK : !strcmp(b, "stretch") ? F_STRETCH
                : !strcmp(b, "flaky") ? F_FLAKY : !strcmp(b, "corrupt") ? F_CORRUPT : F_OK;
        if (!strcmp(a, "adxl"))
            ax.frozen = !strcmp(b, "frozen");
    }
    else if (sscanf(line, "sda %lf", &x) == 1)
    {
        sda_low = (int)x;
        scl_pulses = 0;
    }
    else if (sscanf(line, "ntc %31s", a) == 1)
        ntc_mode = !strcmp(a, "open") ? 1 : !strcmp(a, "short") ? 2 : 0;
    else if (sscanf(line, "enc %31s", a) == 1)
        enc_mode = !strcmp(a, "broken") ? 1 : !strcmp(a, "glitch") ? 2 : 0;
    else if (sscanf(line, "E %lf", &x) == 1)
    {
        enc_override = true;
        enc_rpm_override = x;
    }
    else if (sscanf(line, "adxl_tol %lf", &x) == 1)
        ax.tol = x;
    else if (sscanf(line, "addr %31s %lf", a, &x) == 2)
    {
        if (!strcmp(a, "adxl"))
            ax.addr = (uint8_t)x;
        else if (!strcmp(a, "bme"))
            bm.addr = (uint8_t)x;
        else
            ok = false;
    }
    else if (sscanf(line, "ambient %lf", &x) == 1)
        m_amb_c = x;
    else if (!strcmp(line, "devstats"))
    {
        mcu_report("DEV adxl produced=%lu lost=%lu fifo=%d nacks=%lu corrupt=%lu skips=%u queue=%d | ina conv=%lu "
                   "nacks=%lu | bme meas=%lu nacks=%lu | speed=%.1f temp=%.2f",
                   ax.produced, ax.lost, ax.count, ax.f.nacks, ax.f.corrupted, ax.feed_skips, ax.qh - ax.qt, in.conversions, in.f.nacks,
                   bm.measurements, bm.f.nacks, m_speed, m_temp_c);
    }
    else
        ok = false;
    pthread_mutex_unlock(&dm);
    return ok;
}

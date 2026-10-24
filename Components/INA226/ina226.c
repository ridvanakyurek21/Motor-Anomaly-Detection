#include "ina226.h"
#include <math.h>
#include <stddef.h>
#include <limits.h>
#define REG_CONFIG 0x00U
#define REG_SHUNT 0x01U
#define REG_BUS 0x02U
#define REG_POWER 0x03U
#define REG_CURRENT 0x04U
#define REG_CAL 0x05U
#define REG_MASK 0x06U
#define REG_LIMIT 0x07U
#define MASK_WRITABLE 0xFC03U
static const uint16_t averages[8] = {1, 4, 16, 64, 128, 256, 512, 1024};
static const uint16_t times_us[8] = {140, 204, 332, 588, 1100, 2116, 4156, 8244};

static int32_t signed16(uint16_t n)
{
    return n < 32768U ? (int32_t)n : (int32_t)n - 65536;
}

void INA226_GetDefaultConfig(INA226_Config_t *c)
{
    if (!c)
        return;
    INA226_Config_t d = {0};
    d.shunt_ohms = 0.1;
    d.max_expected_current_a = 0.8;
    d.averaging = INA226_AVG_16;
    d.bus_time = INA226_CT_1100US;
    d.shunt_time = INA226_CT_1100US;
    *c = d;
}

INA226_Status_t INA226_ComputeScaling(const INA226_Config_t *c, INA226_Scaling_t *out)
{
    if (!c || !out)
        return INA226_ERROR_NULL;
    if (!isfinite(c->shunt_ohms) || c->shunt_ohms <= 0.0 || !isfinite(c->max_expected_current_a) ||
        c->max_expected_current_a <= 0.0 || !isfinite(c->max_expected_current_a * c->shunt_ohms) ||
        c->max_expected_current_a * c->shunt_ohms > 0.0819175 || (unsigned)c->averaging > 7U ||
        (unsigned)c->bus_time > 7U || (unsigned)c->shunt_time > 7U || (unsigned)c->alert > 5U ||
        c->alert_active_high > 1U || c->alert_latched > 1U || c->alert_conversion_ready > 1U)
        return INA226_ERROR_PARAM;
    /* 32767 ensures positive expected full scale is representable too. */
    double cal = floor((0.00512 * 32767.0) / (c->max_expected_current_a * c->shunt_ohms));
    /* Hardware has 15 calibration bits; smaller expected ranges use max CAL. */
    if (cal > 32767.0)
        cal = 32767.0;
    if (!isfinite(cal) || cal < 1.0 || cal > 32767.0)
        return INA226_ERROR_PARAM;
    INA226_Scaling_t s = {0};
    s.calibration = (uint16_t)cal;
    /* Use actual integer CAL, not the pre-rounding requested LSB. */
    s.current_lsb_a = 0.00512 / ((double)s.calibration * c->shunt_ohms);
    s.power_lsb_w = 25.0 * s.current_lsb_a;
    if (!isfinite(s.power_lsb_w) || !isfinite(s.power_lsb_w * 65535.0) ||
        !isfinite(s.current_lsb_a * 32768.0 * 81.91875) || s.current_lsb_a <= 0.0)
        return INA226_ERROR_PARAM;
    s.config_register = (uint16_t)(0x4000U | ((unsigned)c->averaging << 9U) |
                                   ((unsigned)c->bus_time << 6U) | ((unsigned)c->shunt_time << 3U));
    s.nominal_conversion_us = (uint32_t)averages[c->averaging] *
                              ((uint32_t)times_us[c->bus_time] + (uint32_t)times_us[c->shunt_time]);
    /* 25% margin exceeds ADC +10% timing spec; +2ms for wakeup/tick quantization. */
    s.conversion_timeout_ms = (s.nominal_conversion_us * 5U + 3999U) / 4000U + 2U;
    static const uint16_t alert_bits[6] = {0, 0x8000, 0x4000, 0x2000, 0x1000, 0x0800};
    s.mask_register = (uint16_t)(alert_bits[c->alert] | (c->alert_conversion_ready ? 0x0400U : 0U) |
                                 (c->alert_active_high ? 2U : 0U) | (c->alert_latched ? 1U : 0U));
    if (c->alert != INA226_ALERT_NONE)
    {
        if (!isfinite(c->alert_limit))
            return INA226_ERROR_PARAM;
        double raw;
        if (c->alert == INA226_ALERT_SHUNT_OVER || c->alert == INA226_ALERT_SHUNT_UNDER)
        {
            if (c->alert_limit < -0.08192 || c->alert_limit > 0.0819175)
                return INA226_ERROR_PARAM;
            raw = round(c->alert_limit / 0.0000025);
            int32_t n = (int32_t)raw;
            s.alert_limit_register = (uint16_t)(n < 0 ? n + 65536 : n);
        }
        else if (c->alert == INA226_ALERT_BUS_OVER || c->alert == INA226_ALERT_BUS_UNDER)
        {
            if (c->alert_limit < 0.0 || c->alert_limit > 36.0)
                return INA226_ERROR_PARAM;
            s.alert_limit_register = (uint16_t)round(c->alert_limit / 0.00125);
        }
        else
        {
            raw = round(c->alert_limit / s.power_lsb_w);
            if (!isfinite(raw) || c->alert_limit < 0.0 || raw > 65535.0)
                return INA226_ERROR_PARAM;
            s.alert_limit_register = (uint16_t)raw;
        }
    }
    *out = s;
    return INA226_OK;
}

static INA226_Status_t decode(const INA226_Config_t *c, const INA226_Scaling_t *s,
                              const INA226_Raw_t *r, INA226_Data_t *out)
{
    if (r->mask & INA226_FLAG_OVERFLOW)
        return INA226_ERROR_OVERFLOW;
    INA226_Data_t d = {0};
    d.raw = *r;
    d.shunt_voltage_v = (double)signed16(r->shunt) * 0.0000025;
    d.bus_voltage_v = (double)r->bus * 0.00125;
    d.current_a = (double)signed16(r->current) * s->current_lsb_a;
    d.power_w = (double)r->power * s->power_lsb_w;
    d.signed_vi_w = d.bus_voltage_v * d.current_a;
    if (r->shunt == 0x7FFFU || r->shunt == 0x8000U)
        d.warnings |= INA226_WARNING_SHUNT_RAIL;
    if (r->current == 0x7FFFU || r->current == 0x8000U)
        d.warnings |= INA226_WARNING_CURRENT_RAIL;
    if (r->bus > 28800U)
        d.warnings |= INA226_WARNING_BUS_RANGE;
    if (fabs(d.current_a) > c->max_expected_current_a)
        d.warnings |= INA226_WARNING_EXPECTED_CURRENT;
    d.within_measurement_range = (uint8_t)((d.warnings & 7U) == 0U);
    *out = d;
    return INA226_OK;
}

INA226_Status_t INA226_Decode(const INA226_Config_t *c, const INA226_Raw_t *r, INA226_Data_t *out)
{
    if (!c || !r || !out)
        return INA226_ERROR_NULL;
    INA226_Scaling_t s;
    INA226_Status_t status = INA226_ComputeScaling(c, &s);
    return status == INA226_OK ? decode(c, &s, r, out) : status;
}

static INA226_Status_t read16(INA226_Handle_t *h, uint8_t reg, uint16_t *out)
{
    uint8_t b[2];
    INA226_Status_t s =
        h->bus.read(h->bus.context, h->address, reg, b, 2U, INA226_TRANSFER_TIMEOUT_MS);
    if (s == INA226_OK)
        *out = (uint16_t)(((uint16_t)b[0] << 8U) | b[1]);
    return s;
}

static INA226_Status_t write16(INA226_Handle_t *h, uint8_t reg, uint16_t value)
{
    uint8_t b[2] = {(uint8_t)(value >> 8U), (uint8_t)value};
    return h->bus.write(h->bus.context, h->address, reg, b, 2U, INA226_TRANSFER_TIMEOUT_MS);
}

static INA226_Status_t verify(INA226_Handle_t *h, uint8_t reg, uint16_t expected, uint16_t mask)
{
    uint16_t n;
    INA226_Status_t s = read16(h, reg, &n);
    if (s != INA226_OK)
        return s;
    if ((n & mask) != (expected & mask))
    {
        h->initialized = 0U;
        h->pending = 0U;
        return INA226_ERROR_VERIFY;
    }
    return INA226_OK;
}

static INA226_Status_t writeverify(INA226_Handle_t *h, uint8_t reg, uint16_t n, uint16_t mask)
{
    INA226_Status_t s = write16(h, reg, n);
    return s == INA226_OK ? verify(h, reg, n, mask) : s;
}

static INA226_Status_t apply(INA226_Handle_t *h, const INA226_Config_t *c,
                             const INA226_Scaling_t *s)
{
    h->initialized = 0U;
    h->pending = 0U;
    h->ready = 0U;
    INA226_Status_t st = writeverify(h, REG_CONFIG, s->config_register, 0xFFFFU);
    if (st != INA226_OK)
        return st;
    st = writeverify(h, REG_CAL, s->calibration, 0xFFFFU);
    if (st != INA226_OK)
        return st;
    st = writeverify(h, REG_LIMIT, s->alert_limit_register, 0xFFFFU);
    if (st != INA226_OK)
        return st;
    st = writeverify(h, REG_MASK, s->mask_register, MASK_WRITABLE);
    if (st != INA226_OK)
        return st;
    h->config = *c;
    h->scaling = *s;
    h->observed_flags = 0U;
    h->initialized = 1U;
    return INA226_OK;
}

INA226_Status_t INA226_InitWithBus(INA226_Handle_t *h, const INA226_Bus_t *bus, uint8_t address,
                                   const INA226_Config_t *c)
{
    if (!h || !bus || !c)
        return INA226_ERROR_NULL;
    if (!bus->read || !bus->write || !bus->get_tick || !bus->delay_ms || address < 0x40U ||
        address > 0x4FU)
        return INA226_ERROR_PARAM;
    INA226_Scaling_t scaling;
    INA226_Status_t s = INA226_ComputeScaling(c, &scaling);
    if (s != INA226_OK)
        return s;
    /* Local copies permit reinitializing with &h->bus / &h->config. */
    INA226_Bus_t b = *bus;
    INA226_Config_t cfg = *c;
    h->initialized = 0U;
    h->pending = 0U;
    h->ready = 0U;
    h->bus = b;
    h->address = address;
    uint16_t id;
    s = read16(h, 0xFEU, &id);
    if (s != INA226_OK)
        return s;
    if (id != 0x5449U)
        return INA226_ERROR_ID;
    s = read16(h, 0xFFU, &id);
    if (s != INA226_OK)
        return s;
    if ((id & 0xFFF0U) != 0x2260U)
        return INA226_ERROR_ID;
    return apply(h, &cfg, &scaling);
}

INA226_Status_t INA226_Configure(INA226_Handle_t *h, const INA226_Config_t *c)
{
    if (!h || !c)
        return INA226_ERROR_NULL;
    if (!h->initialized)
        return INA226_ERROR_NOT_INITIALIZED;
    if (h->pending)
        return INA226_ERROR_BUSY;
    INA226_Scaling_t s;
    INA226_Status_t st = INA226_ComputeScaling(c, &s);
    if (st != INA226_OK)
        return st;
    INA226_Config_t copy = *c;
    return apply(h, &copy, &s);
}

static INA226_Status_t check_settings(INA226_Handle_t *h)
{
    /* Ignore MODE only here: shutdown or last trigger is allowed before Start. */
    INA226_Status_t s = verify(h, REG_CONFIG, h->scaling.config_register, 0xFFF8U);
    if (s != INA226_OK)
        return s;
    return verify(h, REG_CAL, h->scaling.calibration, 0xFFFFU);
}

INA226_Status_t INA226_StartConversion(INA226_Handle_t *h)
{
    if (!h)
        return INA226_ERROR_NULL;
    if (!h->initialized)
        return INA226_ERROR_NOT_INITIALIZED;
    if (h->pending)
        return INA226_ERROR_BUSY;
    INA226_Status_t s = check_settings(h);
    if (s != INA226_OK)
        return s;
    s = write16(h, REG_CONFIG, (uint16_t)(h->scaling.config_register | 3U));
    /* Failed writes may have reached device. No pending result is exposed. */
    if (s != INA226_OK)
    {
        h->initialized = 0U;
        return s;
    }
    h->started_ms = h->bus.get_tick(h->bus.context);
    h->observed_flags = 0U;
    h->ready = 0U;
    h->pending = 1U;
    return INA226_OK;
}

INA226_Status_t INA226_PollRead(INA226_Handle_t *h, INA226_Data_t *out)
{
    if (!h || !out)
        return INA226_ERROR_NULL;
    if (!h->initialized)
        return INA226_ERROR_NOT_INITIALIZED;
    if (!h->pending)
        return INA226_ERROR_NOT_READY;
    INA226_Status_t s;
    if (!h->ready)
    {
        uint16_t mask;
        s = read16(h, REG_MASK, &mask);
        if (s != INA226_OK)
            return s;
        h->observed_flags |= (uint16_t)(mask & INA226_FLAG_ALERT);
        if ((mask & MASK_WRITABLE) != h->scaling.mask_register)
        {
            h->initialized = 0U;
            h->pending = 0U;
            return INA226_ERROR_VERIFY;
        }
        if (!(mask & INA226_FLAG_READY))
        {
            if ((uint32_t)(h->bus.get_tick(h->bus.context) - h->started_ms) >=
                h->scaling.conversion_timeout_ms)
            {
                h->pending = 0U;
                return INA226_ERROR_TIMEOUT;
            }
            return INA226_ERROR_NOT_READY;
        }
        if (mask & INA226_FLAG_OVERFLOW)
        {
            h->pending = 0U;
            return INA226_ERROR_OVERFLOW;
        }
        h->observed_flags |= INA226_FLAG_READY;
        h->ready = 1U;
    }
    s = check_settings(h);
    if (s != INA226_OK)
        return s;
    s = verify(h, REG_CONFIG, (uint16_t)(h->scaling.config_register | 3U), 0xFFFFU);
    if (s != INA226_OK)
        return s;
    INA226_Raw_t raw = {0};
    raw.mask = (uint16_t)(h->scaling.mask_register | h->observed_flags);
    s = read16(h, REG_SHUNT, &raw.shunt);
    if (s != INA226_OK)
        return s;
    s = read16(h, REG_BUS, &raw.bus);
    if (s != INA226_OK)
        return s;
    s = read16(h, REG_CURRENT, &raw.current);
    if (s != INA226_OK)
        return s;
    s = read16(h, REG_POWER, &raw.power);
    if (s != INA226_OK)
        return s;
    s = check_settings(h);
    if (s != INA226_OK)
        return s;
    s = decode(&h->config, &h->scaling, &raw, out);
    if (s == INA226_OK)
    {
        h->pending = 0U;
        h->ready = 0U;
    }
    return s;
}

INA226_Status_t INA226_Cancel(INA226_Handle_t *h)
{
    if (!h)
        return INA226_ERROR_NULL;
    if (!h->initialized)
        return INA226_ERROR_NOT_INITIALIZED;
    INA226_Status_t s = writeverify(h, REG_CONFIG, h->scaling.config_register, 0xFFFFU);
    h->pending = 0U;
    h->ready = 0U;
    if (s != INA226_OK)
        h->initialized = 0U;
    return s;
}

INA226_Status_t INA226_ReadData(INA226_Handle_t *h, INA226_Data_t *out)
{
    if (!out)
        return INA226_ERROR_NULL;
    INA226_Status_t s = INA226_StartConversion(h);
    if (s != INA226_OK)
        return s;
    do
    {
        s = INA226_PollRead(h, out);
        if (s == INA226_ERROR_NOT_READY)
            h->bus.delay_ms(h->bus.context, 1U);
    } while (s == INA226_ERROR_NOT_READY);
    /* On bus error retain pending/ready to permit PollRead retry or Cancel. */
    return s;
}

const char *INA226_StatusString(INA226_Status_t s)
{
    switch (s)
    {
    case INA226_OK:
        return "OK";
    case INA226_ERROR_NULL:
        return "NULL_POINTER";
    case INA226_ERROR_PARAM:
        return "INVALID_PARAM";
    case INA226_ERROR_NOT_INITIALIZED:
        return "NOT_INITIALIZED";
    case INA226_ERROR_ID:
        return "WRONG_DEVICE_ID";
    case INA226_ERROR_I2C:
        return "I2C_ERROR";
    case INA226_ERROR_TIMEOUT:
        return "TIMEOUT";
    case INA226_ERROR_BUSY:
        return "BUSY";
    case INA226_ERROR_VERIFY:
        return "REGISTER_MISMATCH";
    case INA226_ERROR_NOT_READY:
        return "NOT_READY";
    case INA226_ERROR_OVERFLOW:
        return "MATH_OVERFLOW";
    default:
        return "UNKNOWN";
    }
}

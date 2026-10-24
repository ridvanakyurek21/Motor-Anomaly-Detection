#include "ina226_stm32.h"
#include <assert.h>
#include <float.h>
#include <math.h>
#include <stdio.h>
#include <string.h>

typedef struct
{
    uint16_t regs[256];
    uint32_t tick, complete_ms;
    unsigned ops, fail_op, corrupt_op;
    uint8_t address, converting, never_ready;
    HAL_StatusTypeDef fail_status;
} Fake;

static Fake *clock_device;
static unsigned fault_cases;

static void reset(Fake *f)
{
    memset(f, 0, sizeof *f);
    f->regs[0xFE] = 0x5449;
    f->regs[0xFF] = 0x2261;
    f->regs[0] = 0x4127;
    f->address = 0x40;
    f->complete_ms = 3;
    f->fail_status = HAL_ERROR;
}

static int fail(Fake *f)
{
    f->ops++;
    return f->fail_op && f->ops == f->fail_op;
}

uint32_t HAL_GetTick(void)
{
    return clock_device->tick;
}

void HAL_Delay(uint32_t ms)
{
    clock_device->tick += ms;
}

HAL_StatusTypeDef HAL_I2C_Mem_Read(I2C_HandleTypeDef *i, uint16_t addr, uint16_t reg, uint16_t size,
                                   uint8_t *data, uint16_t n, uint32_t timeout)
{
    Fake *f = i->user;
    assert(addr == ((uint16_t)f->address << 1U));
    assert(size == I2C_MEMADD_SIZE_8BIT && n == 2U && timeout == 100U && reg < 256U);
    if (fail(f))
        return f->fail_status;
    if (reg == 6U && f->converting && !f->never_ready && f->tick >= f->complete_ms)
    {
        f->regs[6] |= INA226_FLAG_READY;
        f->converting = 0;
    }
    uint16_t v = f->regs[reg];
    if (f->corrupt_op && f->ops == f->corrupt_op)
        v ^= 0x400U;
    data[0] = (uint8_t)(v >> 8U);
    data[1] = (uint8_t)v;
    if (reg == 6U)
        f->regs[6] &= (uint16_t)~0x18U;
    return HAL_OK;
}

HAL_StatusTypeDef HAL_I2C_Mem_Write(I2C_HandleTypeDef *i, uint16_t addr, uint16_t reg,
                                    uint16_t size, uint8_t *data, uint16_t n, uint32_t timeout)
{
    Fake *f = i->user;
    assert(addr == ((uint16_t)f->address << 1U));
    assert(size == I2C_MEMADD_SIZE_8BIT && n == 2U && timeout == 100U);
    assert(reg == 0U || reg == 5U || reg == 6U || reg == 7U);
    if (fail(f))
        return f->fail_status;
    uint16_t v = (uint16_t)(((uint16_t)data[0] << 8U) | data[1]);
    f->regs[reg] = v;
    if (reg == 0U)
    {
        f->converting = (uint8_t)((v & 7U) == 3U);
        if (f->converting)
            f->regs[6] &= (uint16_t)~8U;
    }
    return HAL_OK;
}

static I2C_HandleTypeDef i2c(Fake *f)
{
    I2C_HandleTypeDef i = {{400000U, I2C_ADDRESSINGMODE_7BIT}, f};
    return i;
}

static void init(Fake *f, I2C_HandleTypeDef *i, INA226_Handle_t *h, INA226_Config_t *c)
{
    reset(f);
    *i = i2c(f);
    clock_device = f;
    memset(h, 0, sizeof *h);
    INA226_GetDefaultConfig(c);
    assert(INA226_STM32_Init(h, i, 0x40, c) == INA226_OK);
    assert(h->initialized && f->regs[5] == 2097U && f->regs[0] == 0x4520U);
}

static void near(double a, long double b)
{
    assert(fabsl((long double)a - b) <= 1e-12L * (1.0L + fabsl(b)));
}

static void numeric(void)
{
    INA226_Config_t c;
    INA226_GetDefaultConfig(&c);
    unsigned cases = 0;
    for (unsigned variant = 0; variant < 2U; variant++)
    {
        c.shunt_ohms = variant ? 0.01 : 0.1;
        c.max_expected_current_a = variant ? 8.0 : 0.8;
        INA226_Scaling_t s;
        assert(INA226_ComputeScaling(&c, &s) == INA226_OK);
        assert(s.calibration == 2097U);
        for (uint32_t n = 0; n < 65536U; n++)
        {
            uint16_t current = (uint16_t)((n * 25173U + 13849U) & 65535U);
            INA226_Raw_t r = {(uint16_t)n, (uint16_t)(n / 2U), current, (uint16_t)(65535U - n), 8};
            INA226_Data_t d;
            assert(INA226_Decode(&c, &r, &d) == INA226_OK);
            int32_t signed_shunt = n < 32768U ? (int32_t)n : (int32_t)n - 65536;
            int32_t signed_current = current < 32768U ? (int32_t)current : (int32_t)current - 65536;
            long double lsb = 0.00512L / ((long double)s.calibration * (long double)c.shunt_ohms);
            near(d.shunt_voltage_v, (long double)signed_shunt / 400000.0L);
            near(d.bus_voltage_v, (long double)r.bus / 800.0L);
            near(d.current_a, (long double)signed_current * lsb);
            near(d.power_w, (long double)r.power * 25.0L * lsb);
            near(d.signed_vi_w, (long double)r.bus / 800.0L * (long double)signed_current * lsb);
            assert(d.within_measurement_range == ((d.warnings & 7U) == 0U));
            cases++;
        }
    }
    printf("Numeric: %u raw-code cases, R100 and R010, signed/full-range: PASS\n", cases);
}

static void config_tests(void)
{
    INA226_Config_t c;
    INA226_GetDefaultConfig(&c);
    INA226_Scaling_t s;
    static const uint32_t us[8] = {140, 204, 332, 588, 1100, 2116, 4156, 8244};
    static const uint32_t avg[8] = {1, 4, 16, 64, 128, 256, 512, 1024};
    for (unsigned a = 0; a < 8U; a++)
        for (unsigned b = 0; b < 8U; b++)
            for (unsigned sh = 0; sh < 8U; sh++)
            {
                c.averaging = (INA226_Average_t)a;
                c.bus_time = (INA226_ConversionTime_t)b;
                c.shunt_time = (INA226_ConversionTime_t)sh;
                assert(INA226_ComputeScaling(&c, &s) == INA226_OK);
                assert(s.config_register == (0x4000U | (a << 9U) | (b << 6U) | (sh << 3U)));
                assert(s.nominal_conversion_us == avg[a] * (us[b] + us[sh]));
                assert(s.conversion_timeout_ms >= s.nominal_conversion_us / 1000U + 2U);
            }
    INA226_GetDefaultConfig(&c);
    c.alert = INA226_ALERT_SHUNT_UNDER;
    c.alert_limit = -0.01;
    assert(INA226_ComputeScaling(&c, &s) == INA226_OK && s.alert_limit_register == 61536U &&
           s.mask_register == 0x4000U);
    c.alert = INA226_ALERT_BUS_OVER;
    c.alert_limit = 12.0;
    c.alert_latched = 1;
    c.alert_active_high = 1;
    c.alert_conversion_ready = 1;
    assert(INA226_ComputeScaling(&c, &s) == INA226_OK && s.alert_limit_register == 9600U &&
           s.mask_register == 0x2403U);
    c.alert = INA226_ALERT_POWER_OVER;
    c.alert_limit = 1.0;
    assert(INA226_ComputeScaling(&c, &s) == INA226_OK);
    near((double)s.alert_limit_register, roundl(1.0L / (25.0L * 0.00512L / (2097.0L * 0.1L))));
    INA226_GetDefaultConfig(&c);
    double bad[] = {0.0, -1.0, NAN, INFINITY, DBL_MAX, DBL_MIN};
    for (unsigned n = 0; n < 6U; n++)
    {
        INA226_Config_t x = c;
        x.shunt_ohms = bad[n];
        if (n == 5U)
            assert(INA226_ComputeScaling(&x, &s) == INA226_OK);
        else
            assert(INA226_ComputeScaling(&x, &s) == INA226_ERROR_PARAM);
        x = c;
        x.max_expected_current_a = bad[n];
        if (n == 5U)
            assert(INA226_ComputeScaling(&x, &s) == INA226_OK && s.calibration == 32767U);
        else
            assert(INA226_ComputeScaling(&x, &s) == INA226_ERROR_PARAM);
    }
    c.max_expected_current_a = 1.0;
    assert(INA226_ComputeScaling(&c, &s) == INA226_ERROR_PARAM);
    INA226_GetDefaultConfig(&c);
    c.averaging = (INA226_Average_t)-1;
    assert(INA226_ComputeScaling(&c, &s) == INA226_ERROR_PARAM);
    INA226_GetDefaultConfig(&c);
    c.alert = INA226_ALERT_BUS_UNDER;
    c.alert_limit = 36.001;
    assert(INA226_ComputeScaling(&c, &s) == INA226_ERROR_PARAM);
    c.alert = INA226_ALERT_SHUNT_OVER;
    c.alert_limit = 0.082;
    assert(INA226_ComputeScaling(&c, &s) == INA226_ERROR_PARAM);
    c.alert = INA226_ALERT_POWER_OVER;
    c.alert_limit = DBL_MAX;
    assert(INA226_ComputeScaling(&c, &s) == INA226_ERROR_PARAM);
    puts("512 timing configurations, calibration validation and alert encodings: PASS");
}

static void scaling_sweep(void)
{
    unsigned cases = 0;
    for (unsigned resistor = 1; resistor <= 40U; resistor++)
    {
        INA226_Config_t c;
        INA226_GetDefaultConfig(&c);
        c.shunt_ohms = (double)resistor / 1000.0;
        for (unsigned step = 1; step <= 1000U; step++)
        {
            long double drop = (long double)step * 0.00008L;
            c.max_expected_current_a = (double)(drop / (long double)c.shunt_ohms);
            INA226_Scaling_t s;
            assert(INA226_ComputeScaling(&c, &s) == INA226_OK);
            long double ref =
                floorl((0.00512L * 32767.0L) /
                       ((long double)c.max_expected_current_a * (long double)c.shunt_ohms));
            if (ref > 32767.0L)
                ref = 32767.0L;
            /* Stay away from floating integer boundaries for the integer CAL oracle. */
            long double unrounded =
                0.00512L * 32767.0L /
                ((long double)c.max_expected_current_a * (long double)c.shunt_ohms);
            if (fabsl(unrounded - roundl(unrounded)) > 1e-8L || ref == 32767.0L)
                assert(s.calibration == (uint16_t)ref);
            near(s.current_lsb_a,
                 0.00512L / ((long double)s.calibration * (long double)c.shunt_ohms));
            assert(s.current_lsb_a * 32767.0 >= c.max_expected_current_a * (1.0 - 1e-12));
            cases++;
        }
    }
    printf("Calibration sweep: %u resistor/range combinations: PASS\n", cases);
}

static void lifecycle(void)
{
    Fake f;
    I2C_HandleTypeDef i;
    INA226_Handle_t h;
    INA226_Config_t c;
    INA226_Data_t d, unchanged;
    init(&f, &i, &h, &c);
    f.regs[1] = 4000;
    f.regs[2] = 9600;
    f.regs[4] = 4095;
    f.regs[3] = 1965;
    assert(INA226_ReadData(&h, &d) == INA226_OK);
    near(d.bus_voltage_v, 12);
    near(d.shunt_voltage_v, 0.01L);
    assert(!h.pending);
    assert(INA226_PollRead(&h, &d) == INA226_ERROR_NOT_READY);
    assert(INA226_StartConversion(&h) == INA226_OK);
    assert(INA226_StartConversion(&h) == INA226_ERROR_BUSY);
    assert(INA226_Configure(&h, &c) == INA226_ERROR_BUSY);
    assert(INA226_Cancel(&h) == INA226_OK && !h.pending && (f.regs[0] & 7U) == 0U);
    /* Conversion ready consumed, then data read fails: retry via ready latch. */
    assert(INA226_StartConversion(&h) == INA226_OK);
    f.fail_op = f.ops + 6U;
    assert(INA226_PollRead(&h, &d) == INA226_ERROR_I2C && h.ready && h.pending);
    f.fail_op = 0;
    assert(INA226_PollRead(&h, &d) == INA226_OK);
    /* Fresh calibration mismatch invalidates stale scaling. */
    f.regs[5] = 0;
    assert(INA226_StartConversion(&h) == INA226_ERROR_VERIFY && !h.initialized);
    assert(INA226_ReadData(&h, &d) == INA226_ERROR_NOT_INITIALIZED);
    init(&f, &i, &h, &c);
    f.never_ready = 1;
    f.tick = UINT32_MAX - 10U;
    memset(&d, 0xA5, sizeof d);
    memcpy(&unchanged, &d, sizeof d);
    assert(INA226_ReadData(&h, &d) == INA226_ERROR_TIMEOUT && !h.pending);
    assert(memcmp(&d, &unchanged, sizeof d) == 0);
    init(&f, &i, &h, &c);
    f.tick = 100;
    f.regs[6] |= 4U;
    assert(INA226_ReadData(&h, &d) == INA226_ERROR_OVERFLOW && !h.pending);
    init(&f, &i, &h, &c);
    f.regs[6] = 4; /* old OVF, no new result yet */
    assert(INA226_StartConversion(&h) == INA226_OK);
    assert(INA226_PollRead(&h, &d) == INA226_ERROR_NOT_READY);
    f.regs[6] = 0;
    f.tick = 10;
    assert(INA226_PollRead(&h, &d) == INA226_OK);
    /* ID and addressing */
    for (unsigned addr = 0x40U; addr <= 0x4FU; addr++)
    {
        reset(&f);
        i = i2c(&f);
        clock_device = &f;
        f.address = (uint8_t)addr;
        assert(INA226_STM32_Init(&h, &i, (uint8_t)addr, &c) == INA226_OK);
    }
    reset(&f);
    i = i2c(&f);
    f.regs[0xFE] = 0;
    assert(INA226_STM32_Init(&h, &i, 0x40, &c) == INA226_ERROR_ID);
    reset(&f);
    f.regs[0xFF] = 0x2270;
    assert(INA226_STM32_Init(&h, &i, 0x40, &c) == INA226_ERROR_ID);
    reset(&f);
    i.Init.ClockSpeed = 100000;
    assert(INA226_STM32_Init(&h, &i, 0x40, &c) == INA226_OK);
    unsigned ops = f.ops;
    i.Init.ClockSpeed = 1000000;
    assert(INA226_STM32_Init(&h, &i, 0x40, &c) == INA226_ERROR_PARAM && f.ops == ops);
    puts("Acquisition lifecycle, endian/address, reset, timeout wrap, OVF and retry: PASS");
}

static void diagnostics(void)
{
    Fake f;
    I2C_HandleTypeDef i;
    INA226_Handle_t h;
    INA226_Config_t c;
    INA226_Data_t d, saved;
    init(&f, &i, &h, &c);
    INA226_Handle_t before = h;
    unsigned ops = f.ops;
    INA226_Config_t invalid = c;
    invalid.shunt_ohms = 0;
    assert(INA226_Configure(&h, &invalid) == INA226_ERROR_PARAM);
    assert(memcmp(&h, &before, sizeof h) == 0 && f.ops == ops);
    assert(INA226_STM32_Init(&h, &i, 0x50, &c) == INA226_ERROR_PARAM && f.ops == ops);
    assert(INA226_StartConversion(NULL) == INA226_ERROR_NULL);
    assert(INA226_ReadData(&h, NULL) == INA226_ERROR_NULL);
    assert(INA226_StartConversion(&h) == INA226_OK);
    f.regs[6] ^= 0x400U;
    memset(&d, 0x55, sizeof d);
    memcpy(&saved, &d, sizeof d);
    assert(INA226_PollRead(&h, &d) == INA226_ERROR_VERIFY && !h.initialized);
    assert(memcmp(&d, &saved, sizeof d) == 0);
    INA226_Raw_t raw = {0x8000U, 28801U, 0x7FFFU, 65535U, 0U};
    assert(INA226_Decode(&c, &raw, &d) == INA226_OK);
    assert(!d.within_measurement_range && (d.warnings & 7U) == 7U);
    raw.mask = 4U;
    memcpy(&saved, &d, sizeof d);
    assert(INA226_Decode(&c, &raw, &d) == INA226_ERROR_OVERFLOW);
    assert(memcmp(&saved, &d, sizeof d) == 0);
    /* Alerts observed before ready survive the clear-on-read flags. */
    init(&f, &i, &h, &c);
    assert(INA226_StartConversion(&h) == INA226_OK);
    f.regs[6] |= 16U;
    assert(INA226_PollRead(&h, &d) == INA226_ERROR_NOT_READY);
    f.tick = 10;
    assert(INA226_PollRead(&h, &d) == INA226_OK && (d.raw.mask & 16U));
    /* Reconfigure from R100 to R010, no source-code modification. */
    c.shunt_ohms = 0.01;
    c.max_expected_current_a = 8.0;
    assert(INA226_Configure(&h, &c) == INA226_OK);
    f.tick = 10;
    f.regs[1] = 4000;
    f.regs[4] = 4095;
    assert(INA226_ReadData(&h, &d) == INA226_OK);
    near(d.current_a, 4095.0L * 0.00512L / (2097.0L * 0.01L));
    puts(
        "Diagnostics, flags, invalid-argument atomicity and live R100-to-R010 configuration: PASS");
}

static void faults(void)
{
    Fake f;
    I2C_HandleTypeDef i;
    INA226_Handle_t h;
    INA226_Config_t c;
    INA226_Data_t d, saved;
    init(&f, &i, &h, &c);
    unsigned init_ops = f.ops;
    HAL_StatusTypeDef errors[] = {HAL_ERROR, HAL_BUSY, HAL_TIMEOUT};
    INA226_Status_t expected[] = {INA226_ERROR_I2C, INA226_ERROR_BUSY, INA226_ERROR_TIMEOUT};
    for (unsigned e = 0; e < 3U; e++)
        for (unsigned n = 1; n <= init_ops; n++)
        {
            reset(&f);
            i = i2c(&f);
            clock_device = &f;
            f.fail_op = n;
            f.fail_status = errors[e];
            memset(&h, 0, sizeof h);
            assert(INA226_STM32_Init(&h, &i, 0x40, &c) == expected[e] && !h.initialized);
            fault_cases++;
        }
    /* Each Configure transaction must invalidate on failure. */
    for (unsigned e = 0; e < 3U; e++)
        for (unsigned n = 1; n <= 8U; n++)
        {
            init(&f, &i, &h, &c);
            f.fail_op = f.ops + n;
            f.fail_status = errors[e];
            assert(INA226_Configure(&h, &c) == expected[e] && !h.initialized);
            fault_cases++;
        }
    /* Init readback corruption must not be accepted. */
    unsigned readbacks[] = {4, 6, 8, 10};
    for (unsigned k = 0; k < 4U; k++)
    {
        reset(&f);
        i = i2c(&f);
        clock_device = &f;
        f.corrupt_op = readbacks[k];
        assert(INA226_STM32_Init(&h, &i, 0x40, &c) == INA226_ERROR_VERIFY && !h.initialized);
        fault_cases++;
    }
    /* Start 3 operations; pending false on any failure. */
    for (unsigned e = 0; e < 3U; e++)
        for (unsigned n = 1; n <= 3U; n++)
        {
            init(&f, &i, &h, &c);
            f.fail_op = f.ops + n;
            f.fail_status = errors[e];
            assert(INA226_StartConversion(&h) == expected[e] && !h.pending);
            fault_cases++;
        }
    /* Ready Poll path = mask, settings, config, 4 data reads, settings. */
    init(&f, &i, &h, &c);
    f.tick = 10;
    assert(INA226_StartConversion(&h) == INA226_OK);
    unsigned base = f.ops;
    assert(INA226_PollRead(&h, &d) == INA226_OK);
    unsigned poll_ops = f.ops - base;
    assert(poll_ops == 10U);
    for (unsigned e = 0; e < 3U; e++)
        for (unsigned n = 1; n <= poll_ops; n++)
        {
            init(&f, &i, &h, &c);
            f.tick = 10;
            assert(INA226_StartConversion(&h) == INA226_OK);
            memset(&d, 0xA5, sizeof d);
            memcpy(&saved, &d, sizeof d);
            f.fail_op = f.ops + n;
            f.fail_status = errors[e];
            assert(INA226_PollRead(&h, &d) == expected[e]);
            assert(memcmp(&d, &saved, sizeof d) == 0);
            fault_cases++;
        }
    for (unsigned e = 0; e < 3U; e++)
        for (unsigned n = 1; n <= 2U; n++)
        {
            init(&f, &i, &h, &c);
            assert(INA226_StartConversion(&h) == INA226_OK);
            f.fail_op = f.ops + n;
            f.fail_status = errors[e];
            assert(INA226_Cancel(&h) == expected[e] && !h.initialized && !h.pending);
            fault_cases++;
        }
    printf("%u transfer/readback fault-injection scenarios: PASS\n", fault_cases);
}

int main(void)
{
    numeric();
    config_tests();
    scaling_sweep();
    lifecycle();
    diagnostics();
    faults();
    return 0;
}

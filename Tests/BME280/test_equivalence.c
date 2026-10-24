/* Frozen v1.1.0 vs current driver: identical mock device, trace and inputs. */
#include "bme280_stm32.h"
#include "legacy_bme280.h"
#include <assert.h>
#include <stddef.h>
#include <stdio.h>
#include <string.h>
#include <limits.h>

typedef struct
{
    uint32_t kind, address, reg, length, timeout, before, after, status;
    uint8_t data[32];
} Event;

typedef struct
{
    uint8_t regs[256];
    uint32_t tick, transaction_ms, busy_until, tick_reads;
    uint8_t stuck;
    unsigned calls, fail_at, event_count;
    HAL_StatusTypeDef failure;
    Event events[1024];
} Mock;

typedef struct
{
    uint32_t pressure, temperature;
    uint16_t humidity;
    uint8_t address, bad_id, calibration_variant, stuck;
    uint32_t tick, transaction_ms;
    unsigned fault_phase, fault_offset;
    HAL_StatusTypeDef failure;
    BME280_Config_t config;
} Case;

typedef struct
{
    Mock mock;
    int init_result, configure_result, read_result;
    uint8_t initialized, chip_id, no_i2c;
    int32_t t_fine;
    BME280_Config_t config;
    BME280_Calibration_t calibration;
    BME280_Data_t data;
} Result;

static Mock mock;
static I2C_HandleTypeDef i2c;
static unsigned cases;
static Result old_result, new_result;

static Event *event(uint32_t kind)
{
    assert(mock.event_count < 1024U);
    Event *e = &mock.events[mock.event_count++];
    memset(e, 0, sizeof(*e));
    e->kind = kind;
    e->before = mock.tick;
    return e;
}

uint32_t HAL_GetTick(void)
{
    ++mock.tick_reads;
    return mock.tick;
}

void HAL_Delay(uint32_t delay)
{
    Event *e = event(3);
    e->timeout = delay;
    mock.tick += delay;
    e->after = mock.tick;
}

static HAL_StatusTypeDef transfer(uint32_t timeout)
{
    ++mock.calls;
    if (mock.transaction_ms >= timeout)
    {
        mock.tick += timeout;
        return HAL_TIMEOUT;
    }
    mock.tick += mock.transaction_ms;
    return mock.calls == mock.fail_at ? mock.failure : HAL_OK;
}

HAL_StatusTypeDef HAL_I2C_Mem_Read(I2C_HandleTypeDef *bus, uint16_t address, uint16_t reg,
                                   uint16_t width, uint8_t *data, uint16_t length, uint32_t timeout)
{
    assert(bus == &i2c && width == I2C_MEMADD_SIZE_8BIT && length <= 32 && reg + length <= 256);
    Event *e = event(1);
    e->address = address;
    e->reg = reg;
    e->length = length;
    e->timeout = timeout;
    HAL_StatusTypeDef status = transfer(timeout);
    if (status == HAL_OK)
    {
        if (reg == 0xF3)
        {
            *data = mock.stuck;
            if ((int32_t)(mock.busy_until - mock.tick) > 0)
                *data |= 8U;
        }
        else
            memcpy(data, mock.regs + reg, length);
        memcpy(e->data, data, length);
    }
    else
    {
        /* Model partial RX writes: public output must still remain unchanged. */
        memset(data, 0xAA, length);
    }
    e->status = (uint32_t)status;
    e->after = mock.tick;
    return status;
}

HAL_StatusTypeDef HAL_I2C_Mem_Write(I2C_HandleTypeDef *bus, uint16_t address, uint16_t reg,
                                    uint16_t width, uint8_t *data, uint16_t length,
                                    uint32_t timeout)
{
    assert(bus == &i2c && width == I2C_MEMADD_SIZE_8BIT && length == 1);
    Event *e = event(2);
    e->address = address;
    e->reg = reg;
    e->length = length;
    e->timeout = timeout;
    memcpy(e->data, data, length);
    HAL_StatusTypeDef status = transfer(timeout);
    /* A failed write may still affect hardware. Both versions must respond alike. */
    mock.regs[reg] = *data;
    if (status == HAL_OK && reg == 0xF4 && (*data & 3U) == 1U)
        mock.busy_until = mock.tick + 113U;
    e->status = (uint32_t)status;
    e->after = mock.tick;
    return status;
}

static void put16(unsigned reg, int value)
{
    uint16_t v = (uint16_t)value;
    mock.regs[reg] = (uint8_t)v;
    mock.regs[reg + 1] = (uint8_t)(v >> 8U);
}

static void put20(unsigned reg, uint32_t value)
{
    mock.regs[reg] = (uint8_t)(value >> 12U);
    mock.regs[reg + 1] = (uint8_t)(value >> 4U);
    mock.regs[reg + 2] = (uint8_t)(value << 4U);
}

static void setup(const Case *c)
{
    static const int tp[] = {27504, 26435, -1000, 36477, -10685, 3024,
                             2855,  140,   -7,    15500, -14600, 6000};
    memset(&mock, 0, sizeof(mock));
    mock.tick = c->tick;
    mock.transaction_ms = c->transaction_ms;
    mock.stuck = c->stuck;
    mock.failure = c->failure;
    mock.regs[0xD0] = c->bad_id ? 0x58 : 0x60;
    for (unsigned i = 0; i < 12; ++i)
        put16(0x88 + 2 * i, tp[i]);
    mock.regs[0xA1] = 75;
    put16(0xE1, 362);
    mock.regs[0xE4] = 20;
    mock.regs[0xE5] = 0x25;
    mock.regs[0xE6] = 3;
    mock.regs[0xE7] = 30;
    if (c->calibration_variant == 1)
    { /* Negative signed humidity coefficients. */
        mock.regs[0xE4] = 0xFE;
        mock.regs[0xE5] = 0xBC;
        mock.regs[0xE6] = 0xFF;
        mock.regs[0xE7] = 0xE2;
    }
    if (c->calibration_variant == 2)
        put16(0x8E, 0);
    if (c->calibration_variant == 3)
        put16(0x88, 0);
    put20(0xF7, c->pressure);
    put20(0xFA, c->temperature);
    mock.regs[0xFD] = (uint8_t)(c->humidity >> 8U);
    mock.regs[0xFE] = (uint8_t)c->humidity;
    if (c->fault_phase == 0)
        mock.fail_at = c->fault_offset;
}

/* Public shared structures intentionally retain their layouts. */
_Static_assert(sizeof(BME280_Config_t) == sizeof(Legacy_BME280_Config_t), "config changed");
_Static_assert(sizeof(BME280_Data_t) == sizeof(Legacy_BME280_Data_t), "data changed");
_Static_assert(sizeof(BME280_Calibration_t) == sizeof(Legacy_BME280_Calibration_t), "cal changed");

static void run(const Case *c, int legacy, Result *out)
{
    BME280_Handle_t h = {0};
    Legacy_BME280_Handle_t old = {0};
    Legacy_BME280_Config_t old_config;
    Legacy_BME280_Data_t old_data = {1.0f, 2.0f, 3.0f};
    memset(out, 0, sizeof(*out));
    setup(c);
    out->configure_result = out->read_result = 999;
    out->data = (BME280_Data_t){1.0f, 2.0f, 3.0f};
    if (legacy)
        out->init_result = (int)Legacy_BME280_Init(&old, &i2c, c->address);
    else
        out->init_result = (int)BME280_Init(&h, &i2c, c->address);
    if (out->init_result == 0)
    {
        if (c->fault_phase == 1)
            mock.fail_at = mock.calls + c->fault_offset;
        memcpy(&old_config, &c->config, sizeof(old_config));
        if (legacy)
            out->configure_result = (int)Legacy_BME280_Configure(&old, &old_config);
        else
            out->configure_result = (int)BME280_Configure(&h, &c->config);
        if (out->configure_result == 0)
        {
            if (c->fault_phase == 2)
                mock.fail_at = mock.calls + c->fault_offset;
            if (legacy)
            {
                out->read_result = (int)Legacy_BME280_ReadData(&old, &old_data);
                memcpy(&out->data, &old_data, sizeof(old_data));
            }
            else
                out->read_result = (int)BME280_ReadData(&h, &out->data);
        }
    }
    if (legacy)
    {
        out->initialized = old.initialized;
        out->chip_id = old.chip_id;
        out->no_i2c = old.i2c == NULL;
        out->t_fine = old.t_fine;
        memcpy(&out->config, &old.config, sizeof(old.config));
        memcpy(&out->calibration, &old.calibration, sizeof(old.calibration));
    }
    else
    {
        out->initialized = h.initialized;
        out->chip_id = h.chip_id;
        out->no_i2c = h.i2c == NULL;
        out->t_fine = h.t_fine;
        out->config = h.config;
        out->calibration = h.calibration;
    }
    out->mock = mock;
}

static void compare(const Case *c)
{
    run(c, 1, &old_result);
    run(c, 0, &new_result);
    /* Result starts zeroed; includes every register byte, read/write/delay event,
     * timeout budget, tick value/count, output float bits and common handle state. */
    if (memcmp(&old_result, &new_result, sizeof(old_result)) != 0)
    {
        fprintf(stderr, "Mismatch in case %u: results %d/%d %d/%d %d/%d\n", cases,
                old_result.init_result, new_result.init_result, old_result.configure_result,
                new_result.configure_result, old_result.read_result, new_result.read_result);
        assert(0);
    }
    ++cases;
}

static Case defaults(void)
{
    Case c;
    memset(&c, 0, sizeof(c));
    c.address = 0x76;
    c.pressure = 415148;
    c.temperature = 519888;
    c.humidity = 30000;
    c.failure = HAL_ERROR;
    assert(BME280_GetDefaultConfig(&c.config) == BME280_OK);
    return c;
}

int main(void)
{
    Case c = defaults();
    compare(&c);
    /* Every legal oversampling, filter, standby and mode combination. */
    for (unsigned t = 1; t <= 5; ++t)
        for (unsigned p = 1; p <= 5; ++p)
            for (unsigned h = 1; h <= 5; ++h)
                for (unsigned f = 0; f <= 4; ++f)
                    for (unsigned s = 0; s <= 7; ++s)
                        for (unsigned mode = 0; mode < 3; ++mode)
                        {
                            c = defaults();
                            c.config.temperature_oversampling = (BME280_Oversampling_t)t;
                            c.config.pressure_oversampling = (BME280_Oversampling_t)p;
                            c.config.humidity_oversampling = (BME280_Oversampling_t)h;
                            c.config.filter = (BME280_Filter_t)f;
                            c.config.standby_time = (BME280_Standby_t)s;
                            c.config.mode = mode == 0   ? BME280_MODE_SLEEP
                                            : mode == 1 ? BME280_MODE_FORCED
                                                        : BME280_MODE_NORMAL;
                            compare(&c);
                        }
    puts("  15,000 legal configurations: same registers, bus sequence, delays and output bits");
    uint32_t seed = 1234567;
    for (unsigned i = 0; i < 20000; ++i)
    {
        c = defaults();
        seed = seed * 1664525U + 1013904223U;
        c.temperature = 300000U + seed % 350000U;
        seed = seed * 1664525U + 1013904223U;
        c.pressure = 300000U + seed % 350000U;
        seed = seed * 1664525U + 1013904223U;
        c.humidity = (uint16_t)seed;
        c.calibration_variant = (uint8_t)(i % 2U);
        c.address = (i % 2U) ? 0x76U : 0x77U;
        compare(&c);
    }
    /* All transfer failure positions, all HAL failure mappings, both read modes. */
    for (unsigned phase = 0; phase < 3; ++phase)
        for (unsigned at = 1; at <= 14; ++at)
            for (unsigned failure = 1; failure <= 3; ++failure)
                for (unsigned mode = 0; mode < 2; ++mode)
                {
                    c = defaults();
                    c.fault_phase = phase;
                    c.fault_offset = at;
                    c.failure = (HAL_StatusTypeDef)failure;
                    c.config.mode = mode ? BME280_MODE_FORCED : BME280_MODE_NORMAL;
                    compare(&c);
                }
    for (unsigned kind = 0; kind < 12; ++kind)
    {
        c = defaults();
        switch (kind)
        {
        case 0:
            c.bad_id = 1;
            break;
        case 1:
            c.calibration_variant = 2;
            break;
        case 2:
            c.calibration_variant = 3;
            break;
        case 3:
            c.temperature = 0x80000;
            break;
        case 4:
            c.pressure = 0x80000;
            break;
        case 5:
            c.humidity = 0x8000;
            break;
        case 6:
            c.stuck = 1;
            break;
        case 7:
            c.stuck = 8;
            break;
        case 8:
            c.tick = UINT32_MAX - 30U;
            c.transaction_ms = 17;
            c.stuck = 8;
            break;
        case 9:
            c.transaction_ms = 101;
            break;
        case 10:
            c.address = 0x75;
            break;
        default:
            c.config.temperature_oversampling = BME280_OVERSAMPLING_SKIPPED;
            break;
        }
        compare(&c);
    }
    printf("All %u old/new equivalence cases passed.\n", cases);
    return 0;
}

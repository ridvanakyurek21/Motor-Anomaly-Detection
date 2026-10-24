#include "adxl345_stm32.h"
#include <assert.h>
#include <math.h>
#include <stdio.h>
#include <string.h>
#include <limits.h>

typedef struct
{
    uint8_t registers[64];
    ADXL345_RawData_t fifo[32];
    unsigned fifo_head, fifo_count, calls, fail_at, corrupt_at;
    unsigned bursts, writes, last_length;
    uint8_t last_reg, expected_address;
    ADXL345_Status_t fail_status;
    uint8_t write_regs[64], write_values[64];
} Device;

static Device sensor;
static unsigned checks;
static unsigned hal_calls;
static HAL_StatusTypeDef hal_failure;

static void fixture(Device *d, uint8_t address)
{
    memset(d, 0, sizeof(*d));
    d->registers[0] = 0xE5;
    d->expected_address = address;
    d->fail_status = ADXL345_ERROR_I2C;
    hal_calls = 0U;
    hal_failure = HAL_OK;
}

static ADXL345_Status_t transaction(Device *d, uint8_t address, uint8_t reg, uint16_t length)
{
    assert(address == d->expected_address);
    assert((unsigned int)reg + length <= sizeof(d->registers));
    ++d->calls;
    d->last_reg = reg;
    d->last_length = length;
    return d->calls == d->fail_at ? d->fail_status : ADXL345_OK;
}

static void encode(uint8_t *out, int16_t value)
{
    uint16_t u = (uint16_t)value;
    out[0] = (uint8_t)u;
    out[1] = (uint8_t)(u >> 8U);
}

static ADXL345_Status_t BusRead(void *ctx, uint8_t address, uint8_t reg, uint8_t *out,
                                uint16_t length)
{
    Device *d = ctx;
    ADXL345_Status_t status = transaction(d, address, reg, length);
    if (status != ADXL345_OK)
    {
        memset(out, 0xAA, length); /* Simulate partially overwritten RX buffer. */
        return status;
    }
    if (reg == 0x39U)
    {
        assert(length == 1U);
        out[0] = (uint8_t)d->fifo_count;
    }
    else if ((reg == 0x32U) && (length == 6U))
    {
        ++d->bursts;
        if ((d->registers[0x38] >> 6U) != 0U && d->fifo_count != 0U)
        {
            const ADXL345_RawData_t *raw = &d->fifo[d->fifo_head];
            encode(out, raw->x);
            encode(out + 2, raw->y);
            encode(out + 4, raw->z);
            d->fifo_head = (d->fifo_head + 1U) % 32U;
            --d->fifo_count;
        }
        else
            memcpy(out, &d->registers[reg], length);
        d->registers[0x30] &= (uint8_t)~0x81U;
    }
    else
    {
        memcpy(out, &d->registers[reg], length);
        if (reg == 0x30U)
            d->registers[reg] &= 0x83U;
    }
    if (d->calls == d->corrupt_at)
        out[0] ^= 1U;
    return ADXL345_OK;
}

static ADXL345_Status_t BusWrite(void *ctx, uint8_t address, uint8_t reg, const uint8_t *data,
                                 uint16_t length)
{
    Device *d = ctx;
    ADXL345_Status_t status = transaction(d, address, reg, length);
    /* An error may occur after the first byte reached hardware. */
    if (status != ADXL345_OK)
    {
        d->registers[reg] = data[0];
        return status;
    }
    if (d->writes < 64U)
    {
        d->write_regs[d->writes] = reg;
        d->write_values[d->writes] = data[0];
    }
    ++d->writes;
    memcpy(&d->registers[reg], data, length);
    if (reg == 0x38U && data[0] == 0U)
        d->fifo_count = d->fifo_head = 0U;
    return ADXL345_OK;
}

static ADXL345_Bus_t bus(Device *d)
{
    ADXL345_Bus_t b = {d, BusRead, BusWrite, ADXL345_RATE_200_HZ};
    return b;
}

static ADXL345_Handle_t init(Device *d)
{
    ADXL345_Handle_t h;
    ADXL345_Bus_t b = bus(d);
    assert(ADXL345_Init(&h, &b, d->expected_address) == ADXL345_OK);
    assert(h.initialized && h.chip_id == 0xE5);
    return h;
}

static void push(Device *d, ADXL345_RawData_t raw)
{
    unsigned mode = d->registers[0x38] >> 6U;
    if (d->fifo_count == 32U)
    {
        d->registers[0x30] |= ADXL345_INT_OVERRUN;
        if (mode == 1U)
            return;
        d->fifo_head = (d->fifo_head + 1U) % 32U;
        --d->fifo_count;
    }
    d->fifo[(d->fifo_head + d->fifo_count) % 32U] = raw;
    ++d->fifo_count;
    d->registers[0x30] |= ADXL345_INT_DATA_READY;
}

static void close_float(float actual, float expected)
{
    assert(fabsf(actual - expected) <= 0.00001f * fmaxf(1.0f, fabsf(expected)));
    ++checks;
}

static void test_defaults(void)
{
    fixture(&sensor, 0x53);
    ADXL345_Handle_t h = init(&sensor);
    assert(h.config.fifo_mode == ADXL345_FIFO_STREAM);
    assert(sensor.registers[0x2C] == 10 && sensor.registers[0x2D] == 8);
    assert(sensor.registers[0x31] == 8 && sensor.registers[0x38] == 0x90);
    assert(sensor.registers[0x2E] == 0 && sensor.registers[0x2F] == 0);
    assert(sensor.write_regs[0] == 0x2E && sensor.write_values[0] == 0);
    assert(sensor.write_regs[1] == 0x2D && sensor.write_values[1] == 0);
    assert(sensor.write_regs[2] == 0x38 && sensor.write_values[2] == 0);
    ADXL345_Data_t data = {0}, before = data;
    assert(ADXL345_ReadData(&h, &data) == ADXL345_ERROR_NOT_READY);
    assert(memcmp(&data, &before, sizeof(data)) == 0);
    push(&sensor, (ADXL345_RawData_t){256, -256, 0});
    assert(ADXL345_ReadData(&h, &data) == ADXL345_OK);
    assert(sensor.last_reg == 0x32 && sensor.last_length == 6);
    close_float(data.x_g, 1);
    close_float(data.y_g, -1);
    close_float(data.z_g, 0);
    close_float(data.x_ms2, 9.80665f);
    close_float(data.y_ms2, -9.80665f);
    assert(ADXL345_ReadData(&h, &data) == ADXL345_ERROR_NOT_READY);
}

static void test_exhaustive_decode_and_scale(void)
{
    fixture(&sensor, 0x53);
    ADXL345_Handle_t h = init(&sensor);
    ADXL345_Config_t c = h.config;
    c.fifo_mode = ADXL345_FIFO_BYPASS;
    c.fifo_watermark = 0;
    for (unsigned res = 0; res < 2; ++res)
        for (unsigned range = 0; range < 4; ++range)
        {
            c.full_resolution = (uint8_t)res;
            c.range = (ADXL345_Range_t)range;
            assert(ADXL345_Configure(&h, &c) == ADXL345_OK);
            for (int32_t value = INT16_MIN; value <= INT16_MAX; ++value)
            {
                int16_t v = (int16_t)value;
                encode(sensor.registers + 0x32, v);
                encode(sensor.registers + 0x34, (int16_t)(-value - 1));
                encode(sensor.registers + 0x36, 256);
                sensor.registers[0x30] = 0x80;
                ADXL345_Data_t data;
                assert(ADXL345_ReadData(&h, &data) == ADXL345_OK);
                assert(data.raw.x == v && data.raw.y == (int16_t)(-value - 1));
                float factor = res != 0U ? 1.0f : (float)(1U << range);
                close_float(data.x_g, (float)value * factor / 256.0f);
                close_float(data.y_g, (float)(-value - 1) * factor / 256.0f);
                close_float(data.z_ms2, factor * 9.80665f);
            }
        }
    puts("  524,288 XYZ reads: all signed 16-bit codes, 4 ranges x 2 resolutions");
}

static void test_invalid(void)
{
    fixture(&sensor, 0x53);
    ADXL345_Handle_t h = init(&sensor), saved = h;
    ADXL345_Data_t data;
    ADXL345_RawData_t raw;
    ADXL345_DeviceStatus_t status;
    assert(ADXL345_Init(NULL, &h.bus, 0x53) == ADXL345_ERROR_NULL_POINTER);
    assert(ADXL345_Init(&h, NULL, 0x53) == ADXL345_ERROR_NULL_POINTER);
    assert(ADXL345_Init(&h, &h.bus, 0x54) == ADXL345_ERROR_INVALID_PARAM);
    assert(memcmp(&saved, &h, sizeof(h)) == 0);
    assert(ADXL345_GetDefaultConfig(NULL) == ADXL345_ERROR_NULL_POINTER);
    assert(ADXL345_ReadRaw(&h, NULL) == ADXL345_ERROR_NULL_POINTER);
    assert(ADXL345_ReadData(NULL, &data) == ADXL345_ERROR_NULL_POINTER);
    assert(ADXL345_ReadData(&h, NULL) == ADXL345_ERROR_NULL_POINTER);
    assert(ADXL345_ReadStatus(&h, NULL) == ADXL345_ERROR_NULL_POINTER);
    assert(ADXL345_ReadStatus(NULL, &status) == ADXL345_ERROR_NULL_POINTER);
    assert(ADXL345_Configure(&h, NULL) == ADXL345_ERROR_NULL_POINTER);
    assert(ADXL345_ConvertRaw(&h, NULL, &data) == ADXL345_ERROR_NULL_POINTER);
    assert(ADXL345_ConvertRaw(&h, &raw, NULL) == ADXL345_ERROR_NULL_POINTER);
    for (unsigned i = 0; i < 16; ++i)
    {
        ADXL345_Config_t c = h.config;
        switch (i)
        {
        case 0:
            c.range = (ADXL345_Range_t)-1;
            break;
        case 1:
            c.range = (ADXL345_Range_t)4;
            break;
        case 2:
            c.data_rate = (ADXL345_Rate_t)-1;
            break;
        case 3:
            c.data_rate = ADXL345_RATE_400_HZ;
            break;
        case 4:
            c.fifo_mode = (ADXL345_FifoMode_t)3;
            break;
        case 5:
            c.full_resolution = 2;
            break;
        case 6:
            c.measurement = 2;
            break;
        case 7:
            c.interrupt_active_low = 2;
            break;
        case 8:
            c.self_test = 2;
            break;
        case 9:
            c.interrupt_enable = 4;
            break;
        case 10:
            c.interrupt_map = 4;
            break;
        case 11:
            c.fifo_watermark = 0;
            break;
        case 12:
            c.fifo_watermark = 32;
            break;
        case 13:
            c.fifo_mode = ADXL345_FIFO_BYPASS;
            break;
        case 14:
            c.self_test = 1;
            c.data_rate = ADXL345_RATE_50_HZ;
            break;
        default:
            c.fifo_mode = ADXL345_FIFO_BYPASS;
            c.fifo_watermark = 0;
            c.interrupt_enable = ADXL345_INT_WATERMARK;
            break;
        }
        unsigned calls = sensor.calls;
        assert(ADXL345_Configure(&h, &c) == ADXL345_ERROR_INVALID_PARAM);
        assert(calls == sensor.calls && memcmp(&saved, &h, sizeof(h)) == 0);
    }
    ADXL345_Bus_t bad = h.bus;
    bad.read = NULL;
    assert(ADXL345_Init(&h, &bad, 0x53) == ADXL345_ERROR_INVALID_PARAM);
    bad = h.bus;
    bad.max_rate = (ADXL345_Rate_t)14;
    assert(ADXL345_Init(&h, &bad, 0x53) == ADXL345_ERROR_INVALID_PARAM);
    bad.max_rate = ADXL345_RATE_50_HZ;
    assert(ADXL345_Init(&h, &bad, 0x53) == ADXL345_ERROR_INVALID_PARAM);
    memset(&h, 0, sizeof(h));
    assert(ADXL345_ReadRaw(&h, &raw) == ADXL345_ERROR_NOT_INITIALIZED);
}

static void test_faults(void)
{
    fixture(&sensor, 0x53);
    (void)init(&sensor);
    unsigned total = sensor.calls;
    for (unsigned at = 1; at <= total; ++at)
    {
        fixture(&sensor, 0x53);
        ADXL345_Bus_t b = bus(&sensor);
        ADXL345_Handle_t h;
        sensor.fail_at = at;
        assert(ADXL345_Init(&h, &b, 0x53) == ADXL345_ERROR_I2C);
        assert(!h.initialized);
        sensor.fail_at = 0;
        assert(ADXL345_Init(&h, &h.bus, 0x53) == ADXL345_OK);
    }
    fixture(&sensor, 0x53);
    ADXL345_Handle_t h = init(&sensor);
    unsigned start = sensor.calls;
    assert(ADXL345_Configure(&h, &h.config) == ADXL345_OK);
    unsigned configure_calls = sensor.calls - start;
    for (unsigned at = 1; at <= configure_calls; ++at)
    {
        fixture(&sensor, 0x53);
        h = init(&sensor);
        sensor.fail_at = sensor.calls + at;
        sensor.fail_status = ADXL345_ERROR_TIMEOUT;
        assert(ADXL345_Configure(&h, &h.config) == ADXL345_ERROR_TIMEOUT);
        assert(!h.initialized);
        ADXL345_Data_t data;
        assert(ADXL345_ReadData(&h, &data) == ADXL345_ERROR_NOT_INITIALIZED);
    }
    /* Identify every readback by corrupting read transactions, not writes. */
    unsigned detected = 0;
    for (unsigned at = 1; at <= configure_calls; ++at)
    {
        fixture(&sensor, 0x53);
        h = init(&sensor);
        sensor.corrupt_at = sensor.calls + at;
        ADXL345_Status_t result = ADXL345_Configure(&h, &h.config);
        if (result == ADXL345_ERROR_VERIFY)
        {
            assert(!h.initialized);
            ++detected;
        }
        else
            assert(result == ADXL345_OK); /* write or discarded read */
    }
    assert(detected == 12U);
    fixture(&sensor, 0x53);
    sensor.registers[0] = 0;
    ADXL345_Bus_t b = bus(&sensor);
    assert(ADXL345_Init(&h, &b, 0x53) == ADXL345_ERROR_DEVICE_NOT_FOUND);
    assert(!h.initialized && sensor.writes == 0);
    for (unsigned at = 1; at <= 2; ++at)
    {
        fixture(&sensor, 0x53);
        h = init(&sensor);
        push(&sensor, (ADXL345_RawData_t){1, 2, 3});
        ADXL345_Data_t data;
        memset(&data, 0x5A, sizeof(data));
        ADXL345_Data_t before = data;
        sensor.fail_at = sensor.calls + at;
        sensor.fail_status = ADXL345_ERROR_BUSY;
        assert(ADXL345_ReadData(&h, &data) == ADXL345_ERROR_BUSY);
        assert(memcmp(&data, &before, sizeof(data)) == 0 && h.initialized);
        sensor.fail_at = 0;
        assert(ADXL345_ReadData(&h, &data) == ADXL345_OK);
        ADXL345_DeviceStatus_t status = {0x55, 0x66}, saved = status;
        sensor.fail_at = sensor.calls + at;
        assert(ADXL345_ReadStatus(&h, &status) == ADXL345_ERROR_BUSY);
        assert(memcmp(&status, &saved, sizeof(status)) == 0);
    }
    printf("  fault injection: %u init / %u configure transfers; %u readbacks verified\n", total,
           configure_calls, detected);
}

static void test_fifo_and_config(void)
{
    fixture(&sensor, 0x53);
    ADXL345_Handle_t h = init(&sensor);
    for (int16_t i = 0; i < 40; ++i)
        push(&sensor, (ADXL345_RawData_t){i, 0, 0});
    ADXL345_DeviceStatus_t status;
    assert(ADXL345_ReadStatus(&h, &status) == ADXL345_OK);
    assert(status.fifo_samples == 32 && (status.interrupt_source & 1U) != 0U);
    for (int16_t i = 8; i < 40; ++i)
    {
        ADXL345_RawData_t raw;
        assert(ADXL345_ReadRaw(&h, &raw) == ADXL345_OK && raw.x == i);
    }
    ADXL345_Config_t c = h.config;
    c.fifo_mode = ADXL345_FIFO_FIFO;
    c.offset_x = INT8_MIN;
    c.offset_y = -1;
    c.offset_z = INT8_MAX;
    c.interrupt_enable = 0x83;
    c.interrupt_map = 0x82;
    c.interrupt_active_low = 1;
    assert(ADXL345_Configure(&h, &c) == ADXL345_OK);
    assert(sensor.registers[0x1E] == 0x80 && sensor.registers[0x1F] == 0xFF);
    assert(sensor.registers[0x20] == 0x7F && sensor.registers[0x31] == 0x28);
    assert(sensor.registers[0x2E] == 0x83 && sensor.registers[0x2F] == 0x82);
    for (int16_t i = 0; i < 40; ++i)
        push(&sensor, (ADXL345_RawData_t){i, 0, 0});
    ADXL345_RawData_t raw;
    assert(ADXL345_ReadRaw(&h, &raw) == ADXL345_OK && raw.x == 0);
    c.measurement = 0;
    assert(ADXL345_Configure(&h, &c) == ADXL345_OK && sensor.fifo_count == 0);
    unsigned previous = sensor.calls;
    assert(ADXL345_ReadRaw(&h, &raw) == ADXL345_ERROR_STANDBY);
    assert(sensor.calls == previous);
    ADXL345_Data_t data;
    raw = (ADXL345_RawData_t){256, 0, 0};
    assert(ADXL345_ConvertRaw(&h, &raw, &data) == ADXL345_OK);
    close_float(data.x_g, 1); /* Offset already applied by hardware; don't add it. */
    c.measurement = 1;
    c.self_test = 1;
    assert(ADXL345_Configure(&h, &c) == ADXL345_OK);
    assert((sensor.registers[0x31] & 0x80U) != 0U);
    sensor.fifo_count = 33;
    memset(&data, 0x5A, sizeof(data));
    ADXL345_Data_t saved = data;
    assert(ADXL345_ReadData(&h, &data) == ADXL345_ERROR_DATA);
    assert(memcmp(&data, &saved, sizeof(data)) == 0);
    /* Every supported ODR, with a transport capable of 800 Hz. */
    fixture(&sensor, 0x53);
    ADXL345_Bus_t b = bus(&sensor);
    b.max_rate = ADXL345_RATE_800_HZ;
    assert(ADXL345_Init(&h, &b, 0x53) == ADXL345_OK);
    c = h.config;
    for (unsigned rate = 0; rate <= 13; ++rate)
    {
        c.data_rate = (ADXL345_Rate_t)rate;
        assert(ADXL345_Configure(&h, &c) == ADXL345_OK);
        assert(sensor.registers[0x2C] == rate);
    }
}

static void test_instances(void)
{
    Device second;
    fixture(&sensor, 0x53);
    fixture(&second, 0x1D);
    ADXL345_Handle_t a = init(&sensor), b = init(&second);
    ADXL345_Config_t c = b.config;
    c.range = ADXL345_RANGE_16G;
    c.full_resolution = 0;
    assert(ADXL345_Configure(&b, &c) == ADXL345_OK);
    push(&sensor, (ADXL345_RawData_t){256, 0, 0});
    push(&second, (ADXL345_RawData_t){256, 0, 0});
    ADXL345_Data_t x, y;
    assert(ADXL345_ReadData(&a, &x) == ADXL345_OK);
    assert(ADXL345_ReadData(&b, &y) == ADXL345_OK);
    close_float(x.x_g, 1);
    close_float(y.x_g, 8);
}

/* Fake HAL verifies actual adapter address shifting, timeout and status mapping. */
HAL_StatusTypeDef HAL_I2C_Mem_Read(I2C_HandleTypeDef *h, uint16_t address, uint16_t reg,
                                   uint16_t width, uint8_t *out, uint16_t length, uint32_t timeout)
{
    ++hal_calls;
    assert(width == I2C_MEMADD_SIZE_8BIT && timeout == 100U);
    assert((address & 1U) == 0U && reg <= UINT8_MAX);
    if (hal_failure != HAL_OK)
        return hal_failure;
    assert(BusRead(h->user, (uint8_t)(address >> 1U), (uint8_t)reg, out, length) == ADXL345_OK);
    return HAL_OK;
}

HAL_StatusTypeDef HAL_I2C_Mem_Write(I2C_HandleTypeDef *h, uint16_t address, uint16_t reg,
                                    uint16_t width, uint8_t *data, uint16_t length,
                                    uint32_t timeout)
{
    ++hal_calls;
    assert(width == I2C_MEMADD_SIZE_8BIT && timeout == 100U);
    assert((address & 1U) == 0U && reg <= UINT8_MAX);
    if (hal_failure != HAL_OK)
        return hal_failure;
    assert(BusWrite(h->user, (uint8_t)(address >> 1U), (uint8_t)reg, data, length) == ADXL345_OK);
    return HAL_OK;
}

static void test_hal_adapter(void)
{
    fixture(&sensor, 0x53);
    I2C_HandleTypeDef i2c = {{100000U, I2C_ADDRESSINGMODE_7BIT}, &sensor};
    ADXL345_Handle_t h;
    assert(ADXL345_STM32_Init(&h, &i2c, 0x53) == ADXL345_OK);
    assert(h.bus.max_rate == ADXL345_RATE_200_HZ);
    ADXL345_Data_t data;
    hal_failure = HAL_TIMEOUT;
    assert(ADXL345_ReadData(&h, &data) == ADXL345_ERROR_TIMEOUT);
    hal_failure = HAL_BUSY;
    assert(ADXL345_ReadData(&h, &data) == ADXL345_ERROR_BUSY);
    hal_failure = HAL_ERROR;
    assert(ADXL345_ReadData(&h, &data) == ADXL345_ERROR_I2C);
    hal_failure = HAL_OK;
    push(&sensor, (ADXL345_RawData_t){256, 0, 0});
    assert(ADXL345_ReadData(&h, &data) == ADXL345_OK);
    close_float(data.x_g, 1);
    unsigned previous = hal_calls;
    i2c.Init.ClockSpeed = 50000;
    assert(ADXL345_STM32_Init(&h, &i2c, 0x53) == ADXL345_ERROR_INVALID_PARAM);
    assert(hal_calls == previous);
    i2c.Init.ClockSpeed = 400000;
    i2c.Init.AddressingMode = 0;
    assert(ADXL345_STM32_Init(&h, &i2c, 0x53) == ADXL345_ERROR_INVALID_PARAM);
    i2c.Init.AddressingMode = I2C_ADDRESSINGMODE_7BIT;
    assert(ADXL345_STM32_Init(&h, NULL, 0x53) == ADXL345_ERROR_NULL_POINTER);
    assert(ADXL345_STM32_Init(NULL, &i2c, 0x53) == ADXL345_ERROR_NULL_POINTER);
    fixture(&sensor, 0x1D);
    assert(ADXL345_STM32_Init(&h, &i2c, 0x1D) == ADXL345_OK);
    assert(h.bus.max_rate == ADXL345_RATE_800_HZ);
    ADXL345_Config_t c = h.config;
    c.data_rate = ADXL345_RATE_800_HZ;
    assert(ADXL345_Configure(&h, &c) == ADXL345_OK);
}

int main(void)
{
    test_defaults();
    test_invalid();
    test_faults();
    test_fifo_and_config();
    test_instances();
    test_hal_adapter();
    test_exhaustive_decode_and_scale();
    printf("All ADXL345 tests passed (%u numeric comparisons).\n", checks);
    return 0;
}

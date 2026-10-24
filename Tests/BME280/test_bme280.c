/* Host tests: fake register bus, real public driver API. */
#include "bme280_stm32.h"
#include <assert.h>
#include <math.h>
#include <stdio.h>
#include <string.h>
#include <limits.h>

static uint8_t regs[256];
static uint32_t tick, busy_until, transaction_ms, last_timeout;
static unsigned calls, fail_call, writes, raw_reads;
static uint8_t write_regs[32], write_values[32];
static HAL_StatusTypeDef failure;
static uint8_t stuck_status;
static I2C_HandleTypeDef bus;

uint32_t HAL_GetTick(void)
{
    return tick;
}

void HAL_Delay(uint32_t ms)
{
    tick += ms;
}

static HAL_StatusTypeDef transfer(uint32_t timeout)
{
    ++calls;
    last_timeout = timeout;
    if (transaction_ms >= timeout)
    {
        tick += timeout;
        return HAL_TIMEOUT;
    }
    tick += transaction_ms;
    return calls == fail_call ? failure : HAL_OK;
}

HAL_StatusTypeDef HAL_I2C_Mem_Read(I2C_HandleTypeDef *i2c, uint16_t addr, uint16_t reg,
                                   uint16_t width, uint8_t *data, uint16_t n, uint32_t timeout)
{
    HAL_StatusTypeDef result;
    assert(i2c == &bus && (addr == 0xEC || addr == 0xEE));
    assert(width == I2C_MEMADD_SIZE_8BIT && reg + n <= 256);
    result = transfer(timeout);
    if (result != HAL_OK)
        return result;
    if (reg == BME280_REG_STATUS)
    {
        *data = stuck_status;
        if ((int32_t)(busy_until - tick) > 0)
            *data |= 8U;
    }
    else
    {
        memcpy(data, &regs[reg], n);
        if (reg == BME280_REG_PRESS_MSB)
        {
            assert(n == 8);
            ++raw_reads;
        }
    }
    return HAL_OK;
}

HAL_StatusTypeDef HAL_I2C_Mem_Write(I2C_HandleTypeDef *i2c, uint16_t addr, uint16_t reg,
                                    uint16_t width, uint8_t *data, uint16_t n, uint32_t timeout)
{
    HAL_StatusTypeDef result;
    assert(i2c == &bus && (addr == 0xEC || addr == 0xEE));
    assert(width == I2C_MEMADD_SIZE_8BIT && n == 1);
    result = transfer(timeout);
    if (result != HAL_OK)
        return result;
    assert(writes < 32);
    write_regs[writes] = (uint8_t)reg;
    write_values[writes++] = *data;
    regs[reg] = *data;
    if (reg == BME280_REG_CTRL_MEAS && (*data & 3U) == 1U)
        busy_until = tick + 113U;
    return HAL_OK;
}

static void put16(unsigned reg, int value)
{
    uint16_t v = (uint16_t)value;
    regs[reg] = (uint8_t)v;
    regs[reg + 1] = (uint8_t)(v >> 8);
}

static void put20(unsigned reg, uint32_t v)
{
    regs[reg] = (uint8_t)(v >> 12);
    regs[reg + 1] = (uint8_t)(v >> 4);
    regs[reg + 2] = (uint8_t)(v << 4);
}

static void fixture(void)
{
    static const int tp[] = {27504, 26435, -1000, 36477, -10685, 3024,
                             2855,  140,   -7,    15500, -14600, 6000};
    memset(regs, 0, sizeof(regs));
    tick = busy_until = transaction_ms = last_timeout = 0;
    calls = fail_call = writes = raw_reads = 0;
    stuck_status = 0;
    failure = HAL_ERROR;
    regs[BME280_REG_CHIP_ID] = BME280_CHIP_ID;
    for (unsigned i = 0; i < 12; ++i)
        put16(0x88 + 2 * i, tp[i]);
    regs[0xA1] = 75;
    put16(0xE1, 362);
    regs[0xE3] = 0;
    regs[0xE4] = 20;
    regs[0xE5] = 0x25;
    regs[0xE6] = 3;
    regs[0xE7] = 30;
    put20(0xF7, 415148);
    put20(0xFA, 519888);
    put16(0xFD, 0);
    regs[0xFD] = 0x75;
    regs[0xFE] = 0x30;
}

static BME280_Handle_t init(void)
{
    BME280_Handle_t h;
    assert(BME280_Init(&h, &bus, BME280_I2C_ADDR_PRIMARY) == BME280_OK);
    assert(h.initialized && h.chip_id == 0x60);
    return h;
}

static void test_reference(void)
{
    fixture();
    BME280_Handle_t h = init();
    BME280_Data_t d;
    assert(writes == 5);
    assert(write_regs[0] == 0xE0 && write_values[0] == 0xB6);
    assert(write_regs[1] == 0xF4 && write_values[1] == 0x24);
    assert(write_regs[2] == 0xF5 && write_values[2] == 0xA0);
    assert(write_regs[3] == 0xF2 && write_values[3] == 1);
    assert(write_regs[4] == 0xF4 && write_values[4] == 0x27);
    assert(BME280_ReadData(&h, &d) == BME280_OK);
    assert(fabsf(d.temperature_c - 25.08f) < 0.001f);
    assert(fabsf(d.pressure_pa - 100653.25f) < 0.1f);
    assert(d.humidity_percent >= 0 && d.humidity_percent <= 100);
    assert(raw_reads == 1);
    printf("reference: %.2f C, %.3f Pa, %.6f %%RH\n", (double)d.temperature_c,
           (double)d.pressure_pa, (double)d.humidity_percent);
}

static void test_arguments(void)
{
    fixture();
    BME280_Handle_t h = {0};
    BME280_Config_t c;
    BME280_Data_t d = {1, 2, 3}, before = d;
    assert(BME280_GetDefaultConfig(NULL) == BME280_ERROR_NULL_POINTER);
    assert(BME280_Init(NULL, &bus, 0x76) == BME280_ERROR_NULL_POINTER);
    assert(BME280_Init(&h, NULL, 0x76) == BME280_ERROR_NULL_POINTER);
    assert(BME280_Init(&h, &bus, 0x75) == BME280_ERROR_INVALID_PARAM);
    assert(calls == 0);
    assert(BME280_ReadData(&h, &d) == BME280_ERROR_NOT_INITIALIZED);
    assert(memcmp(&d, &before, sizeof(d)) == 0);
    h = init();
    assert(BME280_GetDefaultConfig(&c) == BME280_OK);
    for (unsigned field = 0; field < 6; ++field)
    {
        BME280_Config_t bad = c;
        switch (field)
        {
        case 0:
            bad.temperature_oversampling = BME280_OVERSAMPLING_SKIPPED;
            break;
        case 1:
            bad.pressure_oversampling = (BME280_Oversampling_t)-1;
            break;
        case 2:
            bad.humidity_oversampling = (BME280_Oversampling_t)6;
            break;
        case 3:
            bad.filter = (BME280_Filter_t)5;
            break;
        case 4:
            bad.standby_time = (BME280_Standby_t)8;
            break;
        default:
            bad.mode = (BME280_Mode_t)2;
            break;
        }
        unsigned previous = calls;
        assert(BME280_Configure(&h, &bad) == BME280_ERROR_INVALID_PARAM);
        assert(calls == previous && h.initialized);
        assert(memcmp(&h.config, &c, sizeof(c)) == 0);
    }
}

static void test_faults(void)
{
    /* Every transaction during initialization must propagate failure. */
    fixture();
    (void)init();
    unsigned total = calls;
    for (unsigned i = 1; i <= total; ++i)
    {
        fixture();
        fail_call = i;
        BME280_Handle_t h;
        assert(BME280_Init(&h, &bus, 0x76) == BME280_ERROR_I2C);
        assert(!h.initialized);
    }
    fixture();
    regs[0xD0] = 0x58;
    BME280_Handle_t h;
    assert(BME280_Init(&h, &bus, 0x76) == BME280_ERROR_DEVICE_NOT_FOUND);
    assert(writes == 0);
    fixture();
    put16(0x8E, 0);
    assert(BME280_Init(&h, &bus, 0x76) == BME280_ERROR_CALIBRATION);
    fixture();
    stuck_status = 1;
    assert(BME280_Init(&h, &bus, 0x76) == BME280_ERROR_TIMEOUT);
    for (unsigned stage = 1; stage <= 5; ++stage)
    {
        fixture();
        h = init();
        BME280_Config_t c = h.config;
        fail_call = calls + stage;
        assert(BME280_Configure(&h, &c) == BME280_ERROR_I2C);
        assert(!h.initialized);
        fail_call = 0;
        writes = 0;
        assert(BME280_Init(&h, &bus, 0x76) == BME280_OK);
    }
    for (unsigned stage = 1; stage <= 2; ++stage)
    {
        fixture();
        h = init();
        BME280_Data_t d = {1, 2, 3}, before = d;
        fail_call = calls + stage;
        failure = HAL_TIMEOUT;
        assert(BME280_ReadData(&h, &d) == BME280_ERROR_TIMEOUT);
        assert(memcmp(&d, &before, sizeof(d)) == 0);
        assert(h.initialized);
        fail_call = 0;
        assert(BME280_ReadData(&h, &d) == BME280_OK);
    }
    fixture();
    h = init();
    fail_call = calls + 1;
    failure = HAL_BUSY;
    BME280_Data_t d;
    assert(BME280_ReadData(&h, &d) == BME280_ERROR_I2C);
}

static void test_modes_and_time(void)
{
    fixture();
    BME280_Handle_t h = init();
    BME280_Config_t c = h.config;
    c.mode = BME280_MODE_FORCED;
    c.temperature_oversampling = c.pressure_oversampling = c.humidity_oversampling =
        BME280_OVERSAMPLING_X16;
    assert(BME280_Configure(&h, &c) == BME280_OK);
    assert((regs[0xF4] & 3) == 0);
    uint32_t start = tick;
    BME280_Data_t d;
    assert(BME280_ReadData(&h, &d) == BME280_OK);
    assert(tick - start == 114 && (regs[0xF4] & 3) == 1);
    c.mode = BME280_MODE_SLEEP;
    assert(BME280_Configure(&h, &c) == BME280_OK);
    assert(BME280_ReadData(&h, &d) == BME280_ERROR_INVALID_PARAM);
    fixture();
    h = init();
    tick = UINT32_MAX - 50U;
    stuck_status = 8;
    start = tick;
    transaction_ms = 17;
    assert(BME280_ReadData(&h, &d) == BME280_ERROR_TIMEOUT);
    assert(tick - start == 200 && last_timeout < 100);
    fixture();
    h = init();
    tick = UINT32_MAX - 3U;
    busy_until = tick + 10U;
    assert(BME280_ReadData(&h, &d) == BME280_OK);
    assert(tick == 6U);
}

static void test_markers_and_sign(void)
{
    for (unsigned channel = 0; channel < 3; ++channel)
    {
        fixture();
        BME280_Handle_t h = init();
        BME280_Data_t d = {1, 2, 3}, before = d;
        if (channel == 0)
            put20(0xF7, 0x80000);
        if (channel == 1)
            put20(0xFA, 0x80000);
        if (channel == 2)
        {
            regs[0xFD] = 0x80;
            regs[0xFE] = 0;
        }
        assert(BME280_ReadData(&h, &d) == BME280_ERROR_NOT_READY);
        assert(memcmp(&d, &before, sizeof(d)) == 0);
    }
    fixture();
    regs[0xE4] = 0xF0;
    regs[0xE5] = 0x0F;
    regs[0xE6] = 0x80;
    regs[0xE7] = 0x80;
    BME280_Handle_t h = init();
    assert(h.calibration.dig_H4 == -241);
    assert(h.calibration.dig_H5 == -2048);
    assert(h.calibration.dig_H6 == -128);
    fixture();
    assert(BME280_Init(&h, &bus, 0x77) == BME280_OK);
}

/* Exercise the HAL-free entry point, including a context-free platform. */
static BME280_Status_t portable_status(HAL_StatusTypeDef status)
{
    if (status == HAL_OK)
        return BME280_OK;
    if (status == HAL_TIMEOUT)
        return BME280_ERROR_TIMEOUT;
    return BME280_ERROR_I2C;
}

static BME280_Status_t portable_read(void *context, uint8_t address, uint8_t reg, uint8_t *data,
                                     uint16_t length, uint32_t timeout)
{
    assert(context == NULL);
    return portable_status(HAL_I2C_Mem_Read(&bus, (uint16_t)((uint16_t)address << 1U), reg,
                                            I2C_MEMADD_SIZE_8BIT, data, length, timeout));
}

static BME280_Status_t portable_write(void *context, uint8_t address, uint8_t reg,
                                      const uint8_t *data, uint16_t length, uint32_t timeout)
{
    uint8_t value = *data;
    assert(context == NULL && length == 1U);
    return portable_status(HAL_I2C_Mem_Write(&bus, (uint16_t)((uint16_t)address << 1U), reg,
                                             I2C_MEMADD_SIZE_8BIT, &value, length, timeout));
}

static uint32_t portable_tick(void *context)
{
    assert(context == NULL);
    return HAL_GetTick();
}

static void portable_delay(void *context, uint32_t delay)
{
    assert(context == NULL);
    HAL_Delay(delay);
}

static void test_portable_bus(void)
{
    fixture();
    BME280_Bus_t platform = {NULL, portable_read, portable_write, portable_tick, portable_delay};
    BME280_Handle_t h;
    assert(BME280_InitWithBus(NULL, &platform, 0x76) == BME280_ERROR_NULL_POINTER);
    assert(BME280_InitWithBus(&h, NULL, 0x76) == BME280_ERROR_NULL_POINTER);
    assert(calls == 0U);
    assert(BME280_InitWithBus(&h, &platform, 0x76) == BME280_OK);
    assert(h.i2c == NULL && h.initialized);
    BME280_Data_t data;
    assert(BME280_ReadData(&h, &data) == BME280_OK);
    assert(fabsf(data.temperature_c - 25.08f) < 0.001f);
    BME280_Handle_t saved = h;
    for (unsigned i = 0U; i < 4U; ++i)
    {
        BME280_Bus_t invalid = platform;
        switch (i)
        {
        case 0:
            invalid.read = NULL;
            break;
        case 1:
            invalid.write = NULL;
            break;
        case 2:
            invalid.get_tick = NULL;
            break;
        default:
            invalid.delay_ms = NULL;
            break;
        }
        unsigned before = calls;
        assert(BME280_InitWithBus(&h, &invalid, 0x76) == BME280_ERROR_INVALID_PARAM);
        assert(calls == before && memcmp(&h, &saved, sizeof(h)) == 0);
    }
    writes = 0U;
    assert(BME280_InitWithBus(&h, &h.bus, 0x76) == BME280_OK);
    writes = 0U;
    assert(BME280_STM32_Init(&h, &bus, 0x77) == BME280_OK);
}

int main(void)
{
    test_reference();
    test_arguments();
    test_faults();
    test_modes_and_time();
    test_markers_and_sign();
    test_portable_bus();
    puts("All BME280 host tests passed.");
    return 0;
}

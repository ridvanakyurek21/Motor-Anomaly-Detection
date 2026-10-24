#include "ina226_stm32.h"
#include <stddef.h>

static INA226_Status_t map(HAL_StatusTypeDef s)
{
    switch (s)
    {
    case HAL_OK:
        return INA226_OK;
    case HAL_TIMEOUT:
        return INA226_ERROR_TIMEOUT;
    case HAL_BUSY:
        return INA226_ERROR_BUSY;
    default:
        return INA226_ERROR_I2C;
    }
}

static INA226_Status_t read_reg(void *ctx, uint8_t addr, uint8_t reg, uint8_t *data, uint16_t n,
                                uint32_t timeout)
{
    return map(HAL_I2C_Mem_Read((I2C_HandleTypeDef *)ctx, (uint16_t)((uint16_t)addr << 1U), reg,
                                I2C_MEMADD_SIZE_8BIT, data, n, timeout));
}

static INA226_Status_t write_reg(void *ctx, uint8_t addr, uint8_t reg, const uint8_t *data,
                                 uint16_t n, uint32_t timeout)
{
    if (n != 2U)
        return INA226_ERROR_PARAM;
    uint8_t copy[2] = {data[0], data[1]};
    return map(HAL_I2C_Mem_Write((I2C_HandleTypeDef *)ctx, (uint16_t)((uint16_t)addr << 1U), reg,
                                 I2C_MEMADD_SIZE_8BIT, copy, 2U, timeout));
}

static uint32_t tick(void *ctx)
{
    (void)ctx;
    return HAL_GetTick();
}

static void delay(void *ctx, uint32_t ms)
{
    (void)ctx;
    HAL_Delay(ms);
}

INA226_Status_t INA226_STM32_Init(INA226_Handle_t *h, I2C_HandleTypeDef *i2c, uint8_t addr,
                                  const INA226_Config_t *c)
{
    if (!h || !i2c || !c)
        return INA226_ERROR_NULL;
    if (i2c->Init.AddressingMode != I2C_ADDRESSINGMODE_7BIT ||
        (i2c->Init.ClockSpeed != 100000U && i2c->Init.ClockSpeed != 400000U))
        return INA226_ERROR_PARAM;
    INA226_Bus_t bus = {i2c, read_reg, write_reg, tick, delay};
    return INA226_InitWithBus(h, &bus, addr, c);
}

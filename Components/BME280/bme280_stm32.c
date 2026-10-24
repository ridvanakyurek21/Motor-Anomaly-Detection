/** @file bme280_stm32.c @brief HAL transfers and millisecond time services. */
#include "bme280_stm32.h"
#include <stddef.h>

static BME280_Status_t MapHALStatus(HAL_StatusTypeDef status)
{
    if (status == HAL_OK)
        return BME280_OK;
    if (status == HAL_TIMEOUT)
        return BME280_ERROR_TIMEOUT;
    return BME280_ERROR_I2C;
}

static BME280_Status_t ReadRegisters(void *context, uint8_t address, uint8_t reg, uint8_t *data,
                                     uint16_t length, uint32_t timeout_ms)
{
    return MapHALStatus(HAL_I2C_Mem_Read((I2C_HandleTypeDef *)context,
                                         (uint16_t)((uint16_t)address << 1U), reg,
                                         I2C_MEMADD_SIZE_8BIT, data, length, timeout_ms));
}

static BME280_Status_t WriteRegisters(void *context, uint8_t address, uint8_t reg,
                                      const uint8_t *data, uint16_t length, uint32_t timeout_ms)
{
    /* Core only writes single registers. Copy for HAL's non-const API. */
    uint8_t value;
    if (length != 1U)
        return BME280_ERROR_INVALID_PARAM;
    value = data[0];
    return MapHALStatus(HAL_I2C_Mem_Write((I2C_HandleTypeDef *)context,
                                          (uint16_t)((uint16_t)address << 1U), reg,
                                          I2C_MEMADD_SIZE_8BIT, &value, 1U, timeout_ms));
}

static uint32_t GetTick(void *context)
{
    (void)context;
    return HAL_GetTick();
}

static void Delay(void *context, uint32_t ms)
{
    (void)context;
    HAL_Delay(ms);
}

BME280_Status_t BME280_Init(BME280_Handle_t *handle, I2C_HandleTypeDef *hi2c, uint8_t i2c_address)
{
    BME280_Bus_t bus;
    if ((handle == NULL) || (hi2c == NULL))
        return BME280_ERROR_NULL_POINTER;
    bus.context = hi2c;
    bus.read = ReadRegisters;
    bus.write = WriteRegisters;
    bus.get_tick = GetTick;
    bus.delay_ms = Delay;
    return BME280_InitWithBus(handle, &bus, i2c_address);
}

BME280_Status_t BME280_STM32_Init(BME280_Handle_t *handle, I2C_HandleTypeDef *hi2c,
                                  uint8_t i2c_address)
{
    return BME280_Init(handle, hi2c, i2c_address);
}

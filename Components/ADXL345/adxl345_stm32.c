/** @file adxl345_stm32.c @brief Bounded STM32F4 HAL I2C transfers. */
#include "adxl345_stm32.h"
#include <stddef.h>

static ADXL345_Status_t MapStatus(HAL_StatusTypeDef status)
{
    switch (status)
    {
    case HAL_OK:
        return ADXL345_OK;
    case HAL_TIMEOUT:
        return ADXL345_ERROR_TIMEOUT;
    case HAL_BUSY:
        return ADXL345_ERROR_BUSY;
    default:
        return ADXL345_ERROR_I2C;
    }
}

static ADXL345_Status_t ReadRegisters(void *context, uint8_t address, uint8_t reg, uint8_t *data,
                                      uint16_t length)
{
    return MapStatus(
        HAL_I2C_Mem_Read((I2C_HandleTypeDef *)context, (uint16_t)((uint16_t)address << 1U), reg,
                         I2C_MEMADD_SIZE_8BIT, data, length, ADXL345_STM32_I2C_TIMEOUT_MS));
}

static ADXL345_Status_t WriteRegisters(void *context, uint8_t address, uint8_t reg,
                                       const uint8_t *data, uint16_t length)
{
    /* HAL's write API is not const-correct; copy the small bounded transfer
     * rather than casting away const on caller-owned memory. */
    uint8_t buffer[3];
    if ((length == 0U) || (length > (uint16_t)sizeof(buffer)))
        return ADXL345_ERROR_INVALID_PARAM;
    for (uint16_t i = 0U; i < length; ++i)
        buffer[i] = data[i];
    return MapStatus(
        HAL_I2C_Mem_Write((I2C_HandleTypeDef *)context, (uint16_t)((uint16_t)address << 1U), reg,
                          I2C_MEMADD_SIZE_8BIT, buffer, length, ADXL345_STM32_I2C_TIMEOUT_MS));
}

ADXL345_Status_t ADXL345_STM32_Init(ADXL345_Handle_t *handle, I2C_HandleTypeDef *hi2c,
                                    uint8_t i2c_address)
{
    ADXL345_Bus_t bus;
    if ((handle == NULL) || (hi2c == NULL))
        return ADXL345_ERROR_NULL_POINTER;
    if ((hi2c->Init.AddressingMode != I2C_ADDRESSINGMODE_7BIT) ||
        ((hi2c->Init.ClockSpeed != 100000U) && (hi2c->Init.ClockSpeed != 400000U)))
        return ADXL345_ERROR_INVALID_PARAM;
    bus.context = hi2c;
    bus.read = ReadRegisters;
    bus.write = WriteRegisters;
    bus.max_rate = (hi2c->Init.ClockSpeed == 100000U) ? ADXL345_RATE_200_HZ : ADXL345_RATE_800_HZ;
    return ADXL345_Init(handle, &bus, i2c_address);
}

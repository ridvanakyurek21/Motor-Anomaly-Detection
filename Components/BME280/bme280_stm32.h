/** @file bme280_stm32.h @brief STM32F4 HAL I2C/time adapter for BME280. */
#ifndef BME280_STM32_H
#define BME280_STM32_H
#include "bme280.h"
#include "stm32f4xx_hal.h"
#ifdef __cplusplus
extern "C"
{
#endif

    /** Source-compatible STM32 initializer: same function name, arguments and
     * status codes as v1.1.0. Include THIS header instead of bme280.h at HAL call
     * sites. Configure/ReadData/GetDefaultConfig remain in bme280.h unchanged.
     * hi2c must be initialized and remain valid; running HAL tick required.
     * Does not reconfigure shared I2C pins/clocks/speed or other devices.
     * HAL_BUSY/HAL_ERROR map to ERROR_I2C, HAL_TIMEOUT to ERROR_TIMEOUT, as before.
     * No new startup checks, waits or register operations are introduced.
     * Recompile consumers: handle gained a copied callback table (ABI changed).
     * Driver-managed i2c context is now void*, not a typed HAL pointer.
     * Use main/task context and externally serialize shared bus/handle access. */
    BME280_Status_t BME280_Init(BME280_Handle_t *handle, I2C_HandleTypeDef *hi2c,
                                uint8_t i2c_address);

    /** Explicit STM32 spelling, same implementation and behavior as BME280_Init. */
    BME280_Status_t BME280_STM32_Init(BME280_Handle_t *handle, I2C_HandleTypeDef *hi2c,
                                      uint8_t i2c_address);
#ifdef __cplusplus
}
#endif
#endif

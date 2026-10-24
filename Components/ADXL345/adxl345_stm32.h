/** @file adxl345_stm32.h @brief STM32F4 HAL I2C adapter for portable ADXL345. */
#ifndef ADXL345_STM32_H
#define ADXL345_STM32_H
#include "adxl345.h"
#include "stm32f4xx_hal.h"
#ifdef __cplusplus
extern "C"
{
#endif

#define ADXL345_STM32_I2C_TIMEOUT_MS 100U

    /** Convenience Init. I2C must already be configured at 100 or 400 kHz,
     * 7-bit addressing; CS HIGH and SDO tied for address 0x53 or 0x1D.
     * Does not reinitialize the I2C bus, pins, clocks, interrupts or other devices.
     * 100 kHz limits ODR to 200 Hz; 400 kHz limits it to 800 Hz. The application
     * must also budget bandwidth shared with other devices, including BME280.
     * HAL handle must remain alive and its bus speed must stay unchanged.
     * Every HAL transfer has a 100 ms timeout; Init/Configure perform multiple
     * transfers, so this is not an end-to-end API deadline. Requires running tick.
     * Thread/main context only; externally serialize shared bus access. */
    ADXL345_Status_t ADXL345_STM32_Init(ADXL345_Handle_t *handle, I2C_HandleTypeDef *hi2c,
                                        uint8_t i2c_address);

#ifdef __cplusplus
}
#endif
#endif /* ADXL345_STM32_H */

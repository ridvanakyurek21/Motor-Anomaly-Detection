#ifndef INA226_STM32_H
#define INA226_STM32_H
#include "ina226.h"
#include "stm32f4xx_hal.h"
#ifdef __cplusplus
extern "C"
{
#endif
    /* Initialized HAL I2C handle supplied by caller: I2C1/2/3 are supported.
     * 7-bit addressing, 100/400kHz. No pin, clock, bus or NVIC reconfiguration.
     * address is UNshifted 0x40..0x4F. Handle must remain alive. Blocking main/task
     * API; externally serialize shared-bus access; functioning HAL tick required. */
    INA226_Status_t INA226_STM32_Init(INA226_Handle_t *, I2C_HandleTypeDef *, uint8_t,
                                      const INA226_Config_t *);
#ifdef __cplusplus
}
#endif
#endif

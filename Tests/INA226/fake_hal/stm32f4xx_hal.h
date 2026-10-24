#ifndef INA226_TEST_HAL_H
#define INA226_TEST_HAL_H
#include <stdint.h>

typedef enum
{
    HAL_OK,
    HAL_ERROR,
    HAL_BUSY,
    HAL_TIMEOUT
} HAL_StatusTypeDef;

typedef struct
{
    uint32_t ClockSpeed;
    uint32_t AddressingMode;
} I2C_InitTypeDef;

typedef struct
{
    I2C_InitTypeDef Init;
    void *user;
} I2C_HandleTypeDef;

#define I2C_ADDRESSINGMODE_7BIT 0x4000U
#define I2C_MEMADD_SIZE_8BIT 1U
HAL_StatusTypeDef HAL_I2C_Mem_Read(I2C_HandleTypeDef *, uint16_t, uint16_t, uint16_t, uint8_t *,
                                   uint16_t, uint32_t);
HAL_StatusTypeDef HAL_I2C_Mem_Write(I2C_HandleTypeDef *, uint16_t, uint16_t, uint16_t, uint8_t *,
                                    uint16_t, uint32_t);
uint32_t HAL_GetTick(void);
void HAL_Delay(uint32_t);
#endif

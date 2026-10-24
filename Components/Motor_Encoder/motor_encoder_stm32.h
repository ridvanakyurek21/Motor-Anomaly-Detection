#ifndef MOTOR_ENCODER_STM32_H
#define MOTOR_ENCODER_STM32_H
#include "motor_encoder.h"
#include "stm32f4xx_hal.h"
#ifdef __cplusplus
extern "C"
{
#endif
    typedef struct
    {
        ME_Handle tracker;
        TIM_HandleTypeDef *timer;
        uint8_t running;
    } ME_STM32_Handle;

    /* Zero-initialize handle before first use. Timer must already be initialized
     * with HAL_TIM_Encoder_Init: TI12, direct TI1/TI2, noninverted inputs,
     * IC prescalers DIV1, PSC=0, ARR=65535 (16 bit) or UINT32_MAX (TIM2/5).
     * GPIO/clocks/filters configured by application; dedicated timer exclusively
     * owned by this adapter. No interrupts or DMA; no reconfiguration while active.
     * Start rejects PWM/base configuration and already enabled timer/channels.
     * Existing project TIM2 is PWM: do not reuse it. Main/task serialized API only.
     * Stop before reusing/reinitializing the handle. A stopped timer loses tracking.
     * Running HAL tick required. Read frequently, display/average less frequently.
     */
    ME_Status ME_STM32_Start(ME_STM32_Handle *h, TIM_HandleTypeDef *timer, const ME_Config *c);
    ME_Status ME_STM32_Read(ME_STM32_Handle *h, ME_Data *out);
    ME_Status ME_STM32_Rebase(ME_STM32_Handle *h);
    ME_Status ME_STM32_Stop(ME_STM32_Handle *h);
#ifdef __cplusplus
}
#endif
#endif

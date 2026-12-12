#ifndef BTS7960_MOTOR_DRIVER_STM32_H
#define BTS7960_MOTOR_DRIVER_STM32_H
#include "bts7960_motor_driver.h"
#include "stm32f4xx_hal.h"
#ifdef __cplusplus
extern "C"
{
#endif
    typedef struct
    {
        TIM_HandleTypeDef *timer;
        uint32_t right_channel, left_channel;
        GPIO_TypeDef *right_enable_port, *left_enable_port;
        uint16_t right_enable_pin, left_enable_pin;
        uint32_t timer_clock_hz; /* actual timer kernel clock, NOT APB bus clock */
    } BTS7960_STM32_Hardware_t;

    typedef struct
    {
        BTS7960_Handle_t motor;
        BTS7960_STM32_Hardware_t hardware;
        uint32_t arr, psc, ccmr1, ccmr2, right_compare, left_compare;
        uint8_t attached, started; /* bit0=right, bit1=left */
    } BTS7960_STM32_Handle_t;

    /* Zero-init handle. Entire timer exclusively owned: two distinct CH1..CH4,
     * PWM1, active high, OC preload enabled, edge-aligned UP, no DMA/IT/slave/TRGO,
     * initial CEN/CCER off. GPIO EN pins preconfigured push-pull output LOW.
     * PWM GPIO alternate functions and RCC are application's responsibility.
     * Same GPIO pin for both EN supported if physically tied together.
     * ARR>=1, ARR+1 must fit CCR width (16-bit timer ARR<=65534).
     * PWM frequency <=25kHz, checked from supplied timer_clock_hz/PSC/ARR.
     * UG is generated with EN LOW on every update: resets timer phase, commits
     * preloaded CCRs. Do not share this timer with encoder/other PWM/timing tasks.
     * Init starts two PWM channels at zero and leaves bridges DISARMED/coast.
     * Use BTS7960_* APIs with &handle.motor; call Service periodically.
     */
    BTS7960_Status_t BTS7960_STM32_Init(BTS7960_STM32_Handle_t *, const BTS7960_STM32_Hardware_t *,
                                        const BTS7960_Config_t *);
    /* Always disable EN first; stop both PWM channels. If error, ownership may
     * remain for cleanup retry. Reinitialization only with physically stopped load. */
    BTS7960_Status_t BTS7960_STM32_Deinit(BTS7960_STM32_Handle_t *);
    /* Periodic hardware check (call with Service): the timer configuration captured at Init (ARR, PSC, CCMR,
     * CCER output enables, CEN, MOE) must be intact.  On a mismatch EN is forced LOW and BTS7960_ERROR_IO is
     * returned, so a corrupted PWM output is noticed at once instead of at the next motor command. */
    BTS7960_Status_t BTS7960_STM32_Check(BTS7960_STM32_Handle_t *);
#ifdef __cplusplus
}
#endif
#endif

#ifndef FAKE_HAL_H
#define FAKE_HAL_H
#include <stdint.h>

typedef struct
{
    uint32_t CR1, SMCR, CCMR1, CCER, ARR, PSC, DIER, CNT;
} TIM_TypeDef;

typedef struct
{
    TIM_TypeDef *Instance;
} TIM_HandleTypeDef;

extern TIM_TypeDef timer2, timer3, timer5;
#define TIM2 (&timer2)
#define TIM5 (&timer5)
#define IS_TIM_ENCODER_INTERFACE_INSTANCE(t) ((t) == TIM2 || (t) == TIM5 || (t) == &timer3)
#define TIM_SMCR_SMS 7U
#define TIM_SMCR_ECE 16384U
#define TIM_ENCODERMODE_TI12 3U
#define TIM_CCMR1_CC1S 3U
#define TIM_CCMR1_CC2S 768U
#define TIM_CCMR1_IC1PSC 12U
#define TIM_CCMR1_IC2PSC 3072U
#define TIM_CCMR1_CC1S_0 1U
#define TIM_CCMR1_CC2S_0 256U
#define TIM_CCER_CC1P 2U
#define TIM_CCER_CC1NP 8U
#define TIM_CCER_CC2P 32U
#define TIM_CCER_CC2NP 128U
#define TIM_CCER_CC1E 1U
#define TIM_CCER_CC2E 16U
#define TIM_CCER_CC3E 256U
#define TIM_CCER_CC4E 4096U
#define TIM_CR1_OPM 8U
#define TIM_CR1_CMS 96U
#define TIM_CR1_CEN 1U
#define TIM_CHANNEL_ALL 60U
#define __HAL_TIM_GET_COUNTER(t) ((t)->Instance->CNT)

typedef enum
{
    HAL_OK,
    HAL_ERROR
} HAL_StatusTypeDef;

uint32_t HAL_GetTick(void);
HAL_StatusTypeDef HAL_TIM_Encoder_Start(TIM_HandleTypeDef *, uint32_t);
HAL_StatusTypeDef HAL_TIM_Encoder_Stop(TIM_HandleTypeDef *, uint32_t);
#endif

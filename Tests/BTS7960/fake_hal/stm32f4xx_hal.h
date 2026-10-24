#ifndef BTS_FAKE_HAL_H
#define BTS_FAKE_HAL_H
#include <stdint.h>

typedef enum
{
    HAL_OK,
    HAL_ERROR,
    HAL_BUSY,
    HAL_TIMEOUT
} HAL_StatusTypeDef;

typedef enum
{
    GPIO_PIN_RESET,
    GPIO_PIN_SET
} GPIO_PinState;

typedef struct
{
    uint32_t MODER, OTYPER, ODR;
} GPIO_TypeDef;

typedef struct
{
    uint32_t CR1, CR2, SMCR, DIER, CCMR1, CCMR2, CCER, ARR, PSC, RCR, BDTR, CCR[4];
} TIM_TypeDef;

typedef struct
{
    TIM_TypeDef *Instance;
    unsigned ChannelState[4];
} TIM_HandleTypeDef;

extern TIM_TypeDef timer1, timer2, timer3;
extern GPIO_TypeDef gpioa, gpiob;
#define TIM_CHANNEL_1 0U
#define TIM_CHANNEL_2 4U
#define TIM_CHANNEL_3 8U
#define TIM_CHANNEL_4 12U
#define IS_GPIO_ALL_INSTANCE(p) ((p) == &gpioa || (p) == &gpiob)
#define IS_TIM_CCX_INSTANCE(t, c)                                                                  \
    (((t) == &timer1 || (t) == &timer2 || (t) == &timer3) && (c) <= 12U)
#define IS_TIM_32B_COUNTER_INSTANCE(t) ((t) == &timer2)
#define IS_TIM_BREAK_INSTANCE(t) ((t) == &timer1)
#define TIM_CR1_CEN 1U
#define TIM_CR1_UDIS 2U
#define TIM_CR1_OPM 8U
#define TIM_CR1_DIR 16U
#define TIM_CR1_CMS 96U
#define TIM_SMCR_SMS 7U
#define TIM_SMCR_ECE 16384U
#define TIM_CR2_MMS 112U
#define TIM_BDTR_MOE 32768U
#define TIM_EVENTSOURCE_UPDATE 1U
#define TIM_FLAG_UPDATE 1U
#define HAL_TIM_CHANNEL_STATE_READY 1U
#define TIM_CHANNEL_STATE_GET(t, c) ((t)->ChannelState[(c) / 4U])
#define __HAL_TIM_GET_COMPARE(t, c) ((t)->Instance->CCR[(c) / 4U])
void fake_set(TIM_HandleTypeDef *, uint32_t, uint32_t);
HAL_StatusTypeDef HAL_TIM_GenerateEvent(TIM_HandleTypeDef *, uint32_t);
#define __HAL_TIM_SET_COMPARE(t, c, v) fake_set(t, c, v)
#define __HAL_TIM_CLEAR_FLAG(t, f) ((void)(t), (void)(f))
void HAL_GPIO_WritePin(GPIO_TypeDef *, uint16_t, GPIO_PinState);
HAL_StatusTypeDef HAL_TIM_PWM_Start(TIM_HandleTypeDef *, uint32_t);
HAL_StatusTypeDef HAL_TIM_PWM_Stop(TIM_HandleTypeDef *, uint32_t);
uint32_t HAL_GetTick(void);
#endif

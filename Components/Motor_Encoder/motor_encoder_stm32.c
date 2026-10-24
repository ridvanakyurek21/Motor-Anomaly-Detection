#include "motor_encoder_stm32.h"
#include <stddef.h>

static int configured(TIM_HandleTypeDef *t, const ME_Config *c)
{
    if (!t || !c || !t->Instance || !IS_TIM_ENCODER_INTERFACE_INSTANCE(t->Instance))
        return 0;
    TIM_TypeDef *r = t->Instance;
    uint32_t expected = (r == TIM2 || r == TIM5) ? UINT32_MAX : UINT16_MAX;
    return c->counter_max == expected && r->ARR == expected && r->PSC == 0U &&
           (r->SMCR & (TIM_SMCR_SMS | TIM_SMCR_ECE)) == TIM_ENCODERMODE_TI12 &&
           (r->CCMR1 & (TIM_CCMR1_CC1S | TIM_CCMR1_CC2S | TIM_CCMR1_IC1PSC | TIM_CCMR1_IC2PSC)) ==
               (TIM_CCMR1_CC1S_0 | TIM_CCMR1_CC2S_0) &&
           (r->CCER & (TIM_CCER_CC1P | TIM_CCER_CC1NP | TIM_CCER_CC2P | TIM_CCER_CC2NP)) == 0U &&
           (r->CR1 & (TIM_CR1_OPM | TIM_CR1_CMS)) == 0U && r->DIER == 0U;
}

/* Keep counter and tick in the same millisecond, even across preemption.
 * At most three attempts; caller may retry on a busy tick boundary. */
static int snapshot(TIM_HandleTypeDef *t, uint32_t *count, uint32_t *tick)
{
    for (unsigned i = 0; i < 3U; i++)
    {
        uint32_t before = HAL_GetTick();
        uint32_t n = __HAL_TIM_GET_COUNTER(t);
        uint32_t after = HAL_GetTick();
        if (before == after)
        {
            *count = n;
            *tick = after;
            return 1;
        }
    }
    return 0;
}

ME_Status ME_STM32_Start(ME_STM32_Handle *h, TIM_HandleTypeDef *t, const ME_Config *c)
{
    if (!h || h->running || !configured(t, c))
        return ME_INVALID;
    if ((t->Instance->CR1 & TIM_CR1_CEN) ||
        (t->Instance->CCER & (TIM_CCER_CC1E | TIM_CCER_CC2E | TIM_CCER_CC3E | TIM_CCER_CC4E)))
        return ME_INVALID;
    ME_Handle next;
    uint32_t count, tick;
    if (!snapshot(t, &count, &tick))
        return ME_NO_TIME;
    ME_Status s = ME_Init(&next, c, count, tick);
    if (s != ME_OK)
        return s;
    if (HAL_TIM_Encoder_Start(t, TIM_CHANNEL_ALL) != HAL_OK)
        return ME_HARDWARE;
    /* Baseline is sampled after start; initial sub-call movement defines zero. */
    if (!snapshot(t, &count, &tick))
    {
        /* Retain ownership so caller can Stop if cleanup ever fails. */
        h->tracker = next;
        h->tracker.lost = 1U;
        h->timer = t;
        h->running = 1U;
        if (HAL_TIM_Encoder_Stop(t, TIM_CHANNEL_ALL) == HAL_OK)
            h->running = 0U;
        return ME_HARDWARE;
    }
    (void)ME_Rebase(&next, count, tick);
    h->tracker = next;
    h->timer = t;
    h->running = 1U;
    return ME_OK;
}

ME_Status ME_STM32_Read(ME_STM32_Handle *h, ME_Data *out)
{
    if (!h || !out)
        return ME_INVALID;
    if (!h->running)
        return ME_NOT_READY;
    if (!configured(h->timer, &h->tracker.config) || !(h->timer->Instance->CR1 & TIM_CR1_CEN) ||
        (h->timer->Instance->CCER & (TIM_CCER_CC1E | TIM_CCER_CC2E)) !=
            (TIM_CCER_CC1E | TIM_CCER_CC2E))
    {
        h->tracker.lost = 1U;
        return ME_HARDWARE;
    }
    /* Order explicitly: capture counter, then timestamp. */
    uint32_t count, tick;
    if (!snapshot(h->timer, &count, &tick))
        return ME_NO_TIME;
    return ME_Update(&h->tracker, count, tick, out);
}

ME_Status ME_STM32_Rebase(ME_STM32_Handle *h)
{
    if (!h || !h->running)
        return ME_NOT_READY;
    if (!configured(h->timer, &h->tracker.config) || !(h->timer->Instance->CR1 & TIM_CR1_CEN) ||
        (h->timer->Instance->CCER & (TIM_CCER_CC1E | TIM_CCER_CC2E)) !=
            (TIM_CCER_CC1E | TIM_CCER_CC2E))
        return ME_HARDWARE;
    uint32_t count, tick;
    if (!snapshot(h->timer, &count, &tick))
        return ME_NO_TIME;
    return ME_Rebase(&h->tracker, count, tick);
}

ME_Status ME_STM32_Stop(ME_STM32_Handle *h)
{
    if (!h || !h->running)
        return ME_NOT_READY;
    if (HAL_TIM_Encoder_Stop(h->timer, TIM_CHANNEL_ALL) != HAL_OK)
        return ME_HARDWARE;
    h->running = 0U;
    h->tracker.lost = 1U;
    return ME_OK;
}

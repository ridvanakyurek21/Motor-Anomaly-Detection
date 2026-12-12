#include "bts7960_motor_driver_stm32.h"
#include <stddef.h>

static int channel(uint32_t c)
{
    return c == TIM_CHANNEL_1 || c == TIM_CHANNEL_2 || c == TIM_CHANNEL_3 || c == TIM_CHANNEL_4;
}

static int pin(GPIO_TypeDef *p, uint16_t n)
{
    if (!p || !IS_GPIO_ALL_INSTANCE(p) || !n || (n & (uint16_t)(n - 1U)))
        return 0;
    unsigned index = 0U;
    while (((uint32_t)n >> index) != 1U)
        index++;
    return ((p->MODER >> (2U * index)) & 3U) == 1U && !(p->OTYPER & n);
}

static uint32_t ccr(TIM_HandleTypeDef *t, uint32_t ch)
{
    return __HAL_TIM_GET_COMPARE(t, ch);
}

static uint32_t output_mask(uint32_t ch)
{
    return 1U << ch;
}

static int mode(TIM_HandleTypeDef *t, uint32_t ch)
{
    uint32_t value = ch < TIM_CHANNEL_3 ? t->Instance->CCMR1 : t->Instance->CCMR2;
    unsigned shift = (ch == TIM_CHANNEL_2 || ch == TIM_CHANNEL_4) ? 8U : 0U;
    /* CCxS=00, fast disabled, PWM1=110, preload=1. OC clear disabled. */
    return ((value >> shift) & 0xFFU) == 0x68U;
}

static int base(const BTS7960_STM32_Hardware_t *hw)
{
    if (!hw || !hw->timer || !hw->timer->Instance || !channel(hw->right_channel) ||
        !channel(hw->left_channel) || hw->right_channel == hw->left_channel ||
        !IS_TIM_CCX_INSTANCE(hw->timer->Instance, hw->right_channel) ||
        !IS_TIM_CCX_INSTANCE(hw->timer->Instance, hw->left_channel) ||
        !pin(hw->right_enable_port, hw->right_enable_pin) ||
        !pin(hw->left_enable_port, hw->left_enable_pin) || !hw->timer_clock_hz)
        return 0;
    TIM_TypeDef *r = hw->timer->Instance;
    uint32_t max = IS_TIM_32B_COUNTER_INSTANCE(r) ? UINT32_MAX - 1U : UINT16_MAX - 1U;
    if (r->ARR < 1U || r->ARR > max || r->PSC > 65535U || r->DIER ||
        (r->CR1 & (TIM_CR1_DIR | TIM_CR1_CMS | TIM_CR1_OPM | TIM_CR1_UDIS)) ||
        (r->SMCR & (TIM_SMCR_SMS | TIM_SMCR_ECE)) || (r->CR2 & TIM_CR2_MMS))
        return 0;
    if (IS_TIM_BREAK_INSTANCE(r) && r->RCR != 0U)
        return 0;
    uint64_t divisor = ((uint64_t)r->PSC + 1U) * ((uint64_t)r->ARR + 1U);
    if ((uint64_t)hw->timer_clock_hz > 25000U * divisor)
        return 0;
    return mode(hw->timer, hw->right_channel) && mode(hw->timer, hw->left_channel);
}

static int healthy(BTS7960_STM32_Handle_t *h)
{
    if (!base(&h->hardware))
        return 0;
    TIM_TypeDef *r = h->hardware.timer->Instance;
    uint32_t expected = 0U;
    if (h->started & 1U)
        expected |= output_mask(h->hardware.right_channel);
    if (h->started & 2U)
        expected |= output_mask(h->hardware.left_channel);
    if (r->ARR != h->arr || r->PSC != h->psc || r->CCMR1 != h->ccmr1 || r->CCMR2 != h->ccmr2 ||
        (r->CCER & 0xFFFFU) != expected)
        return 0;
    if (h->started && !(r->CR1 & TIM_CR1_CEN))
        return 0;
    if (h->started && IS_TIM_BREAK_INSTANCE(r) && !(r->BDTR & TIM_BDTR_MOE))
        return 0;
    return 1;
}

static void disable(BTS7960_STM32_Handle_t *h)
{
    HAL_GPIO_WritePin(h->hardware.right_enable_port, h->hardware.right_enable_pin, GPIO_PIN_RESET);
    HAL_GPIO_WritePin(h->hardware.left_enable_port, h->hardware.left_enable_pin, GPIO_PIN_RESET);
}

static BTS7960_Status_t enable_io(void *ctx, uint8_t enabled)
{
    BTS7960_STM32_Handle_t *h = ctx;
    if (!enabled)
    {
        disable(h);
        return BTS7960_OK;
    }
    if (h->started != 3U || !healthy(h) ||
        ccr(h->hardware.timer, h->hardware.right_channel) != h->right_compare ||
        ccr(h->hardware.timer, h->hardware.left_channel) != h->left_compare ||
        (h->right_compare && h->left_compare))
    {
        disable(h);
        return BTS7960_ERROR_IO;
    }
    HAL_GPIO_WritePin(h->hardware.right_enable_port, h->hardware.right_enable_pin, GPIO_PIN_SET);
    HAL_GPIO_WritePin(h->hardware.left_enable_port, h->hardware.left_enable_pin, GPIO_PIN_SET);
    return BTS7960_OK;
}

static BTS7960_Status_t pwm_io(void *ctx, uint16_t right, uint16_t left)
{
    BTS7960_STM32_Handle_t *h = ctx;
    if (right > 10000U || left > 10000U || (right && left))
        return BTS7960_ERROR_PARAM;
    /* EN off is enforced here too, not merely trusted from the portable core. */
    disable(h);
    if (!healthy(h))
        return BTS7960_ERROR_IO;
    uint32_t r, l;
    (void)BTS7960_ComputeCompare(h->arr + 1U, right, &r);
    (void)BTS7960_ComputeCompare(h->arr + 1U, left, &l);
    __HAL_TIM_SET_COMPARE(h->hardware.timer, h->hardware.right_channel, r);
    __HAL_TIM_SET_COMPARE(h->hardware.timer, h->hardware.left_channel, l);
    if (HAL_TIM_GenerateEvent(h->hardware.timer, TIM_EVENTSOURCE_UPDATE) != HAL_OK)
        return BTS7960_ERROR_IO;
    __HAL_TIM_CLEAR_FLAG(h->hardware.timer, TIM_FLAG_UPDATE);
    h->right_compare = r;
    h->left_compare = l;
    if (ccr(h->hardware.timer, h->hardware.right_channel) != r ||
        ccr(h->hardware.timer, h->hardware.left_channel) != l)
        return BTS7960_ERROR_IO;
    return BTS7960_OK;
}

static uint32_t tick_io(void *ctx)
{
    (void)ctx;
    return HAL_GetTick();
}

BTS7960_Status_t BTS7960_STM32_Init(BTS7960_STM32_Handle_t *h, const BTS7960_STM32_Hardware_t *hw,
                                    const BTS7960_Config_t *c)
{
    if (!h || !hw || !c)
        return BTS7960_ERROR_NULL;
    if (h->attached || h->motor.initialized || !base(hw) || !c->reversal_guard_ms ||
        c->reversal_guard_ms > 60000U || c->command_timeout_ms > 60000U || c->invert > 1U)
        return BTS7960_ERROR_PARAM;
    TIM_TypeDef *r = hw->timer->Instance;
    if ((r->CR1 & TIM_CR1_CEN) || (r->CCER & 0xFFFFU))
        return BTS7960_ERROR_PARAM;
    if (TIM_CHANNEL_STATE_GET(hw->timer, hw->right_channel) != HAL_TIM_CHANNEL_STATE_READY ||
        TIM_CHANNEL_STATE_GET(hw->timer, hw->left_channel) != HAL_TIM_CHANNEL_STATE_READY)
        return BTS7960_ERROR_PARAM;
    h->hardware = *hw;
    h->arr = r->ARR;
    h->psc = r->PSC;
    h->ccmr1 = r->CCMR1;
    h->ccmr2 = r->CCMR2;
    h->attached = 1U;
    h->started = 0U;
    disable(h);
    if (pwm_io(h, 0U, 0U) != BTS7960_OK)
        return BTS7960_ERROR_IO;
    if (HAL_TIM_PWM_Start(hw->timer, hw->right_channel) != HAL_OK)
        return BTS7960_ERROR_IO;
    h->started |= 1U;
    if (HAL_TIM_PWM_Start(hw->timer, hw->left_channel) != HAL_OK)
    {
        disable(h);
        if (HAL_TIM_PWM_Stop(hw->timer, hw->right_channel) == HAL_OK)
            h->started = 0U;
        return BTS7960_ERROR_IO;
    }
    h->started |= 2U;
    BTS7960_IO_t io = {h, enable_io, pwm_io, tick_io};
    return BTS7960_Init(&h->motor, &io, c);
}

BTS7960_Status_t BTS7960_STM32_Check(BTS7960_STM32_Handle_t *h)
{
    if (!h)
        return BTS7960_ERROR_NULL;
    if (!h->attached)
        return BTS7960_ERROR_NOT_INITIALIZED;
    if (h->started != 3U || !healthy(h))
    {
        disable(h);
        return BTS7960_ERROR_IO;
    }
    return BTS7960_OK;
}

BTS7960_Status_t BTS7960_STM32_Deinit(BTS7960_STM32_Handle_t *h)
{
    if (!h)
        return BTS7960_ERROR_NULL;
    if (!h->attached)
        return BTS7960_ERROR_NOT_INITIALIZED;
    disable(h);
    BTS7960_Status_t result = BTS7960_OK;
    if (h->motor.initialized)
    {
        h->motor.armed = 0U;
        h->motor.command = 0;
        h->motor.braking = 0U;
        h->motor.fault = BTS7960_ERROR_FAULT;
    }
    /* Disable EN independently of timer validity; always try both cleanup calls. */
    if (h->started & 1U)
    {
        if (HAL_TIM_PWM_Stop(h->hardware.timer, h->hardware.right_channel) == HAL_OK)
            h->started &= (uint8_t)~1U;
        else
            result = BTS7960_ERROR_IO;
    }
    if (h->started & 2U)
    {
        if (HAL_TIM_PWM_Stop(h->hardware.timer, h->hardware.left_channel) == HAL_OK)
            h->started &= (uint8_t)~2U;
        else
            result = BTS7960_ERROR_IO;
    }
    if (result == BTS7960_OK)
    {
        h->attached = 0U;
        h->motor.initialized = 0U;
    }
    return result;
}

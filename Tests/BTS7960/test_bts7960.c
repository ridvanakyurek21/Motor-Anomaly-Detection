#include "bts7960_motor_driver_stm32.h"
#include <assert.h>
#include <math.h>
#include <limits.h>
#include <stdio.h>
#include <string.h>
TIM_TypeDef timer1, timer2, timer3;
GPIO_TypeDef gpioa, gpiob;
static uint32_t now, active[4];
static unsigned start_calls, stop_calls, fail_start, fail_stop, events, fail_event;

static int enabled(void)
{
    return (gpioa.ODR & 1U) != 0U || (gpiob.ODR & 2U) != 0U;
}

uint32_t HAL_GetTick(void)
{
    return now;
}

void HAL_GPIO_WritePin(GPIO_TypeDef *p, uint16_t n, GPIO_PinState s)
{
    if (s == GPIO_PIN_SET)
        p->ODR |= n;
    else
        p->ODR &= ~(uint32_t)n;
}

void fake_set(TIM_HandleTypeDef *t, uint32_t c, uint32_t v)
{
    assert(!enabled());
    t->Instance->CCR[c / 4U] = v;
}

HAL_StatusTypeDef HAL_TIM_GenerateEvent(TIM_HandleTypeDef *t, uint32_t e)
{
    assert(!enabled() && e == 1U);
    events++;
    if (events == fail_event)
        return HAL_BUSY;
    memcpy(active, t->Instance->CCR, sizeof active);
    return HAL_OK;
}

HAL_StatusTypeDef HAL_TIM_PWM_Start(TIM_HandleTypeDef *t, uint32_t c)
{
    start_calls++;
    if (start_calls == fail_start)
        return HAL_ERROR;
    t->Instance->CCER |= 1U << c;
    t->Instance->CR1 |= 1U;
    t->Instance->BDTR |= 32768U;
    t->ChannelState[c / 4U] = 2U;
    return HAL_OK;
}

HAL_StatusTypeDef HAL_TIM_PWM_Stop(TIM_HandleTypeDef *t, uint32_t c)
{
    stop_calls++;
    if (stop_calls == fail_stop)
        return HAL_ERROR;
    t->Instance->CCER &= ~(1U << c);
    t->ChannelState[c / 4U] = 1U;
    if (!t->Instance->CCER)
        t->Instance->CR1 &= ~1U;
    return HAL_OK;
}

typedef struct
{
    uint16_t r, l;
    uint8_t en;
    unsigned ops, fail;
    uint32_t ms;
    uint8_t fail_after_enable;
} IO;

static BTS7960_Status_t en(void *ctx, uint8_t v)
{
    IO *i = ctx;
    i->ops++;
    if (i->ops == i->fail)
    {
        if (v && i->fail_after_enable)
            i->en = 1U;
        return BTS7960_ERROR_IO;
    }
    if (v)
        assert(!(i->r && i->l));
    i->en = v;
    return BTS7960_OK;
}

static BTS7960_Status_t pwm(void *ctx, uint16_t r, uint16_t l)
{
    IO *i = ctx;
    i->ops++;
    assert(!i->en);
    assert(!(r && l));
    if (i->ops == i->fail)
        return BTS7960_ERROR_IO;
    i->r = r;
    i->l = l;
    return BTS7960_OK;
}

static uint32_t tick(void *ctx)
{
    return ((IO *)ctx)->ms;
}

static void core_init(IO *i, BTS7960_Handle_t *h, unsigned invert)
{
    memset(i, 0, sizeof *i);
    memset(h, 0, sizeof *h);
    BTS7960_Config_t c;
    BTS7960_GetDefaultConfig(&c);
    c.invert = (uint8_t)invert;
    BTS7960_IO_t io = {i, en, pwm, tick};
    assert(BTS7960_Init(h, &io, &c) == BTS7960_OK && !i->en);
    assert(BTS7960_Arm(h) == BTS7960_OK && !i->en);
}

static void numeric(void)
{
    unsigned cases = 0;
    uint32_t periods[] = {1U, 2U, 999U, 1000U, 65535U, UINT32_MAX};
    for (unsigned n = 0; n < 6U; n++)
        for (uint32_t d = 0; d <= 10000U; d++)
        {
            uint32_t out;
            assert(BTS7960_ComputeCompare(periods[n], (uint16_t)d, &out) == BTS7960_OK);
            uint32_t ref =
                (uint32_t)floorl((long double)periods[n] * (long double)d / 10000.0L + 0.5L);
            assert(out == ref && out <= periods[n]);
            cases++;
        }
    uint32_t unchanged = 123U;
    assert(BTS7960_ComputeCompare(0, 1, &unchanged) == BTS7960_ERROR_PARAM && unchanged == 123U);
    assert(BTS7960_ComputeCompare(100, 10001, &unchanged) == BTS7960_ERROR_PARAM);
    printf("%u integer PWM scaling/reference cases: PASS\n", cases);
}

static void duty_sweep(void)
{
    unsigned cases = 0;
    for (unsigned inv = 0; inv < 2U; inv++)
        for (int32_t duty = -10000; duty <= 10000; duty++)
        {
            IO io;
            BTS7960_Handle_t h;
            core_init(&io, &h, inv);
            assert(BTS7960_SetDuty(&h, duty) == BTS7960_OK);
            int32_t physical = inv ? -duty : duty;
            assert(io.r == (physical > 0 ? physical : 0));
            assert(io.l == (physical < 0 ? -physical : 0));
            assert(io.en == (duty != 0));
            assert(h.command == duty);
            cases++;
        }
    printf("%u full signed-duty/inversion cases: PASS\n", cases);
}

static void state_tests(void)
{
    IO io;
    BTS7960_Handle_t h;
    core_init(&io, &h, 0);
    io.ms = UINT32_MAX - 10U;
    assert(BTS7960_SetDuty(&h, 7000) == BTS7960_OK);
    assert(BTS7960_SetDuty(&h, -3000) == BTS7960_WAIT_REVERSAL && !io.en && !io.r && !io.l);
    io.ms = 20U;
    assert(BTS7960_SetDuty(&h, -3000) == BTS7960_WAIT_REVERSAL);
    assert(BTS7960_Coast(&h) == BTS7960_OK);
    assert(BTS7960_Disarm(&h) == BTS7960_OK);
    assert(BTS7960_Arm(&h) == BTS7960_OK);
    assert(BTS7960_SetDuty(&h, -3000) == BTS7960_WAIT_REVERSAL);
    io.ms = 89U;
    assert(BTS7960_SetDuty(&h, -3000) == BTS7960_OK && io.l == 3000);
    assert(BTS7960_Brake(&h) == BTS7960_OK && io.en && !io.r && !io.l);
    assert(BTS7960_SetDuty(&h, 3000) == BTS7960_WAIT_REVERSAL);
    assert(BTS7960_FaultStop(&h) == BTS7960_ERROR_FAULT && !io.en && !h.armed);
    assert(BTS7960_SetDuty(&h, -3000) == BTS7960_ERROR_FAULT);
    assert(BTS7960_ClearFault(&h) == BTS7960_OK && !h.armed);
    assert(BTS7960_SetDuty(&h, 3000) == BTS7960_ERROR_NOT_ARMED);
    assert(BTS7960_Arm(&h) == BTS7960_OK);
    assert(BTS7960_SetDuty(&h, 3000) == BTS7960_WAIT_REVERSAL);
    io.ms = 189U;
    assert(BTS7960_SetDuty(&h, 3000) == BTS7960_OK);
    io.ms = 688U;
    assert(BTS7960_Service(&h) == BTS7960_OK);
    assert(BTS7960_Arm(&h) == BTS7960_OK); /* cannot refresh watchdog */
    io.ms = 689U;
    assert(BTS7960_Service(&h) == BTS7960_ERROR_TIMEOUT && !io.en && !h.armed);
    assert(BTS7960_SetDuty(&h, 3000) == BTS7960_ERROR_FAULT);
    assert(BTS7960_SetDuty(&h, 0) == BTS7960_OK && h.fault == BTS7960_ERROR_TIMEOUT);
    unsigned ops = io.ops;
    assert(BTS7960_SetDuty(&h, INT32_MIN) == BTS7960_ERROR_PARAM && io.ops == ops);
    assert(BTS7960_SetDuty(&h, INT32_MAX) == BTS7960_ERROR_PARAM && io.ops == ops);
    puts("Coast/brake, direction guard, wrap, watchdog and latched fault state: PASS");
}

static void failures(void)
{
    for (unsigned fail = 1; fail <= 3U; fail++)
    {
        IO io;
        BTS7960_Handle_t h;
        core_init(&io, &h, 0);
        io.fail = io.ops + fail;
        assert(BTS7960_SetDuty(&h, 7000) == BTS7960_ERROR_IO);
        assert(!io.en && !io.r && !io.l && !h.armed && h.fault == BTS7960_ERROR_IO);
        assert(BTS7960_Arm(&h) == BTS7960_ERROR_FAULT);
        io.fail = 0;
        assert(BTS7960_ClearFault(&h) == BTS7960_OK);
    }
    IO io;
    BTS7960_Handle_t h;
    core_init(&io, &h, 0);
    io.fail_after_enable = 1U;
    io.fail = io.ops + 3U;
    assert(BTS7960_SetDuty(&h, 5000) == BTS7960_ERROR_IO && !io.en);
    io.fail = 0;
    assert(BTS7960_ClearFault(&h) == BTS7960_OK);
    assert(BTS7960_Arm(&h) == BTS7960_OK);
    assert(BTS7960_SetDuty(&h, -5000) == BTS7960_WAIT_REVERSAL);
    io.ms = 100U;
    assert(BTS7960_SetDuty(&h, -5000) == BTS7960_OK);
    puts("Portable callback failures, partial-enable history and best-effort stop: PASS");
}

static BTS7960_STM32_Hardware_t setup(TIM_HandleTypeDef *t, TIM_TypeDef *r)
{
    memset(r, 0, sizeof *r);
    memset(t, 0, sizeof *t);
    t->Instance = r;
    r->ARR = 999;
    r->PSC = 83;
    r->CCMR1 = 0x6868U;
    r->CCMR2 = 0x6868U;
    for (unsigned k = 0; k < 4U; k++)
        t->ChannelState[k] = 1U;
    memset(&gpioa, 0, sizeof gpioa);
    memset(&gpiob, 0, sizeof gpiob);
    gpioa.MODER = 1U;
    gpiob.MODER = 4U;
    start_calls = stop_calls = fail_start = fail_stop = events = fail_event = 0;
    now = 0;
    BTS7960_STM32_Hardware_t hw = {t, 0U, 4U, &gpioa, &gpiob, 1U, 2U, 84000000U};
    return hw;
}

static void adapter(void)
{
    TIM_HandleTypeDef t;
    BTS7960_Config_t c;
    BTS7960_GetDefaultConfig(&c);
    for (unsigned ti = 0; ti < 3U; ti++)
        for (unsigned r = 0; r < 4U; r++)
            for (unsigned l = 0; l < 4U; l++)
            {
                if (r == l)
                    continue;
                TIM_TypeDef *timers[] = {&timer1, &timer2, &timer3};
                BTS7960_STM32_Hardware_t hw = setup(&t, timers[ti]);
                hw.right_channel = r * 4U;
                hw.left_channel = l * 4U;
                BTS7960_STM32_Handle_t h = {0};
                assert(BTS7960_STM32_Init(&h, &hw, &c) == BTS7960_OK && !enabled());
                assert(BTS7960_Arm(&h.motor) == BTS7960_OK);
                assert(BTS7960_SetDuty(&h.motor, 10000) == BTS7960_OK && active[r] == 1000U &&
                       active[l] == 0U);
                assert(enabled() && h.started == 3U && events >= 3U);
                assert(BTS7960_SetDuty(&h.motor, -5000) == BTS7960_WAIT_REVERSAL && !enabled());
                now = 100;
                assert(BTS7960_SetDuty(&h.motor, -5000) == BTS7960_OK && active[l] == 500U &&
                       active[r] == 0U);
                assert(BTS7960_STM32_Deinit(&h) == BTS7960_OK && !enabled() && !h.attached &&
                       !h.motor.initialized);
            }
    BTS7960_STM32_Hardware_t hw = setup(&t, &timer2);
    BTS7960_STM32_Handle_t h = {0};
    fail_start = 2U;
    assert(BTS7960_STM32_Init(&h, &hw, &c) == BTS7960_ERROR_IO && !enabled() && !h.started);
    assert(BTS7960_STM32_Deinit(&h) == BTS7960_OK);
    hw = setup(&t, &timer2);
    memset(&h, 0, sizeof h);
    fail_start = 2U;
    fail_stop = 1U;
    assert(BTS7960_STM32_Init(&h, &hw, &c) == BTS7960_ERROR_IO && h.started == 1U && !enabled());
    fail_stop = 0;
    assert(BTS7960_STM32_Deinit(&h) == BTS7960_OK);
    hw = setup(&t, &timer2);
    memset(&h, 0, sizeof h);
    assert(BTS7960_STM32_Init(&h, &hw, &c) == BTS7960_OK);
    assert(BTS7960_Arm(&h.motor) == BTS7960_OK);
    timer2.PSC++;
    assert(BTS7960_SetDuty(&h.motor, 5000) == BTS7960_ERROR_IO && !enabled());
    assert(BTS7960_STM32_Deinit(&h) == BTS7960_OK);
    /* periodic check: intact timer OK while running; lost MOE / output enable / CEN -> EN low + IO */
    assert(BTS7960_STM32_Check(NULL) == BTS7960_ERROR_NULL);
    for (unsigned upset = 0; upset < 4U; upset++)
    {
        hw = setup(&t, &timer1); /* TIM1: advanced timer with MOE, as on the board */
        memset(&h, 0, sizeof h);
        assert(BTS7960_STM32_Check(&h) == BTS7960_ERROR_NOT_INITIALIZED);
        assert(BTS7960_STM32_Init(&h, &hw, &c) == BTS7960_OK);
        assert(BTS7960_STM32_Check(&h) == BTS7960_OK);
        assert(BTS7960_Arm(&h.motor) == BTS7960_OK && BTS7960_SetDuty(&h.motor, 5000) == BTS7960_OK && enabled());
        assert(BTS7960_STM32_Check(&h) == BTS7960_OK && enabled());
        if (upset == 0U)
            timer1.BDTR &= ~TIM_BDTR_MOE;
        else if (upset == 1U)
            timer1.CCER = 0U;
        else if (upset == 2U)
            timer1.CR1 &= ~TIM_CR1_CEN;
        else
            timer1.ARR++;
        assert(BTS7960_STM32_Check(&h) == BTS7960_ERROR_IO && !enabled());
        assert(BTS7960_STM32_Deinit(&h) == BTS7960_OK);
    }
    puts("36 timer/channel mappings, preload commit, partial start cleanup and tamper detection: "
         "PASS");
}

static void random_sequences(void)
{
    uint32_t rng = 0x137ABCU;
    for (unsigned inv = 0; inv < 2U; inv++)
    {
        IO io;
        BTS7960_Handle_t h;
        core_init(&io, &h, inv);
        for (unsigned n = 0; n < 100000U; n++)
        {
            rng = rng * 1664525U + 1013904223U;
            io.ms += (rng >> 16U) % 701U;
            unsigned action = rng % 8U;
            BTS7960_Status_t st;
            if (action < 3U)
            {
                int32_t duty = (int32_t)((rng >> 8U) % 20001U) - 10000;
                st = BTS7960_SetDuty(&h, duty);
                if (st == BTS7960_OK)
                {
                    int32_t physical = inv ? -duty : duty;
                    assert(io.r == (physical > 0 ? physical : 0));
                    assert(io.l == (physical < 0 ? -physical : 0));
                    assert(io.en == (duty != 0));
                }
                if (st == BTS7960_WAIT_REVERSAL)
                    assert(!io.en && !io.r && !io.l);
            }
            else if (action == 3U)
            {
                st = BTS7960_Brake(&h);
                if (st == BTS7960_OK)
                    assert(io.en && !io.r && !io.l);
            }
            else if (action == 4U)
            {
                assert(BTS7960_Disarm(&h) == BTS7960_OK && !io.en);
            }
            else if (action == 5U)
            {
                (void)BTS7960_Arm(&h);
            }
            else if (action == 6U)
            {
                (void)BTS7960_FaultStop(&h);
                assert(!io.en && !h.armed);
            }
            else
            {
                assert(BTS7960_ClearFault(&h) == BTS7960_OK && !h.armed && !io.en);
            }
            assert(!(io.r && io.l));
            if (!h.armed || h.fault != BTS7960_OK)
                assert(!io.en);
        }
    }
    puts("200000 randomized command/state transitions: PASS");
}

static void reject_config(void)
{
    TIM_HandleTypeDef t;
    BTS7960_Config_t c;
    BTS7960_GetDefaultConfig(&c);
    for (unsigned n = 0; n < 14U; n++)
    {
        BTS7960_STM32_Hardware_t hw = setup(&t, &timer3);
        BTS7960_STM32_Handle_t h = {0};
        switch (n)
        {
        case 0:
            hw.left_channel = hw.right_channel;
            break;
        case 1:
            hw.right_channel = 99U;
            break;
        case 2:
            timer3.ARR = 65535U;
            break;
        case 3:
            timer3.ARR = 0U;
            break;
        case 4:
            timer3.PSC = 65536U;
            break;
        case 5:
            timer3.SMCR = 3U;
            break;
        case 6:
            timer3.DIER = 1U;
            break;
        case 7:
            timer3.CR1 = 16U;
            break;
        case 8:
            timer3.CCER = 2U;
            break;
        case 9:
            timer3.CCMR1 = 0U;
            break;
        case 10:
            gpioa.OTYPER = 1U;
            break;
        case 11:
            hw.right_enable_pin = 3U;
            break;
        case 12:
            hw.timer_clock_hz = 0U;
            break;
        default:
            timer3.PSC = 0;
            timer3.ARR = 10U;
            break;
        }
        assert(BTS7960_STM32_Init(&h, &hw, &c) == BTS7960_ERROR_PARAM && !h.attached &&
               start_calls == 0U);
    }
    BTS7960_STM32_Hardware_t hw = setup(&t, &timer2);
    BTS7960_STM32_Handle_t h = {0};
    fail_event = 1U;
    assert(BTS7960_STM32_Init(&h, &hw, &c) == BTS7960_ERROR_IO && !enabled());
    assert(BTS7960_STM32_Deinit(&h) == BTS7960_OK);
    hw = setup(&t, &timer2);
    memset(&h, 0, sizeof h);
    assert(BTS7960_STM32_Init(&h, &hw, &c) == BTS7960_OK);
    assert(BTS7960_Arm(&h.motor) == BTS7960_OK);
    fail_event = events + 1U;
    assert(BTS7960_SetDuty(&h.motor, 7000) == BTS7960_ERROR_IO && !enabled() && !h.motor.armed);
    fail_stop = stop_calls + 1U;
    assert(BTS7960_STM32_Deinit(&h) == BTS7960_ERROR_IO && h.attached && !enabled());
    fail_stop = 0;
    assert(BTS7960_STM32_Deinit(&h) == BTS7960_OK);
    puts("14 invalid hardware configurations, update-event failure and cleanup retry: PASS");
}

int main(void)
{
    numeric();
    duty_sweep();
    state_tests();
    failures();
    adapter();
    random_sequences();
    reject_config();
    return 0;
}

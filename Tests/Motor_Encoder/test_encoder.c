#include "motor_encoder_stm32.h"
#include <assert.h>
#include <math.h>
#include <limits.h>
#include <stdio.h>
#include <string.h>
TIM_TypeDef timer2, timer3, timer5;
static uint32_t tick, step_tick;
static int fail_start, fail_stop, starts, stops, step_after_start;

uint32_t HAL_GetTick(void)
{
    uint32_t v = tick;
    tick += step_tick;
    return v;
}

HAL_StatusTypeDef HAL_TIM_Encoder_Start(TIM_HandleTypeDef *t, uint32_t ch)
{
    assert(ch == TIM_CHANNEL_ALL);
    starts++;
    if (fail_start)
        return HAL_ERROR;
    if (step_after_start)
        step_tick = 1U;
    t->Instance->CR1 |= TIM_CR1_CEN;
    t->Instance->CCER |= 17U;
    return HAL_OK;
}

HAL_StatusTypeDef HAL_TIM_Encoder_Stop(TIM_HandleTypeDef *t, uint32_t ch)
{
    assert(ch == TIM_CHANNEL_ALL);
    stops++;
    if (fail_stop)
        return HAL_ERROR;
    t->Instance->CR1 &= ~1U;
    t->Instance->CCER &= ~17U;
    return HAL_OK;
}

static ME_Config config(uint32_t max)
{
    ME_Config c = {max, 3960U, 20000U, 1000U, 0U};
    return c;
}

static void near(double a, double b)
{
    assert(fabs(a - b) < 1e-8);
}

static void arithmetic(void)
{
    unsigned scenarios = 0;
    for (unsigned width = 0; width < 2U; width++)
    {
        uint32_t max = width ? UINT32_MAX : UINT16_MAX;
        ME_Config c = config(max);
        for (unsigned inv = 0; inv < 2U; inv++)
        {
            c.invert = (uint8_t)inv;
            for (unsigned j = 0; j < 100000U; j++)
            {
                uint32_t initial = j * 2654435761U;
                initial &= max;
                int64_t delta = (int64_t)(j % 4001U) - 2000;
                uint64_t mod = (uint64_t)max + 1U;
                uint32_t end =
                    (uint32_t)(((uint64_t)initial + mod + (uint64_t)(delta + 4000) - 4000U) % mod);
                ME_Handle h = {0};
                ME_Data d;
                assert(ME_Init(&h, &c, initial, UINT32_MAX - 50U) == ME_OK);
                assert(ME_Update(&h, end, 49U, &d) == ME_OK);
                int64_t expected = inv ? -delta : delta;
                assert(d.position_counts == expected && d.delta_counts == expected &&
                       d.elapsed_ms == 100U);
                near(d.rpm, (double)expected * 600.0 / 3960.0);
                near(d.turns, (double)expected / 3960.0);
                int64_t phase = (expected % 3960 + 3960) % 3960;
                near(d.angle_deg, (double)phase * 360.0 / 3960.0);
                assert(d.direction == (expected > 0) - (expected < 0));
                scenarios++;
            }
        }
    }
    printf("Arithmetic/reference cases: %u PASS\n", scenarios);
}

static void trajectory(void)
{
    uint32_t rng = 12345U;
    for (unsigned w = 0; w < 2U; w++)
    {
        ME_Config c = config(w ? UINT32_MAX : UINT16_MAX);
        ME_Handle h;
        ME_Data d;
        uint32_t count = c.counter_max - 3U, ms = UINT32_MAX - 3U;
        int64_t reference = 0;
        assert(ME_Init(&h, &c, count, ms) == ME_OK);
        for (unsigned i = 0; i < 100000U; i++)
        {
            rng = rng * 1664525U + 1013904223U;
            int64_t delta = (int64_t)(rng % 401U) - 200;
            reference += delta;
            count = (uint32_t)((uint64_t)((int64_t)count + delta) & c.counter_max);
            ms += 20U;
            assert(ME_Update(&h, count, ms, &d) == ME_OK);
            assert(d.position_counts == reference && d.delta_counts == delta);
        }
    }
    puts("Stateful randomized trajectories: 200000 PASS");
}

static void boundaries(void)
{
    ME_Handle h = {0};
    ME_Config c = config(UINT16_MAX);
    ME_Data d, old;
    memset(&d, 0xA5, sizeof d);
    memcpy(&old, &d, sizeof d);
    assert(ME_Update(&h, 0, 0, &d) == ME_NOT_READY);
    assert(ME_Init(&h, &c, 0, 0) == ME_OK);
    assert(ME_Update(&h, 1, 0, &d) == ME_NO_TIME);
    assert(memcmp(&d, &old, sizeof d) == 0 && h.previous_counter == 0U);
    assert(ME_Update(&h, 0, 1001, &d) == ME_TRACKING_LOST);
    assert(memcmp(&d, &old, sizeof d) == 0);
    assert(ME_Update(&h, 0, 1002, &d) == ME_TRACKING_LOST);
    assert(ME_Rebase(&h, 0, 0) == ME_OK);
    assert(ME_Update(&h, 32768U, 100, &d) == ME_TRACKING_LOST);
    assert(ME_Rebase(&h, 0, 0) == ME_OK);
    assert(ME_Update(&h, 100, 1, &d) == ME_TRACKING_LOST);
    assert(ME_Rebase(&h, 65535U, 0) == ME_OK);
    assert(ME_Update(&h, 0, 1, &d) == ME_OK && d.delta_counts == 1);
    assert(ME_Update(&h, 65535U, 2, &d) == ME_OK && d.position_counts == 0);
    h.position = INT64_MAX;
    assert(ME_Update(&h, 0, 3, &d) == ME_OVERFLOW);
    assert(ME_Rebase(&h, 1, 0) == ME_OK);
    h.position = INT64_MIN;
    assert(ME_Update(&h, 0, 1, &d) == ME_OVERFLOW);
    assert(ME_Rebase(&h, 0, 0) == ME_OK);
    assert(ME_Update(&h, 65536U, 1, &d) == ME_INVALID);
    ME_Handle saved = h;
    c.counts_per_turn = 0;
    assert(ME_Init(&h, &c, 0, 0) == ME_INVALID);
    assert(memcmp(&h, &saved, sizeof h) == 0);
    c = config(UINT16_MAX);
    c.max_gap_ms = 2000;
    assert(ME_Init(&h, &c, 0, 0) == ME_INVALID);
    c = config(UINT16_MAX);
    c.invert = 2;
    assert(ME_Init(&h, &c, 0, 0) == ME_INVALID);
    c = config(999U);
    assert(ME_Init(&h, &c, 0, 0) == ME_INVALID);
    c = config(UINT32_MAX);
    c.max_counts_per_second = UINT32_MAX;
    c.max_gap_ms = INT32_MAX;
    assert(ME_Init(&h, &c, 0, 0) == ME_INVALID);
    puts("Boundary, latching, overflow and transactional-output tests: PASS");
}

static void setup(TIM_TypeDef *r, uint32_t max)
{
    memset(r, 0, sizeof *r);
    r->SMCR = 3;
    r->CCMR1 = 257;
    r->ARR = max;
}

static void adapter(void)
{
    ME_STM32_Handle h = {0};
    ME_Data d;
    ME_Config c = config(UINT16_MAX);
    TIM_HandleTypeDef t = {&timer3};
    setup(&timer3, UINT16_MAX);
    assert(ME_STM32_Read(&h, &d) == ME_NOT_READY);
    uint32_t *regs[] = {&timer3.SMCR, &timer3.PSC,  &timer3.ARR, &timer3.CCMR1,
                        &timer3.CCER, &timer3.DIER, &timer3.CR1};
    uint32_t wrong[] = {0, 1, 999, 0, 2, 1, 8};
    for (unsigned i = 0; i < 7U; i++)
    {
        uint32_t v = *regs[i];
        *regs[i] = wrong[i];
        int n = starts;
        assert(ME_STM32_Start(&h, &t, &c) == ME_INVALID && starts == n);
        *regs[i] = v;
    }
    timer3.CR1 = 1;
    assert(ME_STM32_Start(&h, &t, &c) == ME_INVALID);
    timer3.CR1 = 0;
    fail_start = 1;
    assert(ME_STM32_Start(&h, &t, &c) == ME_HARDWARE && !h.running);
    fail_start = 0;
    step_tick = 1;
    assert(ME_STM32_Start(&h, &t, &c) == ME_NO_TIME);
    step_tick = 0;
    step_after_start = 1;
    assert(ME_STM32_Start(&h, &t, &c) == ME_HARDWARE && !h.running);
    step_tick = 0;
    fail_stop = 1;
    assert(ME_STM32_Start(&h, &t, &c) == ME_HARDWARE && h.running);
    step_after_start = 0;
    step_tick = 0;
    fail_stop = 0;
    assert(ME_STM32_Stop(&h) == ME_OK);
    tick = 0;
    assert(ME_STM32_Start(&h, &t, &c) == ME_OK);
    assert(ME_STM32_Start(&h, &t, &c) == ME_INVALID);
    tick = 100;
    timer3.CNT = 396;
    assert(ME_STM32_Read(&h, &d) == ME_OK);
    near(d.rpm, 60.0);
    step_tick = 1;
    assert(ME_STM32_Read(&h, &d) == ME_NO_TIME);
    step_tick = 0;
    timer3.PSC = 1;
    assert(ME_STM32_Read(&h, &d) == ME_HARDWARE);
    timer3.PSC = 0;
    assert(ME_STM32_Read(&h, &d) == ME_TRACKING_LOST);
    assert(ME_STM32_Rebase(&h) == ME_OK);
    fail_stop = 1;
    assert(ME_STM32_Stop(&h) == ME_HARDWARE && h.running);
    fail_stop = 0;
    assert(ME_STM32_Stop(&h) == ME_OK && !h.running);
    assert(ME_STM32_Read(&h, &d) == ME_NOT_READY);
    assert(ME_STM32_Stop(&h) == ME_NOT_READY);
    t.Instance = TIM2;
    c = config(UINT32_MAX);
    setup(TIM2, UINT32_MAX);
    assert(ME_STM32_Start(&h, &t, &c) == ME_OK);
    assert(ME_STM32_Stop(&h) == ME_OK);
    assert(stops >= 3);
    puts("Fake HAL: configuration rejection, lifecycle, clock boundary, failures: PASS");
}

int main(void)
{
    arithmetic();
    trajectory();
    boundaries();
    adapter();
    return 0;
}

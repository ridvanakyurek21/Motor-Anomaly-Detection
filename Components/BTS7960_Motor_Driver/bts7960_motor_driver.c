#include "bts7960_motor_driver.h"
#include <stddef.h>

void BTS7960_GetDefaultConfig(BTS7960_Config_t *c)
{
    if (!c)
        return;
    BTS7960_Config_t v = {100U, 500U, 0U};
    *c = v;
}

BTS7960_Status_t BTS7960_ComputeCompare(uint32_t ticks, uint16_t duty, uint32_t *out)
{
    if (!out)
        return BTS7960_ERROR_NULL;
    if (!ticks || duty > BTS7960_DUTY_SCALE)
        return BTS7960_ERROR_PARAM;
    *out = (uint32_t)(((uint64_t)ticks * duty + 5000U) / 10000U);
    return BTS7960_OK;
}

static int valid(const BTS7960_Config_t *c)
{
    return c && c->reversal_guard_ms && c->reversal_guard_ms <= 60000U &&
           c->command_timeout_ms <= 60000U && c->invert <= 1U;
}

static BTS7960_Status_t check(BTS7960_Handle_t *h)
{
    if (!h)
        return BTS7960_ERROR_NULL;
    return h->initialized ? BTS7960_OK : BTS7960_ERROR_NOT_INITIALIZED;
}

static void record_off(BTS7960_Handle_t *h)
{
    if (!h->off_timing)
    {
        h->off_since_ms = h->io.get_tick(h->io.context);
        h->off_timing = 1U;
    }
    h->command = 0;
    h->braking = 0U;
}

static BTS7960_Status_t coast(BTS7960_Handle_t *h)
{
    /* Always try both operations, even after first failure. */
    BTS7960_Status_t a = h->io.enable(h->io.context, 0U);
    BTS7960_Status_t b = h->io.pwm(h->io.context, 0U, 0U);
    record_off(h);
    if (a != BTS7960_OK || b != BTS7960_OK)
    {
        h->off_timing = 0U;
        h->armed = 0U;
        h->fault = BTS7960_ERROR_IO;
        return BTS7960_ERROR_IO;
    }
    return BTS7960_OK;
}

static BTS7960_Status_t trip(BTS7960_Handle_t *h, BTS7960_Status_t reason)
{
    BTS7960_Status_t s = coast(h);
    h->armed = 0U;
    if (s != BTS7960_OK)
        return s;
    h->fault = reason;
    return reason;
}

BTS7960_Status_t BTS7960_Init(BTS7960_Handle_t *h, const BTS7960_IO_t *io,
                              const BTS7960_Config_t *c)
{
    if (!h || !io || !c)
        return BTS7960_ERROR_NULL;
    if (h->initialized || !valid(c) || !io->enable || !io->pwm || !io->get_tick)
        return BTS7960_ERROR_PARAM;
    BTS7960_Handle_t n = {0};
    n.io = *io;
    n.config = *c;
    n.initialized = 1U;
    *h = n;
    return coast(h);
}

BTS7960_Status_t BTS7960_Coast(BTS7960_Handle_t *h)
{
    BTS7960_Status_t s = check(h);
    return s == BTS7960_OK ? coast(h) : s;
}

BTS7960_Status_t BTS7960_Disarm(BTS7960_Handle_t *h)
{
    BTS7960_Status_t s = check(h);
    if (s != BTS7960_OK)
        return s;
    s = coast(h);
    h->armed = 0U;
    return s;
}

BTS7960_Status_t BTS7960_Arm(BTS7960_Handle_t *h)
{
    BTS7960_Status_t s = check(h);
    if (s != BTS7960_OK)
        return s;
    if (h->fault != BTS7960_OK)
        return BTS7960_ERROR_FAULT;
    /* Repeated Arm must not turn off a running motor or refresh its watchdog. */
    if (h->armed)
        return BTS7960_OK;
    s = coast(h);
    if (s != BTS7960_OK)
        return s;
    h->armed = 1U;
    h->last_command_ms = h->io.get_tick(h->io.context);
    return BTS7960_OK;
}

BTS7960_Status_t BTS7960_Service(BTS7960_Handle_t *h)
{
    BTS7960_Status_t s = check(h);
    if (s != BTS7960_OK)
        return s;
    if (h->fault != BTS7960_OK)
        return BTS7960_ERROR_FAULT;
    if (h->armed && (h->command || h->braking) && h->config.command_timeout_ms &&
        (uint32_t)(h->io.get_tick(h->io.context) - h->last_command_ms) >=
            h->config.command_timeout_ms)
        return trip(h, BTS7960_ERROR_TIMEOUT);
    return BTS7960_OK;
}

static BTS7960_Status_t apply(BTS7960_Handle_t *h, uint16_t r, uint16_t l)
{
    if (h->io.enable(h->io.context, 0U) != BTS7960_OK)
        return trip(h, BTS7960_ERROR_IO);
    if (h->io.pwm(h->io.context, r, l) != BTS7960_OK)
        return trip(h, BTS7960_ERROR_IO);
    if (h->io.enable(h->io.context, 1U) != BTS7960_OK)
        return trip(h, BTS7960_ERROR_IO);
    return BTS7960_OK;
}

BTS7960_Status_t BTS7960_SetDuty(BTS7960_Handle_t *h, int32_t duty)
{
    BTS7960_Status_t s = check(h);
    if (s != BTS7960_OK)
        return s;
    if (duty < -10000 || duty > 10000)
        return BTS7960_ERROR_PARAM;
    if (!duty)
        return coast(h);
    s = BTS7960_Service(h);
    if (s != BTS7960_OK)
        return s;
    if (!h->armed)
        return BTS7960_ERROR_NOT_ARMED;
    int32_t physical = h->config.invert ? -duty : duty;
    int8_t direction = (int8_t)(physical > 0 ? 1 : -1);
    uint32_t now = h->io.get_tick(h->io.context);
    if (h->last_direction && direction != h->last_direction)
    {
        if (!h->off_timing)
        {
            s = coast(h);
            return s == BTS7960_OK ? BTS7960_WAIT_REVERSAL : s;
        }
        if ((uint32_t)(now - h->off_since_ms) < h->config.reversal_guard_ms)
        {
            if (h->braking)
            {
                s = coast(h);
                if (s != BTS7960_OK)
                    return s;
            }
            return BTS7960_WAIT_REVERSAL;
        }
    }
    uint16_t magnitude = (uint16_t)(physical < 0 ? -physical : physical);
    /* A failed backend enable may already have energized the requested leg.
     * Preserve attempted direction and start a fresh off guard on cleanup. */
    h->last_direction = direction;
    h->off_timing = 0U;
    s = apply(h, direction > 0 ? magnitude : 0U, direction < 0 ? magnitude : 0U);
    if (s != BTS7960_OK)
        return s;
    h->command = duty;
    h->braking = 0U;
    h->off_timing = 0U;
    h->last_direction = direction;
    h->last_command_ms = h->io.get_tick(h->io.context);
    return BTS7960_OK;
}

BTS7960_Status_t BTS7960_Brake(BTS7960_Handle_t *h)
{
    BTS7960_Status_t s = BTS7960_Service(h);
    if (s != BTS7960_OK)
        return s;
    if (!h->armed)
        return BTS7960_ERROR_NOT_ARMED;
    s = apply(h, 0U, 0U);
    if (s != BTS7960_OK)
        return s;
    record_off(h);
    h->braking = 1U;
    h->last_command_ms = h->io.get_tick(h->io.context);
    return BTS7960_OK;
}

BTS7960_Status_t BTS7960_FaultStop(BTS7960_Handle_t *h)
{
    BTS7960_Status_t s = check(h);
    return s == BTS7960_OK ? trip(h, BTS7960_ERROR_FAULT) : s;
}

BTS7960_Status_t BTS7960_ClearFault(BTS7960_Handle_t *h)
{
    BTS7960_Status_t s = check(h);
    if (s != BTS7960_OK)
        return s;
    s = coast(h);
    h->armed = 0U;
    if (s == BTS7960_OK)
        h->fault = BTS7960_OK;
    return s;
}

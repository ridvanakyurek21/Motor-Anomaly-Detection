#include "motor_encoder.h"
#include <stddef.h>
#include <limits.h>

static int valid(const ME_Config *c)
{
    if (!c || (c->counter_max != UINT16_MAX && c->counter_max != UINT32_MAX) ||
        !c->counts_per_turn || !c->max_counts_per_second || !c->max_gap_ms ||
        c->max_gap_ms > (uint32_t)INT32_MAX || c->invert > 1U)
        return 0;
    uint64_t half = ((uint64_t)c->counter_max + 1U) / 2U;
    return (uint64_t)c->max_counts_per_second * ((uint64_t)c->max_gap_ms + 1U) < half * 1000U;
}

ME_Status ME_Init(ME_Handle *h, const ME_Config *c, uint32_t counter, uint32_t ms)
{
    if (!h || !valid(c) || counter > c->counter_max)
        return ME_INVALID;
    ME_Handle next = {0};
    next.config = *c;
    next.previous_counter = counter;
    next.previous_ms = ms;
    next.initialized = 1U;
    *h = next;
    return ME_OK;
}

ME_Status ME_Rebase(ME_Handle *h, uint32_t counter, uint32_t ms)
{
    if (!h || !h->initialized)
        return ME_NOT_READY;
    ME_Config c = h->config;
    return ME_Init(h, &c, counter, ms);
}

ME_Status ME_Update(ME_Handle *h, uint32_t counter, uint32_t ms, ME_Data *out)
{
    if (!h || !out)
        return ME_INVALID;
    if (!h->initialized)
        return ME_NOT_READY;
    if (h->lost)
        return ME_TRACKING_LOST;
    if (counter > h->config.counter_max)
        return ME_INVALID;
    uint32_t dt = ms - h->previous_ms;
    if (!dt)
        return ME_NO_TIME;
    if (dt > h->config.max_gap_ms)
    {
        h->lost = 1U;
        return ME_TRACKING_LOST;
    }
    uint64_t mod = (uint64_t)h->config.counter_max + 1U;
    uint64_t forward = ((uint64_t)counter + mod - h->previous_counter) % mod;
    if (forward == mod / 2U)
    {
        h->lost = 1U;
        return ME_TRACKING_LOST;
    }
    int64_t delta = forward < mod / 2U ? (int64_t)forward : (int64_t)forward - (int64_t)mod;
    uint64_t magnitude = (uint64_t)(delta < 0 ? -delta : delta);
    uint64_t bound =
        ((uint64_t)h->config.max_counts_per_second * ((uint64_t)dt + 1U) + 999U) / 1000U;
    if (magnitude > bound)
    {
        h->lost = 1U;
        return ME_TRACKING_LOST;
    }
    if (h->config.invert)
        delta = -delta;
    if ((delta > 0 && h->position > INT64_MAX - delta) ||
        (delta < 0 && h->position < INT64_MIN - delta))
    {
        h->lost = 1U;
        return ME_OVERFLOW;
    }
    int64_t pos = h->position + delta;
    int64_t phase = pos % (int64_t)h->config.counts_per_turn;
    if (phase < 0)
        phase += (int64_t)h->config.counts_per_turn;
    ME_Data d = {0};
    d.position_counts = pos;
    d.delta_counts = delta;
    d.elapsed_ms = dt;
    d.rpm = (double)delta * 60000.0 / ((double)dt * (double)h->config.counts_per_turn);
    d.turns = (double)pos / (double)h->config.counts_per_turn;
    d.angle_deg = (double)phase * 360.0 / (double)h->config.counts_per_turn;
    d.direction = (int8_t)((delta > 0) - (delta < 0));
    h->position = pos;
    h->previous_counter = counter;
    h->previous_ms = ms;
    *out = d;
    return ME_OK;
}

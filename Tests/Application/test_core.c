#include "app_core.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <inttypes.h>
static uint64_t checks;
#define C(x)                                                                                       \
    do                                                                                             \
    {                                                                                              \
        ++checks;                                                                                  \
        if (!(x))                                                                                  \
        {                                                                                          \
            fprintf(stderr, "FAIL %d: %s\n", __LINE__, #x);                                        \
            abort();                                                                               \
        }                                                                                          \
    } while (0)
static uint32_t rng = 0x3795abcdU;

static uint32_t random32(void)
{
    rng ^= rng << 13;
    rng ^= rng >> 17;
    rng ^= rng << 5;
    return rng;
}

static int32_t applied;
static bool armed;
static unsigned calls;
static int failure;

static int motor(void *ctx, unsigned op, int32_t v)
{
    (void)ctx;
    ++calls;
    if (failure == 1 && op == APP_MOTOR_DUTY)
    {
        applied = 0;
        return 1;
    }
    if (failure && op != APP_MOTOR_FAULT)
    {
        return failure;
    }
    switch (op)
    {
    case APP_MOTOR_ARM:
        armed = true;
        break;
    case APP_MOTOR_DUTY:
        if (!armed)
        {
            return -1;
        }
        applied = v;
        break;
    case APP_MOTOR_FAULT:
    case APP_MOTOR_DISARM:
    case APP_MOTOR_CLEAR:
        armed = false;
        applied = 0;
        break;
    default:
        break;
    }
    return 0;
}

static AppCommand command(uint8_t op, uint32_t id, uint32_t now, uint32_t token, int32_t value)
{
    AppCommand c = {op, 123, id, now + 1000U, token, value};
    return c;
}

static void controls(void)
{
    AppControl a;
    AppControlInit(&a, 123, false, motor, NULL);
    AppCommand c = command(APP_ARM, 1, 0, 0, 0);
    C(AppExecute(&a, &c, 0).result == APP_DENIED);
    C(!armed);
    AppControlInit(&a, 123, true, motor, NULL);
    C(AppExecute(&a, &c, 0).result == APP_OK);
    c = command(APP_DUTY, 2, 0, 1, 10001);
    C(AppExecute(&a, &c, 0).result == APP_BAD_COMMAND);
    C(applied == 0);
    c = command(APP_DUTY, 3, 0, 99, 5000);
    C(AppExecute(&a, &c, 0).result == APP_DENIED);
    c = command(APP_DUTY, 4, 0, 1, 5000);
    C(AppExecute(&a, &c, 0).result == APP_OK);
    C(applied == 5000);
    unsigned before = calls;
    C(AppExecute(&a, &c, 1).result == APP_OK);
    C(calls == before + 1U); /* service only, no repeat actuation */
    c.arg = 6000;
    C(AppExecute(&a, &c, 2).result == APP_REPLAY);
    C(applied == 5000);
    AppControlTick(&a, 499);
    C(a.state == APP_RUNNING);
    AppControlTick(&a, 500);
    C(a.state == APP_FAULTED && !armed && applied == 0);
    c = command(APP_CLEAR, 5, 500, 0, 0);
    C(AppExecute(&a, &c, 500).result == APP_OK);
    C(a.state == APP_DISARMED);
    c = command(APP_DUTY, 6, 500, 1, 3000);
    C(AppExecute(&a, &c, 500).result == APP_NOT_ARMED);
    c = command(APP_ARM, 7, UINT32_MAX - 100U, 0, 0);
    C(AppExecute(&a, &c, UINT32_MAX - 100U).result == APP_OK);
    AppControlTick(&a, 398);
    C(a.state == APP_ARMED);
    AppControlTick(&a, 399);
    C(a.state == APP_FAULTED);
    c = command(APP_ESTOP, 1, 0, 0, 0);
    C(AppExecute(&a, &c, 1000).result == APP_OK);
    C(a.faults & APP_FAULT_ESTOP);
    c.boot = 99;
    C(AppExecute(&a, &c, 1000).result == APP_STALE);
    /* Random commands with an independent physical-output safety invariant. */
    AppControlInit(&a, 123, true, motor, NULL);
    armed = false;
    applied = 0;
    uint32_t now = 0;
    for (uint32_t i = 1; i <= 1000000U; ++i)
    {
        now += random32() % 7U;
        uint8_t op = (uint8_t)(random32() % 10U + 1U);
        int32_t duty = (int32_t)(random32() % 24001U) - 12000;
        c = command(op, i, now, (random32() % 4U) ? a.token : 0, op == APP_DUTY ? duty : 0);
        if (random32() % 10U == 0U)
        {
            c.deadline = now - 1U;
        }
        if (random32() % 100U == 0U)
        {
            c.boot = 124;
        }
        AppResult r = AppExecute(&a, &c, now);
        C(r.result <= APP_BUSY);
        C(a.duty >= -10000 && a.duty <= 10000);
        if (a.state == APP_DISARMED || a.state == APP_FAULTED)
        {
            C(applied == 0 && a.duty == 0 && !armed && a.token == 0);
        }
        if (applied)
        {
            C(a.state == APP_RUNNING && a.token != 0 && armed);
        }
    }
    failure = -1;
    c = command(APP_CLEAR, 1000001U, now, 0, 0);
    C(AppExecute(&a, &c, now).result == APP_DRIVER_ERROR);
    C(a.state == APP_FAULTED);
    failure = 0;
    AppControlInit(&a, 123, true, motor, NULL);
    c = command(APP_ARM, 1, now, 0, 0);
    C(AppExecute(&a, &c, now).result == APP_OK);
    failure = 1;
    c = command(APP_DUTY, 2, now, 1, -5000);
    C(AppExecute(&a, &c, now).result == APP_WAIT && a.duty == 0 && a.state == APP_ARMED);
    failure = 0;
    c = command(APP_DUTY, 3, now, 1, -5000);
    C(AppExecute(&a, &c, now).result == APP_OK && a.duty == -5000);
    c = command(APP_STOP, 1, now - 10000U, 0, 0);
    C(AppExecute(&a, &c, now).result == APP_OK && a.state == APP_DISARMED && applied == 0);
}

static void spool_tests(void)
{
    AppSpool s;
    AppSpoolInit(&s, 123);
    AppSample v = {0};
    v.sensor = 1;
    v.timestamp_us = UINT64_MAX - 4U;
    v.value[0] = -123;
    for (unsigned i = 0; i < APP_RECORDS; ++i)
    {
        C(AppSpoolPush(&s, &v));
    }
    uint8_t batch[APP_BATCH_BYTES];
    AppRecord *list[APP_BATCH_COUNT];
    C(AppSpoolBatch(&s, 0, batch, list) == 6U);
    C(batch[2] == 6U && AppGet32(batch + 8 + 8) == 1U);
    C(s.highest_sent == 0); /* Building/rejected UART send never acknowledges records. */
    C(!AppSpoolPush(&s, &v));
    C(!AppSpoolAck(&s, 123, 1));
    C(!AppSpoolAck(&s, 99, 0));
    AppRecord *r = AppSpoolNext(&s, UINT32_MAX - 500U);
    C(r && r->id == 1);
    C(AppGet32(r->bytes + 28) == (uint32_t)-123);
    AppSpoolSent(&s, r, UINT32_MAX - 500U);
    C(AppSpoolAck(&s, 123, 1));
    C(s.count == APP_RECORDS - 1U);
    AppSpoolInit(&s, 123);
    uint32_t produced = 0, committed = 0;
    for (unsigned i = 0; i < 1000000U; ++i)
    {
        uint32_t action = random32() % 3U;
        if (action == 0)
        {
            v.sequence = produced + 1U;
            if (AppSpoolPush(&s, &v))
            {
                ++produced;
            }
        }
        else if (action == 1)
        {
            r = AppSpoolNext(&s, i);
            if (r)
            {
                AppSpoolSent(&s, r, i);
            }
        }
        else
        {
            uint32_t ack = s.highest_sent;
            C(AppSpoolAck(&s, 123, ack));
            if (ack > committed)
            {
                committed = ack;
            }
        }
        C(s.count == (size_t)(produced - committed));
        C(s.count <= APP_RECORDS);
        C(!AppSpoolAck(&s, 123, s.highest_sent + 1U));
    }
    AppSpoolInit(&s, 123);
    s.next_id = UINT32_MAX;
    C(!AppSpoolPush(&s, &v));
    uint8_t bytes[24] = {1, 1, APP_DUTY, 0};
    AppPut32(bytes + 4, 123);
    AppPut32(bytes + 8, 1);
    AppPut32(bytes + 16, UINT32_C(0x80000000));
    AppCommand c;
    C(AppDecodeCommand(bytes, 24, &c) && c.arg == INT32_MIN);
    for (size_t i = 0; i < 24; ++i)
    {
        C(!AppDecodeCommand(bytes, i, &c));
    }
    bytes[3] = 1;
    C(!AppDecodeCommand(bytes, 24, &c));
}

int main(void)
{
    controls();
    spool_tests();
    printf("APP PASS: 2,000,000 model steps, %" PRIu64 " invariants\n", checks);
    return 0;
}

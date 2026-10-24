/** Portable sampled quadrature-counter tracker. No HAL dependency. */
#ifndef MOTOR_ENCODER_H
#define MOTOR_ENCODER_H
#include <stdint.h>
#ifdef __cplusplus
extern "C"
{
#endif
    typedef enum
    {
        ME_OK = 0,
        ME_INVALID = -1,
        ME_NOT_READY = -2,
        ME_NO_TIME = -3,
        ME_TRACKING_LOST = -4,
        ME_OVERFLOW = -5,
        ME_HARDWARE = -6
    } ME_Status;

    typedef struct
    {
        uint32_t counter_max;           /* ARR, only 65535 or UINT32_MAX */
        uint32_t counts_per_turn;       /* x4 counts per OUTPUT shaft revolution */
        uint32_t max_counts_per_second; /* conservative physical bound, not target speed */
        uint32_t max_gap_ms;            /* 1..INT32_MAX, subject to half-counter limit */
        uint8_t invert;
    } ME_Config;

    typedef struct
    {
        int64_t position_counts;
        int64_t delta_counts;
        uint32_t elapsed_ms;
        double rpm; /* signed average NET speed over elapsed interval */
        double turns;
        double angle_deg; /* [0,360), includes negative positions */
        int8_t direction; /* sign of interval NET displacement; zero != proof of rest */
    } ME_Data;

    typedef struct
    {
        ME_Config config;
        int64_t position;
        uint32_t previous_counter, previous_ms;
        uint8_t initialized, lost;
    } ME_Handle;

    /* Init/Rebase establish a NEW zero; no hardware counter writes.
     * Updates are serialized main/task calls, not ISR-safe. Handle/config are owned
     * by caller; do not modify internals. Failed calls leave data output untouched.
     * Lost tracking latches until explicit Rebase or Init; historical position is
     * no longer trusted. A physical rate bound is required: aliasing cannot be
     * detected from counter snapshots alone if the actual rate exceeds that bound.
     * Timestamps: monotonic uint32 milliseconds, wraps supported; call at least
     * once per max_gap_ms, never permit a full 2^32 ms clock wrap between calls.
     * +1ms margin accounts for millisecond timestamp quantization. */
    ME_Status ME_Init(ME_Handle *h, const ME_Config *c, uint32_t counter, uint32_t ms);
    ME_Status ME_Rebase(ME_Handle *h, uint32_t counter, uint32_t ms);
    ME_Status ME_Update(ME_Handle *h, uint32_t counter, uint32_t ms, ME_Data *out);
#ifdef __cplusplus
}
#endif
#endif

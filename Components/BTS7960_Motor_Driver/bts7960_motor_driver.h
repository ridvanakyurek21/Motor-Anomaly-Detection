/** Portable dual-BTS7960 H-bridge control: two IN PWMs + two INH enables.
 * No HAL dependency. Serialized main/task API. Hardware callbacks must be
 * synchronous, bounded, and leave EN low while changing PWM pairs.
 */
#ifndef BTS7960_MOTOR_DRIVER_H
#define BTS7960_MOTOR_DRIVER_H
#include <stdint.h>
#ifdef __cplusplus
extern "C"
{
#endif
#define BTS7960_DUTY_SCALE 10000U

    /* Signed basis points: +5000=+50%, -10000=reverse 100%. Not RPM. */
    typedef enum
    {
        BTS7960_OK = 0,
        BTS7960_ERROR_NULL = -1,
        BTS7960_ERROR_PARAM = -2,
        BTS7960_ERROR_NOT_INITIALIZED = -3,
        BTS7960_ERROR_NOT_ARMED = -4,
        BTS7960_WAIT_REVERSAL = -5,
        BTS7960_ERROR_IO = -6,
        BTS7960_ERROR_FAULT = -7,
        BTS7960_ERROR_TIMEOUT = -8
    } BTS7960_Status_t;

    typedef struct
    {
        uint32_t reversal_guard_ms;  /* 1..60000, electrical/mechanical policy delay */
        uint32_t command_timeout_ms; /* 0=disabled, otherwise 1..60000; software service */
        uint8_t invert;
    } BTS7960_Config_t;

    typedef struct
    {
        void *context;
        BTS7960_Status_t (*enable)(void *, uint8_t);         /* both INH pins, active HIGH */
        BTS7960_Status_t (*pwm)(void *, uint16_t, uint16_t); /* R, L basis points */
        uint32_t (*get_tick)(void *);
    } BTS7960_IO_t;

    typedef struct
    {
        BTS7960_IO_t io;
        BTS7960_Config_t config;
        uint32_t off_since_ms, last_command_ms;
        int32_t command;
        int8_t last_direction;
        uint8_t initialized, armed, braking, off_timing;
        BTS7960_Status_t fault;
    } BTS7960_Handle_t;

    void BTS7960_GetDefaultConfig(BTS7960_Config_t *);
    /* Pure integer PWM scaling, handles ARR+1 in uint64 arithmetic.
     * period_ticks must be 1..UINT32_MAX, duty<=10000. Error preserves output. */
    BTS7960_Status_t BTS7960_ComputeCompare(uint32_t period_ticks, uint16_t duty, uint32_t *out);
    /* Zero-init handle. Init only when physically stopped and previously deinitialized.
     * Rejects a live handle; initial hardware outputs are coast/disarmed. */
    BTS7960_Status_t BTS7960_Init(BTS7960_Handle_t *, const BTS7960_IO_t *,
                                  const BTS7960_Config_t *);
    BTS7960_Status_t BTS7960_Arm(BTS7960_Handle_t *);
    /* Opposite command while moving first coasts and returns WAIT_REVERSAL.
     * No queued/automatic restart: retry desired command after guard expires.
     * Guard survives zero/Coast/Disarm/ClearFault; it does NOT prove rotor stopped.
     * Each applied change disables both bridges, commits PWMs, then enables both.
     * Tiny values remain quantized to timer resolution. Zero means COAST. */
    BTS7960_Status_t BTS7960_SetDuty(BTS7960_Handle_t *, int32_t signed_duty);
    BTS7960_Status_t BTS7960_Coast(BTS7960_Handle_t *);
    /* Both IN low, both INH high: low-side dynamic brake, not holding-position control. */
    BTS7960_Status_t BTS7960_Brake(BTS7960_Handle_t *);
    BTS7960_Status_t BTS7960_Disarm(BTS7960_Handle_t *);
    /* Must run periodically, including during long application waits. Not a hardware
     * watchdog; a stalled CPU cannot execute it. Also checked before driving/braking. */
    BTS7960_Status_t BTS7960_Service(BTS7960_Handle_t *);
    /* Application can latch a software stop on INA226/NTC/supervisor decision.
     * No automatic reading of IS pins; no claim of chip fault detection. */
    BTS7960_Status_t BTS7960_FaultStop(BTS7960_Handle_t *);
    /* Caller resolves fault cause. Leaves disarmed and preserves reversal history. */
    BTS7960_Status_t BTS7960_ClearFault(BTS7960_Handle_t *);
#ifdef __cplusplus
}
#endif
#endif

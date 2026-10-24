#ifndef APP_CORE_H
#define APP_CORE_H
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include "app_api.h"
#define APP_COMMAND_BYTES 24U
#define APP_SAMPLE_BYTES 40U
#define APP_RECORDS 32U
#define APP_HEARTBEAT_MS 500U
#define APP_MAX_DEADLINE_MS 2000U
#define APP_KIND_COMMAND 1U
#define APP_KIND_STORED 2U
#define APP_KIND_INFO 128U
#define APP_KIND_RESULT 129U
#define APP_KIND_SAMPLE 130U
#define APP_KIND_HEALTH 131U
#define APP_KIND_BATCH 132U
#define APP_BATCH_COUNT 6U
#define APP_BATCH_BYTES (8U + APP_BATCH_COUNT * APP_SAMPLE_BYTES)

enum
{
    APP_STATUS = 1,
    APP_ARM,
    APP_DUTY,
    APP_STOP,
    APP_DISARM,
    APP_ESTOP,
    APP_CLEAR,
    APP_HEARTBEAT,
    APP_START_ACQ,
    APP_STOP_ACQ
};

enum
{
    APP_DISARMED,
    APP_ARMED,
    APP_RUNNING,
    APP_FAULTED
};

enum
{
    APP_OK,
    APP_BAD_COMMAND,
    APP_STALE,
    APP_DENIED,
    APP_NOT_ARMED,
    APP_DRIVER_ERROR,
    APP_WAIT,
    APP_REPLAY,
    APP_BUSY
};

enum
{
    APP_MOTOR_ARM,
    APP_MOTOR_DUTY,
    APP_MOTOR_STOP,
    APP_MOTOR_DISARM,
    APP_MOTOR_FAULT,
    APP_MOTOR_CLEAR,
    APP_MOTOR_SERVICE
};

enum
{
    APP_FAULT_ESTOP = 1,
    APP_FAULT_LINK = 2,
    APP_FAULT_DRIVER = 4,
    APP_FAULT_TASK = 8
};

enum
{
    APP_SENSOR_ADXL = 1,
    APP_SENSOR_INA,
    APP_SENSOR_NTC,
    APP_SENSOR_BME,
    APP_SENSOR_ENCODER
};

enum
{
    APP_FLAG_TIME_ESTIMATED = 1,
    APP_FLAG_GAP = 2,
    APP_FLAG_UNCALIBRATED = 4
};

typedef struct
{
    uint8_t op;
    uint32_t boot, id, deadline, token;
    int32_t arg;
} AppCommand;

typedef struct
{
    uint32_t id;
    uint8_t op, result, state;
    int32_t duty;
    uint32_t faults, token;
} AppResult;

typedef int (*AppMotorFn)(void *, unsigned, int32_t);

typedef struct
{
    AppMotorFn motor;
    void *context;
    uint32_t boot, token, last_heartbeat, faults, last_id;
    int32_t duty;
    uint8_t state;
    bool commissioned, acquiring, has_last;
    AppCommand last_command;
    AppResult last_result;
    AppApi api;
} AppControl;

typedef struct
{
    uint8_t sensor, flags;
    uint64_t timestamp_us;
    uint32_t sequence;
    int32_t status, value[3];
} AppSample;

typedef struct
{
    uint8_t bytes[APP_SAMPLE_BYTES];
    uint32_t id, sent_ms;
    bool sent;
} AppRecord;

typedef struct
{
    AppRecord records[APP_RECORDS];
    size_t head, tail, count;
    uint32_t boot, next_id, highest_sent, committed;
} AppSpool;

uint32_t AppGet32(const uint8_t *p);
void AppPut32(uint8_t *p, uint32_t v);
bool AppDecodeCommand(const uint8_t *, size_t, AppCommand *);
void AppControlInit(AppControl *, uint32_t boot, bool commissioned, AppMotorFn, void *);
void AppControlFault(AppControl *, uint32_t cause);
void AppControlTick(AppControl *, uint32_t now);
AppResult AppExecute(AppControl *, const AppCommand *, uint32_t now);
size_t AppEncodeResult(const AppControl *, const AppResult *, uint8_t *);
size_t AppEncodeReply(const AppControl *, const AppResult *, uint32_t, uint8_t *, size_t);
void AppSpoolInit(AppSpool *, uint32_t boot);
bool AppSpoolPush(AppSpool *, const AppSample *);
bool AppSpoolAck(AppSpool *, uint32_t boot, uint32_t id);
/* Single communication-task owner. A record is retained until storage ACK. */
AppRecord *AppSpoolNext(AppSpool *, uint32_t now);
size_t AppSpoolBatch(AppSpool *, uint32_t now, uint8_t *output, AppRecord **records);
void AppSpoolSent(AppSpool *, AppRecord *, uint32_t now);
#endif

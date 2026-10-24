#include "app_core.h"
#include <limits.h>
#include <string.h>

uint32_t AppGet32(const uint8_t *p)
{
    return (uint32_t)p[0] | ((uint32_t)p[1] << 8) | ((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}

void AppPut32(uint8_t *p, uint32_t v)
{
    for (unsigned i = 0; i < 4U; ++i)
    {
        p[i] = (uint8_t)(v >> (8U * i));
    }
}

static int32_t signed32(uint32_t v)
{
    return v <= INT32_MAX ? (int32_t)v : -(int32_t)(UINT32_MAX - v) - 1;
}

void AppConfigDefaults(AppConfig *c)
{
    const AppConfig defaults = {{31, 100, 10, 5, 1, 20, 3960, 3950, 10000, 10000, 100000, 800}};
    *c = defaults;
}

bool AppConfigValid(const AppConfig *config)
{
    const uint32_t *values = config->value;
    return values[0] > 0U && values[0] <= 31U &&
           (values[1] == 25U || values[1] == 50U || values[1] == 100U) &&
           (values[2] == 1U || values[2] == 2U || values[2] == 5U || values[2] == 10U) &&
           (values[3] == 1U || values[3] == 2U || values[3] == 5U) && values[4] == 1U &&
           (values[5] == 5U || values[5] == 10U || values[5] == 20U) && values[6] >= 1U &&
           values[6] <= 1000000U && values[7] >= 2000U && values[7] <= 6000U && values[8] >= 100U &&
           values[8] <= 1000000U && values[9] >= 100U && values[9] <= 1000000U &&
           values[10] >= 1000U && values[10] <= 1000000U && values[11] >= 1U &&
           values[11] <= 10000U && (uint64_t)values[10] * values[11] <= 80000000U;
}

static uint8_t api_execute(AppControl *control, const AppCommand *command, uint32_t now)
{
    AppApi *api = &control->api;
    uint32_t argument = (uint32_t)command->arg;
    api->count = 0;
    api->selector = argument;
    switch (command->op)
    {
    case APP_CAPABILITIES:
    {
        if (argument)
        {
            return APP_BAD_COMMAND;
        }
        const uint32_t words[] = {APP_API_MAJOR,
                                  APP_API_MINOR,
                                  1,
                                  APP_FIRMWARE_VERSION,
                                  APP_FIRMWARE_RC,
                                  0x1f,
                                  0x3fffe,
                                  31,
                                  256,
                                  APP_BATCH_COUNT,
                                  APP_HEARTBEAT_MS,
                                  20000,
                                  APP_CONFIG_KEYS,
                                  0,
                                  1000,
                                  0};
        memcpy(api->word, words, sizeof(words));
        api->count = (uint8_t)(sizeof(words) / sizeof(words[0]));
        break;
    }
    case APP_SET_CONFIG:
    case APP_RESET_CONFIG:
    {
        if (control->state != APP_DISARMED || control->acquiring)
        {
            return APP_DENIED;
        }
        AppConfig candidate = api->config;
        if (command->op == APP_RESET_CONFIG)
        {
            if (argument)
            {
                return APP_BAD_COMMAND;
            }
            AppConfigDefaults(&candidate);
        }
        else
        {
            uint32_t key = argument >> 24U, value = argument & 0xffffffU;
            if (!key || key > APP_CONFIG_KEYS)
            {
                return APP_BAD_COMMAND;
            }
            candidate.value[key - 1U] = value;
        }
        if (!AppConfigValid(&candidate))
        {
            return APP_BAD_COMMAND;
        }
        if (memcmp(&candidate, &api->config, sizeof(candidate)) != 0)
        {
            if (!api->configure)
            {
                return APP_DENIED;
            }
            if (api->revision == UINT32_MAX)
            {
                return APP_BUSY;
            }
            int configure_status = api->configure(api->context, &candidate);
            if (configure_status)
            {
                return configure_status > 0 ? APP_BUSY : APP_DRIVER_ERROR;
            }
            api->config = candidate;
            ++api->revision;
        }
        /* Return the complete effective configuration, never just an echo. */
        api->selector = 0;
        goto config_response;
    }
    case APP_GET_CONFIG:
        if (command->op == APP_GET_CONFIG && argument)
        {
            return APP_BAD_COMMAND;
        }
    config_response:
        api->word[0] = api->revision;
        api->word[1] = 0; /* RAM-only; no flash persistence. */
        for (unsigned i = 0; i < APP_CONFIG_KEYS; ++i)
        {
            api->word[2U + 2U * i] = i + 1U;
            api->word[3U + 2U * i] = api->config.value[i];
        }
        api->count = (uint8_t)(2U + 2U * APP_CONFIG_KEYS);
        break;
    case APP_DIAGNOSTICS:
        if (argument > 5U)
        {
            return APP_BAD_COMMAND;
        }
        if (!api->diagnostics)
        {
            return APP_DENIED;
        }
        memset(api->word, 0, sizeof(api->word));
        if (api->diagnostics(api->context, argument, api->word) != 0)
        {
            return APP_BUSY;
        }
        api->count = (uint8_t)(argument ? 8U : 16U);
        break;
    case APP_SENSOR_DESCRIPTOR:
    {
        if (argument < 1U || argument > 5U)
        {
            return APP_BAD_COMMAND;
        }
        const uint32_t units[5][3] = {{1, 1, 1}, {2, 3, 4}, {5, 6, 7}, {5, 8, 9}, {10, 11, 12}};
        const uint32_t scales[5][3] = {
            {1, 1, 1}, {1000000, 1000, 1000}, {1000, 1, 1}, {1000, 1, 1000}, {1000, 1, 1}};
        const uint32_t rates[5][5] = {{3, 25, 50, 100, 0},
                                      {4, 1, 2, 5, 10},
                                      {3, 1, 2, 5, 0},
                                      {1, 1, 0, 0, 0},
                                      {3, 5, 10, 20, 0}};
        unsigned i = (unsigned)argument - 1U;
        api->word[0] = argument;
        api->word[1] = 3;
        api->word[2] = api->config.value[argument];
        memcpy(api->word + 3, rates[i], sizeof(rates[i]));
        memcpy(api->word + 8, units[i], sizeof(units[i]));
        memcpy(api->word + 11, scales[i], sizeof(scales[i]));
        api->word[14] = 1000;
        api->word[15] = (argument == 3U || argument == 5U) ? 5U : 1U;
        api->word[16] = (api->config.value[0] >> (argument - 1U)) & 1U;
        api->count = 17;
        break;
    }
    case APP_STATUS_EXT:
    {
        if (argument)
        {
            return APP_BAD_COMMAND;
        }
        const uint32_t words[] = {now,
                                  control->state,
                                  (uint32_t)control->duty,
                                  control->faults,
                                  (uint32_t)control->acquiring,
                                  control->token,
                                  api->revision,
                                  api->config.value[0],
                                  (uint32_t)control->commissioned,
                                  (control->state == APP_ARMED || control->state == APP_RUNNING)
                                      ? now - control->last_heartbeat
                                      : UINT32_MAX};
        memcpy(api->word, words, sizeof(words));
        api->count = (uint8_t)(sizeof(words) / sizeof(words[0]));
        break;
    }
    default:
        return APP_BAD_COMMAND;
    }
    return APP_OK;
}

bool AppDecodeCommand(const uint8_t *b, size_t n, AppCommand *c)
{
    if (!b || !c || n != APP_COMMAND_BYTES || b[0] != 1 || b[1] != APP_KIND_COMMAND || b[3] ||
        !b[2])
    {
        return false;
    }
    AppCommand x = {0};
    x.op = b[2];
    x.boot = AppGet32(b + 4);
    x.id = AppGet32(b + 8);
    x.deadline = AppGet32(b + 12);
    x.arg = signed32(AppGet32(b + 16));
    x.token = AppGet32(b + 20);
    if (!x.id || (x.op <= APP_STOP_ACQ && x.op != APP_DUTY && x.arg != 0))
    {
        return false;
    }
    *c = x;
    return true;
}

void AppControlInit(AppControl *a, uint32_t boot, bool commissioned, AppMotorFn motor, void *ctx)
{
    memset(a, 0, sizeof(*a));
    a->boot = boot;
    a->commissioned = commissioned;
    a->motor = motor;
    a->context = ctx;
    AppConfigDefaults(&a->api.config);
    a->api.revision = 1;
}

static int motor(AppControl *a, unsigned op, int32_t v)
{
    return a->motor ? a->motor(a->context, op, v) : -1;
}

void AppControlFault(AppControl *a, uint32_t cause)
{
    a->faults |= cause;
    a->state = APP_FAULTED;
    a->duty = 0;
    a->token = 0;
    if (a->commissioned && motor(a, APP_MOTOR_FAULT, 0) < 0)
    {
        a->faults |= APP_FAULT_DRIVER;
    }
}

void AppControlTick(AppControl *a, uint32_t now)
{
    if (a->commissioned && motor(a, APP_MOTOR_SERVICE, 0) < 0 && a->state != APP_FAULTED)
    {
        AppControlFault(a, APP_FAULT_DRIVER);
    }
    if ((a->state == APP_ARMED || a->state == APP_RUNNING) &&
        (uint32_t)(now - a->last_heartbeat) >= APP_HEARTBEAT_MS)
    {
        AppControlFault(a, APP_FAULT_LINK);
    }
}

static bool same(const AppCommand *a, const AppCommand *b)
{
    return a->op == b->op && a->boot == b->boot && a->id == b->id && a->deadline == b->deadline &&
           a->token == b->token && a->arg == b->arg;
}

static AppResult result(AppControl *a, const AppCommand *c, uint8_t code)
{
    AppResult r = {c->id, c->op, code, a->state, a->duty, a->faults, a->token};
    return r;
}

AppResult AppExecute(AppControl *control, const AppCommand *command, uint32_t current_ms)
{
    AppControlTick(control, current_ms);
    if (command->boot != control->boot || !command->id)
    {
        return result(control, command, APP_STALE);
    }
    /* Stops remain effective even if an older sequence/deadline is replayed. */
    bool is_stop_command =
        command->op == APP_ESTOP || command->op == APP_STOP || command->op == APP_DISARM;
    if (control->has_last && command->id == control->last_id && !is_stop_command)
    {
        return same(command, &control->last_command) ? control->last_result
                                                     : result(control, command, APP_REPLAY);
    }
    if (control->has_last && command->id <= control->last_id && !is_stop_command)
    {
        return result(control, command, APP_REPLAY);
    }
    uint32_t remaining_ms = command->deadline - current_ms;
    if (!is_stop_command && command->op != APP_STATUS &&
        (!remaining_ms || remaining_ms > APP_MAX_DEADLINE_MS))
    {
        return result(control, command, APP_STALE);
    }
    uint8_t result_code = APP_OK;
    int driver_status = 0;
    switch (command->op)
    {
    case APP_STATUS:
        break;
    case APP_START_ACQ:
        control->acquiring = true;
        break;
    case APP_STOP_ACQ:
        control->acquiring = false;
        break;
    case APP_ESTOP:
        AppControlFault(control, APP_FAULT_ESTOP);
        break;
    case APP_STOP:
    case APP_DISARM:
        if (control->commissioned)
        {
            driver_status = motor(control, APP_MOTOR_DISARM, 0);
        }
        control->duty = 0;
        control->token = 0;
        if (control->state != APP_FAULTED)
        {
            control->state = APP_DISARMED;
        }
        break;
    case APP_CLEAR:
        if (control->commissioned)
        {
            driver_status = motor(control, APP_MOTOR_CLEAR, 0);
        }
        if (!driver_status)
        {
            control->faults = 0;
            control->state = APP_DISARMED;
            control->token = 0;
            control->duty = 0;
        }
        break;
    case APP_ARM:
        if (!control->commissioned || control->state != APP_DISARMED)
        {
            result_code = APP_DENIED;
            break;
        }
        driver_status = motor(control, APP_MOTOR_ARM, 0);
        if (!driver_status)
        {
            control->state = APP_ARMED;
            control->token = command->id;
            control->last_heartbeat = current_ms;
        }
        break;
    case APP_HEARTBEAT:
        if (!control->token || command->token != control->token)
        {
            result_code = APP_DENIED;
        }
        else
        {
            control->last_heartbeat = current_ms;
        }
        break;
    case APP_DUTY:
        if (command->arg < -10000 || command->arg > 10000)
        {
            result_code = APP_BAD_COMMAND;
            break;
        }
        if (control->state != APP_ARMED && control->state != APP_RUNNING)
        {
            result_code = APP_NOT_ARMED;
            break;
        }
        if (!control->token || command->token != control->token)
        {
            result_code = APP_DENIED;
            break;
        }
        driver_status = motor(control, APP_MOTOR_DUTY, command->arg);
        if (!driver_status)
        {
            control->duty = command->arg;
            control->state = command->arg ? APP_RUNNING : APP_ARMED;
        }
        else if (driver_status == 1)
        {
            control->duty = 0;
            control->state = APP_ARMED;
            result_code = APP_WAIT;
            driver_status = 0;
        }
        break;
    default:
        result_code = api_execute(control, command, current_ms);
        break;
    }
    if (driver_status < 0)
    {
        AppControlFault(control, APP_FAULT_DRIVER);
        result_code = APP_DRIVER_ERROR;
    }
    AppResult reply = result(control, command, result_code);
    if (!control->has_last || command->id > control->last_id)
    {
        control->last_id = command->id;
        control->last_command = *command;
        control->last_result = reply;
        control->has_last = true;
    }
    return reply;
}

size_t AppEncodeResult(const AppControl *a, const AppResult *r, uint8_t *b)
{
    b[0] = 1;
    b[1] = APP_KIND_RESULT;
    b[2] = r->op;
    b[3] = r->result;
    AppPut32(b + 4, a->boot);
    AppPut32(b + 8, r->id);
    AppPut32(b + 12, r->state);
    AppPut32(b + 16, (uint32_t)r->duty);
    AppPut32(b + 20, r->faults);
    AppPut32(b + 24, r->token);
    return 28;
}

size_t AppEncodeReply(const AppControl *a, const AppResult *r, uint32_t now, uint8_t *b,
                      size_t capacity)
{
    bool extended = r->op >= APP_CAPABILITIES && r->op <= APP_STATUS_EXT;
    size_t count = extended && r->result == APP_OK ? a->api.count : 0U;
    if (count > APP_API_WORDS)
    {
        return 0;
    }
    size_t size = extended ? 40U + 4U * count : 32U;
    if (capacity < size)
    {
        return 0;
    }
    (void)AppEncodeResult(a, r, b);
    AppPut32(b + 28, now);
    if (extended)
    {
        b[1] = APP_KIND_API_RESULT;
        AppPut32(b + 32, a->api.selector);
        AppPut32(b + 36, (uint32_t)count);
        for (size_t i = 0; i < count; ++i)
        {
            AppPut32(b + 40U + 4U * i, a->api.word[i]);
        }
    }
    return size;
}

void AppSpoolInit(AppSpool *s, uint32_t boot)
{
    memset(s, 0, sizeof(*s));
    s->boot = boot;
    s->next_id = 1;
}

bool AppSpoolPush(AppSpool *s, const AppSample *v)
{
    if (s->count == APP_RECORDS || s->next_id == UINT32_MAX)
    {
        return false;
    }
    AppRecord *r = &s->records[s->head];
    r->id = s->next_id++;
    r->sent = false;
    r->sent_ms = 0;
    uint8_t *b = r->bytes;
    b[0] = 1;
    b[1] = APP_KIND_SAMPLE;
    b[2] = v->sensor;
    b[3] = v->flags;
    AppPut32(b + 4, s->boot);
    AppPut32(b + 8, r->id);
    AppPut32(b + 12, (uint32_t)v->timestamp_us);
    AppPut32(b + 16, (uint32_t)(v->timestamp_us >> 32));
    AppPut32(b + 20, v->sequence);
    AppPut32(b + 24, (uint32_t)v->status);
    for (unsigned i = 0; i < 3U; ++i)
    {
        AppPut32(b + 28 + 4U * i, (uint32_t)v->value[i]);
    }
    s->head = (s->head + 1U) % APP_RECORDS;
    ++s->count;
    return true;
}

bool AppSpoolAck(AppSpool *s, uint32_t boot, uint32_t id)
{
    if (boot != s->boot || id > s->highest_sent)
    {
        return false;
    }
    while (s->count && s->records[s->tail].id <= id)
    {
        s->tail = (s->tail + 1U) % APP_RECORDS;
        --s->count;
    }
    if (id > s->committed)
    {
        s->committed = id;
    }
    return true;
}

AppRecord *AppSpoolNext(AppSpool *s, uint32_t now)
{
    for (size_t i = 0; i < s->count; ++i)
    {
        AppRecord *r = &s->records[(s->tail + i) % APP_RECORDS];
        if (!r->sent || (uint32_t)(now - r->sent_ms) >= 1000U)
        {
            return r;
        }
    }
    return NULL;
}

void AppSpoolSent(AppSpool *s, AppRecord *r, uint32_t now)
{
    r->sent = true;
    r->sent_ms = now;
    if (r->id > s->highest_sent)
    {
        s->highest_sent = r->id;
    }
}

size_t AppSpoolBatch(AppSpool *s, uint32_t now, uint8_t *out, AppRecord **records)
{
    size_t count = 0;
    for (size_t i = 0; i < s->count && count < APP_BATCH_COUNT; ++i)
    {
        AppRecord *r = &s->records[(s->tail + i) % APP_RECORDS];
        if (!r->sent || (uint32_t)(now - r->sent_ms) >= 1000U)
        {
            records[count] = r;
            memcpy(out + 8U + count * APP_SAMPLE_BYTES, r->bytes, APP_SAMPLE_BYTES);
            ++count;
        }
    }
    out[0] = 1;
    out[1] = APP_KIND_BATCH;
    out[2] = (uint8_t)count;
    out[3] = 0;
    AppPut32(out + 4, s->boot);
    return count;
}

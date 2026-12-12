#include "app_core.h"
#include "uart_link.h"
#include "uart_protocol.h"

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>

_Static_assert(APP_BATCH_BYTES <= UP_PAYLOAD_MAX,
               "measurement batch exceeds UART payload");

typedef struct
{
    AppCommand command;
    uint32_t epoch;
} QueuedCommand;

typedef struct
{
    AppResult result;
    uint32_t selector;
    uint32_t word[APP_API_WORDS];
    uint8_t count;
} QueuedResult;

typedef struct
{
    void *storage;
    size_t capacity, item_size, head, tail, count;
} TwinQueue;

static AppControl control;
static AppSpool spool;
static UL_Link link;
static UP_Endpoint ep;

static QueuedCommand command_storage[8], urgent_storage[8];
static QueuedResult result_storage[24];
static AppSample fast_storage[32], slow_storage[16];

static TwinQueue commands, urgent, results, samples[2];
static uint32_t boot_id, epoch, outstanding, rejected, pending_faults;
static uint32_t pause_count[2];
static uint32_t published_state, published_faults, published_last_id;
static int32_t published_duty;
static uint32_t hello_ms, health_ms, recover_ms, batch_ms;
static bool gap[2], have_result;
static QueuedResult response;
static int panic_flag;
static uint32_t sensor_sequence[8];                 /* app_board.c: ++sequence[sensor] per read */

static uint8_t dma[UL_WIRE_MAX];
static size_t dma_size;
static bool dma_in_flight, dma_taken;

static void queue_init(TwinQueue *q, void *storage, size_t capacity,
                       size_t item_size)
{
    *q = (TwinQueue){storage, capacity, item_size, 0, 0, 0};
}

static bool queue_push(TwinQueue *q, const void *item)
{
    if (q->count == q->capacity)
    {
        return false;
    }
    memcpy((uint8_t *)q->storage + q->head * q->item_size,
           item, q->item_size);
    q->head = (q->head + 1U) % q->capacity;
    ++q->count;
    return true;
}

static bool queue_pop(TwinQueue *q, void *item)
{
    if (!q->count)
    {
        return false;
    }
    memcpy(item, (uint8_t *)q->storage + q->tail * q->item_size,
           q->item_size);
    q->tail = (q->tail + 1U) % q->capacity;
    --q->count;
    return true;
}

static uintptr_t io_lock(void *ctx)
{
    (void)ctx;
    return 0;
}

static void io_unlock(void *ctx, uintptr_t key)
{
    (void)ctx;
    (void)key;
}

static UL_Status start_tx(void *ctx, const uint8_t *data, uint16_t size)
{
    (void)ctx;
    if (dma_in_flight)
    {
        return UL_WOULD_BLOCK;
    }
    if (!data || !size || size > sizeof(dma))
    {
        return UL_INVALID;
    }
    memcpy(dma, data, size);
    dma_size = size;
    dma_taken = false;
    dma_in_flight = true;
    return UL_OK;
}

int motor_stub(void *ctx, unsigned op, int32_t value)
{
    (void)ctx;
    (void)op;
    (void)value;
    return 0;
}

static int configure(void *ctx, const AppConfig *candidate)
{
    (void)ctx;
    (void)candidate;
    return control.acquiring || samples[0].count || samples[1].count ||
                   spool.count
               ? 1
               : 0;
}

static int diagnostics(void *ctx, uint32_t id, uint32_t *words)
{
    (void)ctx;
    (void)id;
    (void)words;
    return 0;
}

void AppPanic(void)
{
    panic_flag = 1;
}

static void fault_request(uint32_t cause)
{
    pending_faults |= cause;
    ++epoch;
}

static void queue_result(const AppCommand *cmd, const AppResult *r,
                         bool extension)
{
    QueuedResult reply = {0};
    reply.result = *r;
    if (extension && cmd->op >= APP_CAPABILITIES &&
        cmd->op <= APP_STATUS_EXT)
    {
        reply.selector = (uint32_t)cmd->arg;
        if (r->result == APP_OK)
        {
            reply.selector = control.api.selector;
            reply.count = control.api.count;
            memcpy(reply.word, control.api.word,
                   (size_t)reply.count * sizeof(uint32_t));
        }
    }
    if (!queue_push(&results, &reply))
    {
        AppPanic();
    }
}

static bool stop_op(unsigned op)
{
    return op == APP_ESTOP || op == APP_STOP || op == APP_DISARM;
}

static void info(uint8_t *b, uint32_t now)
{
    memset(b, 0, 76);
    b[0] = 1;
    b[1] = APP_KIND_INFO;
    AppPut32(b + 4, boot_id);
    AppPut32(b + 8, UINT32_C(0x00410017));
    AppPut32(b + 12, UINT32_C(0x3235510c));
    AppPut32(b + 16, UINT32_C(0x36363436));
    AppPut32(b + 20, now);
    AppPut32(b + 24, 2);
    AppPut32(b + 28, 1);
    for (unsigned i = 0; i < 5U; ++i)
    {
        AppPut32(b + 32U + 4U * i, control.api.config.value[i + 1U]);
    }
    AppPut32(b + 52, APP_RECORDS);
    AppPut32(b + 56, APP_SAMPLE_BYTES);
    AppPut32(b + 60, APP_HEARTBEAT_MS);
    AppPut32(b + 64, ep.next_rx);
    AppPut32(b + 68, ep.tx_count
                            ? ep.tx[ep.tx_tail].message.sequence
                            : ep.next_tx);
    AppPut32(b + 72, published_last_id);
}

void twin_init(uint32_t boot, uint32_t now_ms)
{
    memset(&control, 0, sizeof(control));
    memset(&spool, 0, sizeof(spool));
    memset(&link, 0, sizeof(link));
    memset(&ep, 0, sizeof(ep));
    memset(command_storage, 0, sizeof(command_storage));
    memset(urgent_storage, 0, sizeof(urgent_storage));
    memset(result_storage, 0, sizeof(result_storage));
    memset(fast_storage, 0, sizeof(fast_storage));
    memset(slow_storage, 0, sizeof(slow_storage));
    memset(&response, 0, sizeof(response));
    memset(dma, 0, sizeof(dma));
    memset(pause_count, 0, sizeof(pause_count));
    memset(sensor_sequence, 0, sizeof(sensor_sequence));

    queue_init(&commands, command_storage, 8, sizeof(command_storage[0]));
    queue_init(&urgent, urgent_storage, 8, sizeof(urgent_storage[0]));
    queue_init(&results, result_storage, 24, sizeof(result_storage[0]));
    queue_init(&samples[0], fast_storage, 32, sizeof(fast_storage[0]));
    queue_init(&samples[1], slow_storage, 16, sizeof(slow_storage[0]));

    boot_id = boot;
    epoch = outstanding = rejected = pending_faults = 0;
    published_state = published_faults = published_last_id = 0;
    published_duty = 0;
    panic_flag = 0;
    have_result = false;
    gap[0] = gap[1] = true;
    dma_size = 0;
    dma_in_flight = dma_taken = false;
    hello_ms = now_ms - 1000U;
    health_ms = recover_ms = now_ms;
    batch_ms = now_ms - 40U;

    AppControlInit(&control, boot, true, motor_stub, NULL);
    control.api.configure = configure;
    control.api.diagnostics = diagnostics;
    AppSpoolInit(&spool, boot);

    UL_Interface io = {NULL, io_lock, io_unlock, start_tx};
    if (UL_Init(&link, &io, 1000) != UL_OK ||
        UP_Init(&ep, &link, boot, boot ^ UINT32_C(0xa5a5a5a5), 250) != UL_OK)
    {
        AppPanic();
    }
}

int twin_push(int fast, uint8_t sensor, uint8_t flags, int32_t status,
              int32_t v0, int32_t v1, int32_t v2, uint64_t t_us)
{
    unsigned idx = fast ? 0U : 1U;
    if (!control.acquiring)
    {
        gap[idx] = true;
        return -1;
    }
    if (samples[idx].count == samples[idx].capacity)
    {
        ++pause_count[idx];
        gap[idx] = true;
        return 0;
    }

    AppSample sample = {0};
    sample.sensor = sensor;
    sample.flags = flags;
    sample.timestamp_us = t_us;
    sample.sequence = ++sensor_sequence[sensor & 7U];
    sample.status = status;
    sample.value[0] = v0;
    sample.value[1] = v1;
    sample.value[2] = v2;
    if (gap[idx])
    {
        sample.flags |= APP_FLAG_GAP;
        gap[idx] = false;
    }
    (void)queue_push(&samples[idx], &sample);
    return 1;
}

void twin_rx(const uint8_t *data, size_t n)
{
    (void)UL_RxISR(&link, data, n);
}

size_t twin_tx_frame(uint8_t *out, size_t cap)
{
    if (!dma_in_flight || dma_taken || !out || cap < dma_size)
    {
        return 0;
    }
    memcpy(out, dma, dma_size);
    dma_taken = true;
    return dma_size;
}

void twin_tx_done(void)
{
    UL_TxDoneISR(&link);
    dma_in_flight = false;
    dma_taken = true;
    dma_size = 0;
}

void twin_step(uint32_t now_ms)
{
    uint32_t faults = pending_faults;
    uint32_t current_epoch = epoch;
    pending_faults = 0;
    if (faults)
    {
        AppControlFault(&control, faults);
    }
    AppControlTick(&control, now_ms);

    QueuedCommand item;
    bool got = queue_pop(&urgent, &item);
    if (!got)
    {
        got = queue_pop(&commands, &item);
    }
    if (got)
    {
        AppResult r;
        if (item.epoch != current_epoch && !stop_op(item.command.op))
        {
            r = (AppResult){
                .id = item.command.id,
                .op = item.command.op,
                .result = APP_STALE,
                .state = control.state,
                .duty = control.duty,
                .faults = control.faults,
                .token = control.token
            };
        }
        else
        {
            r = AppExecute(&control, &item.command, now_ms);
        }
        queue_result(&item.command, &r, true);
    }

    published_state = control.state;
    published_faults = control.faults;
    published_duty = control.duty;
    published_last_id = control.last_id;
    if (!control.acquiring)
    {
        gap[0] = gap[1] = true;
    }

    /* UP_Service services its underlying UL_Link as well. */
    UL_Status status = UP_Service(&ep, now_ms, 512);
    if (status < 0)
    {
        fault_request(APP_FAULT_LINK);
        if ((uint32_t)(now_ms - recover_ms) >= 100U)
        {
            recover_ms = now_ms;
            dma_in_flight = false;
            dma_taken = false;
            dma_size = 0;
            memset(dma, 0, sizeof(dma));
            if (UL_ResetStopped(&link) == UL_OK)
            {
                UP_TransportReset(&ep);
            }
        }
        return;
    }

    uint8_t bytes[UP_PAYLOAD_MAX];
    if (!have_result)
    {
        have_result = queue_pop(&results, &response);
    }
    if (have_result)
    {
        AppControl encoding_context = {0};
        encoding_context.boot = boot_id;
        encoding_context.api.selector = response.selector;
        encoding_context.api.count = response.count;
        memcpy(encoding_context.api.word, response.word,
               (size_t)response.count * sizeof(uint32_t));
        size_t n = AppEncodeReply(&encoding_context, &response.result,
                                  now_ms, bytes, sizeof(bytes));
        if (!n)
        {
            AppPanic();
        }
        if (UP_Send(&ep, bytes, n, NULL) == UL_OK)
        {
            have_result = false;
            --outstanding;
        }
    }

    for (unsigned i = 0; i < 8U; ++i)
    {
        if (outstanding >= 16U)
        {
            fault_request(APP_FAULT_LINK);
            break;
        }

        UP_Message m;
        if (UP_Receive(&ep, &m) != UL_OK)
        {
            break;
        }
        if (m.size == 12U && m.data[0] == 1 &&
            m.data[1] == APP_KIND_STORED && !m.data[2] && !m.data[3])
        {
            if (!AppSpoolAck(&spool, AppGet32(m.data + 4),
                             AppGet32(m.data + 8)))
            {
                ++rejected;
            }
            continue;
        }

        QueuedCommand incoming = {0};
        if (!AppDecodeCommand(m.data, m.size, &incoming.command) ||
            incoming.command.boot != boot_id)
        {
            ++rejected;
            continue;
        }

        bool stop = stop_op(incoming.command.op);
        if (stop)
        {
            ++epoch;
        }
        incoming.epoch = epoch;
        ++outstanding;

        if (!queue_push(stop ? &urgent : &commands, &incoming))
        {
            QueuedResult busy = {0};
            busy.result = (AppResult){
                .id = incoming.command.id,
                .op = incoming.command.op,
                .result = APP_BUSY
            };
            busy.selector = (uint32_t)incoming.command.arg;
            if (!queue_push(&results, &busy))
            {
                AppPanic();
            }
            fault_request(APP_FAULT_LINK);
        }
    }

    if ((uint32_t)(now_ms - hello_ms) >= 1000U)
    {
        uint8_t discovery[UL_WIRE_MAX];
        size_t n;
        info(bytes, now_ms);
        if (UP_Encode(UP_DISCOVERY, boot_id, 0, bytes, 76,
                      discovery, sizeof(discovery), &n) == UL_OK &&
            UL_Write(&link, discovery, n) == UL_OK)
        {
            hello_ms = now_ms;
        }
    }

    if ((uint32_t)(now_ms - health_ms) >= 1000U)
    {
        memset(bytes, 0, 52);
        bytes[0] = 1;
        bytes[1] = APP_KIND_HEALTH;
        AppPut32(bytes + 4, boot_id);
        AppPut32(bytes + 8, now_ms);
        AppPut32(bytes + 12, (uint32_t)spool.count);
        AppPut32(bytes + 16, spool.committed);
        AppPut32(bytes + 20, pause_count[0]);
        AppPut32(bytes + 24, pause_count[1]);
        AppPut32(bytes + 28, rejected);
        AppPut32(bytes + 32, ep.retransmits);
        AppPut32(bytes + 36, ep.invalid_frames);
        AppPut32(bytes + 40, published_state);
        AppPut32(bytes + 44, published_faults);
        AppPut32(bytes + 48, (uint32_t)published_duty);
        if (UP_Send(&ep, bytes, 52, NULL) == UL_OK)
        {
            health_ms = now_ms;
        }
    }

    for (unsigned i = 0;
         i < 2U && spool.count < APP_RECORDS &&
         spool.next_id != UINT32_MAX;
         ++i)
    {
        AppSample sample;
        if (queue_pop(&samples[i], &sample))
        {
            if (!AppSpoolPush(&spool, &sample))
            {
                AppPanic();
            }
        }
    }

    if ((uint32_t)(now_ms - batch_ms) >= 40U)
    {
        uint8_t batch[APP_BATCH_BYTES];
        AppRecord *records[APP_BATCH_COUNT];
        size_t count = AppSpoolBatch(&spool, now_ms, batch, records);
        if (count &&
            UP_Send(&ep, batch, 8U + count * APP_SAMPLE_BYTES, NULL) == UL_OK)
        {
            for (size_t i = 0; i < count; ++i)
            {
                AppSpoolSent(&spool, records[i], now_ms);
            }
            batch_ms = now_ms;
        }
    }
}

uint32_t twin_state(void)
{
    return control.state;
}

int32_t twin_duty(void)
{
    return control.duty;
}

int twin_acquiring(void)
{
    return control.acquiring ? 1 : 0;
}

uint32_t twin_faults(void)
{
    return control.faults;
}

uint32_t twin_setting(unsigned key)
{
    return key < sizeof(control.api.config.value) /
                     sizeof(control.api.config.value[0])
               ? control.api.config.value[key]
               : 0;
}

void twin_counters(uint32_t out[10])
{
    if (!out)
    {
        return;
    }
    out[0] = ep.retransmits;
    out[1] = ep.invalid_frames;
    out[2] = link.rx_overflows;
    out[3] = pause_count[0];
    out[4] = pause_count[1];
    out[5] = rejected;
    out[6] = outstanding;
    out[7] = (uint32_t)spool.count;
    out[8] = spool.committed;
    out[9] = link.io_errors;
}

void twin_fault(uint32_t cause)
{
    fault_request(cause);
}

int twin_panicked(void)
{
    return panic_flag;
}

/* Test hook (what-if): change the firmware's link retry timer (app_uart.c: UP_Init(..., 250)). */
void twin_set_retry(uint32_t ms)
{
    ep.retry_ms = ms;
}

/* Diagnostics: link window and transport queue. */
void twin_link(uint32_t out[8])
{
    out[0] = (uint32_t)ep.tx_count;
    out[1] = ep.next_tx;
    out[2] = ep.highest_sent;
    out[3] = ep.next_rx;
    out[4] = ep.duplicates;
    out[5] = ep.rx_backpressure;
    out[6] = (uint32_t)link.tx_count;
    out[7] = ep.tx_count ? ep.tx[ep.tx_tail].message.sequence : 0;
}

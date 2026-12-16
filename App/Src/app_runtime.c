#include "app_board.h"
#include "FreeRTOS.h"
#include "task.h"
#include "queue.h"
#include "semphr.h"
#include "app_debug.h"
#include "app_uart.h"
#include <string.h>
_Static_assert(APP_BATCH_BYTES <= UP_PAYLOAD_MAX, "measurement batch exceeds UART payload");
/* Both sensor tasks must hold this mutex for every shared I2C1 transaction. */
static StaticSemaphore_t bus_mutex_storage;
static SemaphoreHandle_t bus_mutex;
/* Motor task owns control; UART task owns spool and protocol state.
 * Cross-task snapshots below are published inside critical sections. */
static AppControl control;
static AppSpool spool;
static uint32_t boot_id, progress[4], pause_count[2], epoch, outstanding, rejected;
static uint32_t pending_faults;
static bool acquisition;
#ifdef VIRTUAL_ADXL
#include "virtual_adxl.h"
static VirtualAdxl virtual_sensor;
#endif
static uint32_t published_state, published_faults, published_last_id;
static uint32_t sensor_idle_mask, published_spool_count, reset_flags;
static bool stream_busy;
static int32_t published_duty;
static TaskHandle_t handles[5];
static StaticTask_t tcbs[5];
static StackType_t stacks[5][1536];
static StaticQueue_t command_qcb, urgent_qcb, result_qcb, fast_qcb, slow_qcb;

/* A stop advances epoch so queued motion from the old generation cannot run. */
typedef struct
{
    AppCommand command;
    uint32_t epoch;
} QueuedCommand;

typedef struct
{
    AppResult result;
    uint32_t selector, word[APP_API_WORDS];
    uint8_t count;
} QueuedResult;

static uint8_t command_mem[8 * sizeof(QueuedCommand)], urgent_mem[8 * sizeof(QueuedCommand)];
static uint8_t result_mem[24 * sizeof(QueuedResult)], fast_mem[32 * sizeof(AppSample)],
    slow_mem[16 * sizeof(AppSample)];
static QueueHandle_t commands, urgent, results, fast_samples, slow_samples;
static uint64_t uptime_ms;
static uint32_t last_tick;

static uint64_t now_us(void)
{
    taskENTER_CRITICAL();
    uint32_t now = HAL_GetTick();
    uptime_ms += (uint32_t)(now - last_tick);
    last_tick = now;
    uint64_t value = uptime_ms * 1000U;
    taskEXIT_CRITICAL();
    return value;
}

static void fault_request(uint32_t cause)
{
    taskENTER_CRITICAL();
    pending_faults |= cause;
    ++epoch;
    taskEXIT_CRITICAL();
    if (handles[0])
    {
        xTaskNotifyGive(handles[0]);
    }
}

static void mark(unsigned i)
{
    taskENTER_CRITICAL();
    progress[i] = HAL_GetTick();
    taskEXIT_CRITICAL();
}

static int configure(void *ctx, const AppConfig *candidate)
{
    (void)ctx;
    if (xSemaphoreTake(bus_mutex, 0) != pdTRUE)
    {
        return 1;
    }
    taskENTER_CRITICAL();
    bool idle = sensor_idle_mask == 3U && !stream_busy && spool.count == 0U;
    taskEXIT_CRITICAL();
    int rc = 1;
    if (idle && uxQueueMessagesWaiting(fast_samples) == 0U &&
        uxQueueMessagesWaiting(slow_samples) == 0U)
    {
        rc = AppBoardConfigure(candidate);
    }
    (void)xSemaphoreGive(bus_mutex);
    return rc;
}

static int diagnostics(void *ctx, uint32_t id, uint32_t *words)
{
    (void)ctx;
    if (id)
    {
        if (xSemaphoreTake(bus_mutex, 0) != pdTRUE)
        {
            return 1;
        }
        AppBoardDiagnostics(id, words);
        (void)xSemaphoreGive(bus_mutex);
        return 0;
    }
    taskENTER_CRITICAL();
    words[0] = reset_flags;
    words[1] = pause_count[0];
    words[2] = pause_count[1];
    words[3] = rejected;
    words[4] = pc_endpoint.retransmits;
    words[5] = pc_endpoint.invalid_frames;
    words[6] = pc_endpoint.link->rx_overflows;
    words[7] = pc_endpoint.link->io_errors;
    words[8] = published_spool_count;
    words[9] = spool.committed;
    words[10] = (uint32_t)pc_endpoint.tx_count;
    words[11] = outstanding;
    words[12] = pc_endpoint.rx_backpressure;
    words[14] = sensor_idle_mask;
    taskEXIT_CRITICAL();
    uint32_t minimum = UINT32_MAX;
    for (unsigned i = 0; i < 5U; ++i)
    {
        uint32_t n = (uint32_t)uxTaskGetStackHighWaterMark(handles[i]);
        if (n < minimum)
        {
            minimum = n;
        }
    }
    words[13] = minimum;
    words[15] = (uint32_t)uxQueueMessagesWaiting(fast_samples) +
                (uint32_t)uxQueueMessagesWaiting(slow_samples);
    return 0;
}

static void queue_result(const AppCommand *cmd, const AppResult *r, bool extension)
{
    QueuedResult reply = {0};
    reply.result = *r;
    if (extension && cmd->op >= APP_CAPABILITIES && cmd->op <= APP_STATUS_EXT)
    {
        reply.selector = (uint32_t)cmd->arg;
        if (r->result == APP_OK)
        {
            reply.selector = control.api.selector;
            reply.count = control.api.count;
            memcpy(reply.word, control.api.word, (size_t)reply.count * sizeof(uint32_t));
        }
    }
    if (xQueueSend(results, &reply, 0) != pdTRUE)
    {
        AppPanic();
    }
}

void AppPanic(void)
{
    AppFault("AppPanic / assert / watchdog setup");
}

void vApplicationStackOverflowHook(TaskHandle_t task, char *name)
{
    (void)task;
    AppFault(name);
}

void vApplicationGetIdleTaskMemory(StaticTask_t **t, StackType_t **stack, uint32_t *size)
{
    static StaticTask_t idle_tcb;
    static StackType_t idle_stack[configMINIMAL_STACK_SIZE];
    *t = &idle_tcb;
    *stack = idle_stack;
    *size = configMINIMAL_STACK_SIZE;
}

static void control_task(void *arg)
{
    (void)arg;
    for (;;)
    {
        mark(0);
        uint32_t faults, current_epoch;
        taskENTER_CRITICAL();
        faults = pending_faults;
        pending_faults = 0;
        current_epoch = epoch;
        taskEXIT_CRITICAL();
        if (faults)
        {
            AppLog("FAULT", "requested=0x%lx", (unsigned long)faults);
            AppControlFault(&control, faults);
        }
        AppControlTick(&control, HAL_GetTick());
        QueuedCommand item;
        bool got = xQueueReceive(urgent, &item, 0) == pdTRUE;
        if (!got)
        {
            got = xQueueReceive(commands, &item, 0) == pdTRUE;
        }
        if (got)
        {
            AppResult r;
            if (item.epoch != current_epoch && item.command.op != APP_ESTOP &&
                item.command.op != APP_STOP && item.command.op != APP_DISARM)
            {
                r = (AppResult){item.command.id, item.command.op, APP_STALE,    control.state,
                                control.duty,    control.faults,  control.token};
            }
            else
            {
                r = AppExecute(&control, &item.command, HAL_GetTick());
            }
            AppLog("CMD", "id=%lu op=%u arg=%ld result=%u state=%u duty=%ld faults=0x%lx",
                   (unsigned long)item.command.id, item.command.op, (long)item.command.arg,
                   r.result, r.state, (long)r.duty, (unsigned long)r.faults);
            queue_result(&item.command, &r, true);
        }
        taskENTER_CRITICAL();
        acquisition = control.acquiring;
        published_state = control.state;
        published_faults = control.faults;
        published_duty = control.duty;
        published_last_id = control.last_id;
        taskEXIT_CRITICAL();
        (void)ulTaskNotifyTake(pdTRUE, pdMS_TO_TICKS(1));
    }
}

static void acquisition_task(void *arg)
{
    bool fast = (uintptr_t)arg == 0U;
    unsigned idx = fast ? 0U : 1U;
    QueueHandle_t queue = fast ? fast_samples : slow_samples;
    if (xSemaphoreTake(bus_mutex, portMAX_DELAY) != pdTRUE)
    {
        AppPanic();
    }
    if (fast)
    {
        AppBoardFastInit();
    }
    else
    {
        AppBoardSlowInit();
    }
    (void)xSemaphoreGive(bus_mutex);
    AppSample sample = {0};
    bool held = false, gap = true;
    uint32_t previous = HAL_GetTick();
    for (;;)
    {
        mark(fast ? 2U : 3U);
        if (fast)
        {
            if (xSemaphoreTake(bus_mutex, portMAX_DELAY) != pdTRUE)
            {
                AppPanic();
            }
            AppBoardEncoderService();
            AppBoardBusService();
            (void)xSemaphoreGive(bus_mutex);
        }
        bool enabled;
        taskENTER_CRITICAL();
        enabled = acquisition;
#ifdef VIRTUAL_ADXL
        if (fast && !enabled)
            VirtualFlush(&virtual_sensor);
#endif
        taskEXIT_CRITICAL();
        if (held)
        {
            if (xQueueSend(queue, &sample, 0) == pdTRUE)
            {
                held = false;
            }
            else
            {
                taskENTER_CRITICAL();
                ++pause_count[idx];
                taskEXIT_CRITICAL();
                gap = true;
            }
        }
        else if (enabled)
        {
            uint32_t now = HAL_GetTick();
            if ((uint32_t)(now - previous) > 20U)
            {
                gap = true;
            }
            if (xSemaphoreTake(bus_mutex, portMAX_DELAY) != pdTRUE)
            {
                AppPanic();
            }
#ifdef VIRTUAL_ADXL
            int read;
            if (fast) {
                uint64_t stamp = now_us();
                taskENTER_CRITICAL();
                read = (control.api.config.value[0] & 1U) ? VirtualRead(&virtual_sensor, stamp, &sample) : 0;
                taskEXIT_CRITICAL();
            } else {
                read = AppBoardSlowRead(now, now_us(), &sample);
            }
#else
            int read = fast ? AppBoardFastRead(now, now_us(), &sample)
                            : AppBoardSlowRead(now, now_us(), &sample);
#endif
            if (read)
            {
                AppBoardObserve(&sample);
            }
            (void)xSemaphoreGive(bus_mutex);
            static uint32_t error_ms[6];
            if (read && sample.status && (uint32_t)(now - error_ms[sample.sensor]) >= 1000U)
            {
                error_ms[sample.sensor] = now;
                AppLog("SENSOR", "id=%u rc=%ld flags=0x%x", sample.sensor, (long)sample.status,
                       sample.flags);
            }
            previous = HAL_GetTick();
            if (read)
            {
                if (gap)
                {
                    sample.flags |= APP_FLAG_GAP;
                    gap = false;
                }
                held = true;
            }
        }
        else
        {
            gap = true;
        }
        taskENTER_CRITICAL();
        if (!enabled && !held)
        {
            sensor_idle_mask |= 1U << idx;
        }
        else
        {
            sensor_idle_mask &= ~(1U << idx);
        }
        taskEXIT_CRITICAL();
        vTaskDelay(pdMS_TO_TICKS(1));
    }
}

static void info(uint8_t *b)
{
    memset(b, 0, 76);
    b[0] = 1;
    b[1] = APP_KIND_INFO;
    AppPut32(b + 4, boot_id);
    AppPut32(b + 8, HAL_GetUIDw0());
    AppPut32(b + 12, HAL_GetUIDw1());
    AppPut32(b + 16, HAL_GetUIDw2());
    AppPut32(b + 20, HAL_GetTick());
    AppPut32(b + 24, 2);
    AppPut32(b + 28, (uint32_t)AppBoardMotorReady());
    taskENTER_CRITICAL();
    for (unsigned i = 0; i < 5U; ++i)
    {
        AppPut32(b + 32U + 4U * i, control.api.config.value[i + 1U]);
    }
    taskEXIT_CRITICAL();
    AppPut32(b + 52, APP_RECORDS);
    AppPut32(b + 56, APP_SAMPLE_BYTES);
    AppPut32(b + 60, APP_HEARTBEAT_MS);
    AppPut32(b + 64, pc_endpoint.next_rx);
    AppPut32(b + 68, pc_endpoint.tx_count ? pc_endpoint.tx[pc_endpoint.tx_tail].message.sequence
                                          : pc_endpoint.next_tx);
    taskENTER_CRITICAL();
    AppPut32(b + 72, published_last_id);
    taskEXIT_CRITICAL();
}

static void communication_task(void *arg)
{
    (void)arg;
    uint32_t hello_ms = HAL_GetTick() - 1000U, health_ms = HAL_GetTick(),
             recover_ms = HAL_GetTick();
    uint32_t batch_ms = HAL_GetTick() - 40U;
    bool have_result = false;
    QueuedResult response;
    uint8_t bytes[UP_PAYLOAD_MAX];
    for (;;)
    {
        mark(1);
        uint32_t now = HAL_GetTick();
        UL_Status status = PC_Link_Service();
        if (status < 0)
        {
            fault_request(APP_FAULT_LINK);
            if ((uint32_t)(now - recover_ms) >= 100U)
            {
                recover_ms = now;
                (void)PC_Link_Recover();
            }
            vTaskDelay(pdMS_TO_TICKS(1));
            continue;
        }
        if (!have_result)
        {
            have_result = xQueueReceive(results, &response, 0) == pdTRUE;
        }
        if (have_result)
        {
            /* Only immutable boot is used by encoder, no cross-task motor reads. */
            AppControl encoding_context = {0};
            encoding_context.boot = boot_id;
            encoding_context.api.selector = response.selector;
            encoding_context.api.count = response.count;
            memcpy(encoding_context.api.word, response.word,
                   (size_t)response.count * sizeof(uint32_t));
            size_t n =
                AppEncodeReply(&encoding_context, &response.result, now, bytes, sizeof(bytes));
            if (!n)
            {
                AppPanic();
            }
            if (UP_Send(&pc_endpoint, bytes, n, NULL) == UL_OK)
            {
                have_result = false;
                taskENTER_CRITICAL();
                --outstanding;
                taskEXIT_CRITICAL();
            }
        }
        for (unsigned i = 0; i < 8U; ++i)
        {
            uint32_t pending;
            taskENTER_CRITICAL();
            pending = outstanding;
            taskEXIT_CRITICAL();
            if (pending >= 16U)
            {
                fault_request(APP_FAULT_LINK);
                break;
            }
            UP_Message m;
            if (UP_Receive(&pc_endpoint, &m) != UL_OK)
            {
                break;
            }
            if (m.size == 12U && m.data[0] == 1 && m.data[1] == APP_KIND_STORED && !m.data[2] &&
                !m.data[3])
            {
                if (!AppSpoolAck(&spool, AppGet32(m.data + 4), AppGet32(m.data + 8)))
                {
                    ++rejected;
                }
                continue;
            }
#ifdef VIRTUAL_ADXL
            if (m.size >= 2 && m.data[1] == 3U) {
                taskENTER_CRITICAL();
                if (!acquisition || !VirtualInput(&virtual_sensor, m.data, m.size, boot_id))
                    ++rejected;
                taskEXIT_CRITICAL();
                continue;
            }
#endif
            QueuedCommand item;
            if (!AppDecodeCommand(m.data, m.size, &item.command) || item.command.boot != boot_id)
            {
                ++rejected;
                continue;
            }
            bool stop = item.command.op == APP_ESTOP || item.command.op == APP_STOP ||
                        item.command.op == APP_DISARM;
            taskENTER_CRITICAL();
            if (stop)
            {
                ++epoch;
            }
            item.epoch = epoch;
            ++outstanding;
            taskEXIT_CRITICAL();
            if (xQueueSend(stop ? urgent : commands, &item, 0) != pdTRUE)
            {
                AppResult r = {item.command.id, item.command.op, APP_BUSY, 0, 0, 0, 0};
                AppLog("CMD", "id=%lu op=%u arg=%ld result=%u state=%u duty=%ld faults=0x%lx",
                       (unsigned long)item.command.id, item.command.op, (long)item.command.arg,
                       r.result, r.state, (long)r.duty, (unsigned long)r.faults);
                QueuedResult busy = {0};
                busy.result = r;
                busy.selector = (uint32_t)item.command.arg;
                if (xQueueSend(results, &busy, 0) != pdTRUE)
                {
                    AppPanic();
                }
                fault_request(APP_FAULT_LINK);
            }
            xTaskNotifyGive(handles[0]);
        }
        if ((uint32_t)(now - hello_ms) >= 1000U)
        {
            info(bytes);
            uint8_t discovery[UL_WIRE_MAX];
            size_t n;
            if (UP_Encode(UP_DISCOVERY, boot_id, 0, bytes, 76, discovery, sizeof(discovery), &n) ==
                    UL_OK &&
                UL_Write(pc_endpoint.link, discovery, n) == UL_OK)
            {
                hello_ms = now;
            }
        }
        if ((uint32_t)(now - health_ms) >= 1000U)
        {
            memset(bytes, 0, 52);
            bytes[0] = 1;
            bytes[1] = APP_KIND_HEALTH;
            AppPut32(bytes + 4, boot_id);
            AppPut32(bytes + 8, now);
            AppPut32(bytes + 12, (uint32_t)spool.count);
            AppPut32(bytes + 16, spool.committed);
            taskENTER_CRITICAL();
            AppPut32(bytes + 20, pause_count[0]);
            AppPut32(bytes + 24, pause_count[1]);
            AppPut32(bytes + 40, published_state);
            AppPut32(bytes + 44, published_faults);
            AppPut32(bytes + 48, (uint32_t)published_duty);
            taskEXIT_CRITICAL();
            AppPut32(bytes + 28, rejected);
            AppPut32(bytes + 32, pc_endpoint.retransmits);
            AppPut32(bytes + 36, pc_endpoint.invalid_frames);
            if (UP_Send(&pc_endpoint, bytes, 52, NULL) == UL_OK)
            {
                health_ms = now;
            }
        }
        taskENTER_CRITICAL();
        stream_busy = true;
        taskEXIT_CRITICAL();
        for (unsigned i = 0; i < 2U && spool.count < APP_RECORDS && spool.next_id != UINT32_MAX;
             ++i)
        {
            AppSample s;
            if (xQueueReceive(i ? slow_samples : fast_samples, &s, 0) == pdTRUE)
            {
                if (!AppSpoolPush(&spool, &s))
                {
                    AppPanic();
                }
            }
        }
        if ((uint32_t)(now - batch_ms) >= 40U)
        {
            uint8_t batch[APP_BATCH_BYTES];
            AppRecord *records[APP_BATCH_COUNT];
            size_t count = AppSpoolBatch(&spool, now, batch, records);
            if (count && UP_Send(&pc_endpoint, batch, 8U + count * APP_SAMPLE_BYTES, NULL) == UL_OK)
            {
                for (size_t i = 0; i < count; ++i)
                {
                    AppSpoolSent(&spool, records[i], now);
                }
                batch_ms = now;
            }
        }
        taskENTER_CRITICAL();
        published_spool_count = (uint32_t)spool.count;
        stream_busy = false;
        taskEXIT_CRITICAL();
        vTaskDelay(pdMS_TO_TICKS(1));
    }
}

static void health_task(void *arg)
{
    (void)arg;
    vTaskDelay(pdMS_TO_TICKS(3000));
    uint32_t log_ms = HAL_GetTick();
    for (;;)
    {
        uint32_t now = HAL_GetTick(), p[4];
        taskENTER_CRITICAL();
        memcpy(p, progress, sizeof(p));
        taskEXIT_CRITICAL();
        bool failed = false;
        for (unsigned i = 0; i < 4U; ++i)
        {
            if ((uint32_t)(now - p[i]) > (i < 2U ? 500U : 2000U))
            {
                failed = true;
            }
        }
        for (unsigned i = 0; i < 5U; ++i)
        {
            if (uxTaskGetStackHighWaterMark(handles[i]) < 64U)
            {
                failed = true;
            }
        }
        if ((uint32_t)(now - log_ms) >= 5000U)
        {
            log_ms = now;
            AppLog("HEALTH", "state=%lu faults=0x%lx duty=%ld rejected=%lu task_ok=%u",
                   (unsigned long)published_state, (unsigned long)published_faults,
                   (long)published_duty, (unsigned long)rejected, (unsigned)!failed);
        }
        if (failed)
        {
            fault_request(APP_FAULT_TASK);
        }
        else
        {
            IWDG->KR = 0xAAAAU;
        }
        vTaskDelay(pdMS_TO_TICKS(100));
    }
}

void AppStart(UART_HandleTypeDef *uart, I2C_HandleTypeDef *fast, I2C_HandleTypeDef *slow,
              TIM_HandleTypeDef *pwm)
{
    HAL_NVIC_SetPriorityGrouping(NVIC_PRIORITYGROUP_4);
    /* HAL timeouts need SysTick: finish pre-scheduler hardware IO before any
     * FreeRTOS object creation, which can mask SysTick until scheduler starts. */
    AppBoardInit(fast, slow, pwm);
    boot_id = AppBoardBoot();
    bus_mutex = xSemaphoreCreateMutexStatic(&bus_mutex_storage);
    if (!bus_mutex)
    {
        AppPanic();
    }
    AppLog("BOOT", "session=%lu motor_enabled=%u UART2=115200 DMA1 S5/S6", (unsigned long)boot_id,
           APP_MOTOR_COMMISSIONED);
    AppControlInit(&control, boot_id, AppBoardMotorReady(), AppBoardMotor, NULL);
    AppSpoolInit(&spool, boot_id);
    control.api.configure = configure;
    control.api.diagnostics = diagnostics;
    reset_flags = RCC->CSR;
    __HAL_RCC_CLEAR_RESET_FLAGS();
    commands = xQueueCreateStatic(8, sizeof(QueuedCommand), command_mem, &command_qcb);
    urgent = xQueueCreateStatic(8, sizeof(QueuedCommand), urgent_mem, &urgent_qcb);
    results = xQueueCreateStatic(24, sizeof(QueuedResult), result_mem, &result_qcb);
    fast_samples = xQueueCreateStatic(32, sizeof(AppSample), fast_mem, &fast_qcb);
    slow_samples = xQueueCreateStatic(16, sizeof(AppSample), slow_mem, &slow_qcb);
    if (!commands || !urgent || !results || !fast_samples || !slow_samples)
    {
        AppPanic();
    }
    if (PC_Link_Init(uart, boot_id, boot_id ^ 0xa5a5a5a5U) != UL_OK)
    {
        AppPanic();
    }
    last_tick = HAL_GetTick();
    uptime_ms = last_tick;
    for (unsigned i = 0; i < 4U; ++i)
    {
        progress[i] = last_tick;
    }
    handles[0] = xTaskCreateStatic(control_task, "motor", 1536, NULL, 5, stacks[0], &tcbs[0]);
    handles[1] = xTaskCreateStatic(communication_task, "uart", 1536, NULL, 4, stacks[1], &tcbs[1]);
    handles[2] = xTaskCreateStatic(acquisition_task, "fast-sensors", 1536, (void *)(uintptr_t)0, 3,
                                   stacks[2], &tcbs[2]);
    handles[3] = xTaskCreateStatic(acquisition_task, "slow-sensors", 1536, (void *)(uintptr_t)1, 2,
                                   stacks[3], &tcbs[3]);
    handles[4] = xTaskCreateStatic(health_task, "health", 1536, NULL, 1, stacks[4], &tcbs[4]);
    for (unsigned i = 0; i < 5U; ++i)
    {
        if (!handles[i])
        {
            AppPanic();
        }
    }
    /* Nominal ~8s at LSI=32kHz. Hardware timing must be measured on target. */
    IWDG->KR = 0xCCCCU;
    IWDG->KR = 0x5555U;
    IWDG->PR = 6U;
    IWDG->RLR = 999U;
    uint32_t budget = 1000000U;
    while (IWDG->SR != 0U && budget != 0U)
    {
        --budget;
    }
    if (!budget)
    {
        AppPanic();
    }
    IWDG->KR = 0xAAAAU;
    AppLog("RTOS", "starting 5 static tasks; shared I2C1 mutex; watchdog ~8s");
    vTaskStartScheduler();
    AppPanic();
}

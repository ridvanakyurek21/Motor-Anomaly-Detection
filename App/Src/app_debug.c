#include "app_debug.h"
#include "app_board.h"
#include "FreeRTOS.h"
#include "task.h"
#include "semphr.h"
#include <stdarg.h>
#include <stdio.h>
static StaticSemaphore_t log_storage;
static SemaphoreHandle_t log_mutex;

/* Integer-only logging: bounded records, no UART bytes and no debugger wait. */
void AppLog(const char *tag, const char *format, ...)
{
    char message[224];
    va_list ap;
    va_start(ap, format);
    (void)vsnprintf(message, sizeof(message), format, ap);
    va_end(ap);
    if (__get_IPSR() != 0U)
    {
        return;
    }
    int running = xTaskGetSchedulerState() != taskSCHEDULER_NOT_STARTED;
    if (running)
    {
        taskENTER_CRITICAL();
        if (!log_mutex)
        {
            log_mutex = xSemaphoreCreateMutexStatic(&log_storage);
        }
        taskEXIT_CRITICAL();
    }
    if (running && xSemaphoreTake(log_mutex, pdMS_TO_TICKS(20)) != pdTRUE)
    {
        return;
    }
    printf("[%lu][%s] %s\r\n", (unsigned long)HAL_GetTick(), tag, message);
    if (running)
    {
        (void)xSemaphoreGive(log_mutex);
    }
}

volatile struct
{
    uint32_t cfsr, hfsr, bfar, mmfar, ipsr, msp, psp, line;
    const char *reason;
} app_crash;

void AppFault(const char *reason)
{
    app_crash.cfsr = SCB->CFSR;
    app_crash.hfsr = SCB->HFSR;
    app_crash.bfar = SCB->BFAR;
    app_crash.mmfar = SCB->MMFAR;
    app_crash.ipsr = __get_IPSR();
    app_crash.msp = __get_MSP();
    app_crash.psp = __get_PSP();
    app_crash.reason = reason;
    __disable_irq();
    __HAL_RCC_GPIOB_CLK_ENABLE();
    GPIOB->BSRR = (uint32_t)(GPIO_PIN_0 | GPIO_PIN_1) << 16;
    /* Fault context: no libc locks, heap or RTOS calls. */
    const char *prefix = "\n[FATAL] ";
    while (*prefix)
    {
        if ((CoreDebug->DEMCR & CoreDebug_DEMCR_TRCENA_Msk) && (ITM->TCR & ITM_TCR_ITMENA_Msk) &&
            (ITM->TER & 1U) && ITM->PORT[0].u32)
        {
            (void)ITM_SendChar((uint32_t)(unsigned char)*prefix);
        }
        ++prefix;
    }
    while (*reason)
    {
        if ((CoreDebug->DEMCR & CoreDebug_DEMCR_TRCENA_Msk) && (ITM->TCR & ITM_TCR_ITMENA_Msk) &&
            (ITM->TER & 1U) && ITM->PORT[0].u32)
        {
            (void)ITM_SendChar((uint32_t)(unsigned char)*reason);
        }
        ++reason;
    }
    for (;;)
    {
        __NOP();
    }
}

void AppAssert(const char *file, int line)
{
    app_crash.line = (uint32_t)line;
    AppFault(file);
}

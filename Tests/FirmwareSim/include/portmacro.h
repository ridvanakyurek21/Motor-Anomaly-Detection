/* FreeRTOS V10.3.1 port for the MotorScope firmware simulator (x86-64 Linux host).
 *
 * The REAL kernel (Middlewares/Third_Party/FreeRTOS/Source/tasks.c, queue.c, list.c) runs on top of this port.
 * The port reproduces the semantics of the GCC/ARM_CM4F port the board uses:
 *   - BASEPRI-style critical sections (configMAX_SYSCALL_INTERRUPT_PRIORITY = 5), global nesting counter that
 *     starts at 0xaaaaaaaa, so interrupts stay masked from the first kernel critical section until the
 *     scheduler starts (exactly as on the Cortex-M4),
 *   - portYIELD = pend PendSV; the switch happens when no ISR runs and interrupts are unmasked,
 *   - xPortSysTickHandler / vPortValidateInterruptPriority / xPortIsInsideInterrupt like the M4 port,
 *   - port-optimised task selection (count leading zeros).
 * Each task is a host thread; exactly one of them owns the simulated CPU at any time (sim/port.c).
 * Interrupts are delivered asynchronously to the CPU-owning thread with a POSIX signal, so an ISR can interrupt
 * task code at any instruction, as on the MCU. */
#ifndef PORTMACRO_H
#define PORTMACRO_H

#include <stdint.h>

#define portCHAR char
#define portFLOAT float
#define portDOUBLE double
#define portLONG long
#define portSHORT short
#define portSTACK_TYPE uint32_t
#define portBASE_TYPE long

typedef portSTACK_TYPE StackType_t;
typedef long BaseType_t;
typedef unsigned long UBaseType_t;
typedef uint32_t TickType_t;
#define portMAX_DELAY (TickType_t)0xffffffffUL
#define portTICK_TYPE_IS_ATOMIC 1

#define portSTACK_GROWTH (-1)
#define portTICK_PERIOD_MS ((TickType_t)1000 / configTICK_RATE_HZ)
#define portBYTE_ALIGNMENT 8
/* 64-bit host pointers: the kernel aligns stack pointers through this type. */
#define portPOINTER_SIZE_TYPE uintptr_t

void vPortYield(void);
void vPortYieldFromISR(void);
#define portYIELD() vPortYield()
#define portEND_SWITCHING_ISR(xSwitchRequired) \
    do                                         \
    {                                          \
        if ((xSwitchRequired) != pdFALSE)      \
            vPortYieldFromISR();               \
    } while (0)
#define portYIELD_FROM_ISR(x) portEND_SWITCHING_ISR(x)

extern void vPortEnterCritical(void);
extern void vPortExitCritical(void);
uint32_t ulPortRaiseBASEPRI(void);
void vPortSetBASEPRI(uint32_t ulNewMaskValue);
void vPortRaiseBASEPRI(void);
#define portSET_INTERRUPT_MASK_FROM_ISR() ulPortRaiseBASEPRI()
#define portCLEAR_INTERRUPT_MASK_FROM_ISR(x) vPortSetBASEPRI(x)
#define portDISABLE_INTERRUPTS() vPortRaiseBASEPRI()
#define portENABLE_INTERRUPTS() vPortSetBASEPRI(0)
#define portENTER_CRITICAL() vPortEnterCritical()
#define portEXIT_CRITICAL() vPortExitCritical()

#define portTASK_FUNCTION_PROTO(vFunction, pvParameters) void vFunction(void *pvParameters)
#define portTASK_FUNCTION(vFunction, pvParameters) void vFunction(void *pvParameters)

#ifndef configUSE_PORT_OPTIMISED_TASK_SELECTION
#define configUSE_PORT_OPTIMISED_TASK_SELECTION 1
#endif
#if configUSE_PORT_OPTIMISED_TASK_SELECTION == 1
#if (configMAX_PRIORITIES > 32)
#error configMAX_PRIORITIES > 32 with port optimised task selection
#endif
#define portRECORD_READY_PRIORITY(uxPriority, uxReadyPriorities) (uxReadyPriorities) |= (1UL << (uxPriority))
#define portRESET_READY_PRIORITY(uxPriority, uxReadyPriorities) (uxReadyPriorities) &= ~(1UL << (uxPriority))
#define portGET_HIGHEST_PRIORITY(uxTopPriority, uxReadyPriorities) \
    uxTopPriority = (31UL - (uint32_t)__builtin_clz((uint32_t)(uxReadyPriorities)))
#endif

void vPortValidateInterruptPriority(void);
#define portASSERT_IF_INTERRUPT_PRIORITY_INVALID() vPortValidateInterruptPriority()

#define portNOP()
#define portINLINE __inline
#define portFORCE_INLINE inline __attribute__((always_inline))
BaseType_t xPortIsInsideInterrupt(void);
#define portMEMORY_BARRIER() __asm volatile("" ::: "memory")

#endif

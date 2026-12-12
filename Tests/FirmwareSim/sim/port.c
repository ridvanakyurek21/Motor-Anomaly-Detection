/* Simulated Cortex-M4 core + FreeRTOS port (see include/portmacro.h).
 *
 * CPU ownership: every FreeRTOS task is a host thread, but only the thread in `owner` executes firmware code; the
 * others sleep on their semaphore.  A context switch hands the CPU over (owner = next, post next, wait self).
 *
 * Interrupts: a peripheral thread pends an exception bit and sends SIGUSR1 to the owner.  The signal handler runs
 * the ISR on the interrupted task's stack at whatever instruction the task was executing, unless the exception is
 * masked (PRIMASK, BASEPRI >= priority) or another ISR / dispatch is active; a masked exception stays pending and
 * is taken when the mask is lowered, exactly like the NVIC.  No ISR nesting: an ISR always runs to completion
 * (the firmware gives UART/DMA the same priority, so on the MCU they do not nest either; only SysTick vs. UART
 * could, before the scheduler starts).  Equal priority: lower exception number first.  PendSV is the context
 * switch and is taken last, at its own (lowest) priority. */
#define _GNU_SOURCE
#include <errno.h>
#include <execinfo.h>
#include <pthread.h>
#include <semaphore.h>
#include <signal.h>
#include <stdarg.h>
#include <stdatomic.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

#include "FreeRTOS.h"
#include "task.h"
#include "stm32f4xx.h"
#include "cpu.h"
#include "mcu.h"

bool mcu_in_trap(void);

/* ---------------------------------------------------------------- core state (owned by the CPU thread) ---- */
static volatile uint32_t primask, basepri;
static volatile uint32_t model_depth, switching, in_dispatch;
static volatile int ipsr;
static _Atomic uint64_t pending[2];
static _Atomic uint64_t enabled[2] = {(1ULL << SIM_EXC_PENDSV) | (1ULL << SIM_EXC_SYSTICK), 0};
static _Atomic unsigned long owner;
volatile uint64_t cpu_stat_isr[SIM_EXC_COUNT];
volatile uint64_t cpu_stat_switches;

typedef struct Thread
{
    pthread_t tid;
    sem_t sem;
    TaskFunction_t code;
    void *params;
} Thread;

extern void *volatile pxCurrentTCB; /* tasks.c */
static UBaseType_t uxCriticalNesting = 0xaaaaaaaa; /* as GCC/ARM_CM4F/port.c */

uint64_t sim_now_ns(void)
{
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (uint64_t)t.tv_sec * 1000000000ULL + (uint64_t)t.tv_nsec;
}

void sim_fatal(int code, const char *fmt, ...)
{
    va_list ap;
    va_start(ap, fmt);
    fprintf(stderr, "\n[FWSIM] ");
    vfprintf(stderr, fmt, ap);
    fprintf(stderr, "\n");
    va_end(ap);
    fflush(stdout);
    fflush(stderr);
    _exit(code);
}

/* ------------------------------------------------------------------------------------------- vectors ---- */
#define WEAK __attribute__((weak))
void SysTick_Handler(void);
void USART2_IRQHandler(void);
void DMA1_Stream5_IRQHandler(void);
void DMA1_Stream6_IRQHandler(void);
WEAK void OTG_FS_IRQHandler(void);
WEAK void ADC_IRQHandler(void);
WEAK void EXTI0_IRQHandler(void);

typedef void (*Vector)(void);
static Vector vector(int exc)
{
    switch (exc)
    {
    case SIM_EXC_SYSTICK:
        return SysTick_Handler;
    case SIM_EXC_IRQ0 + USART2_IRQn:
        return USART2_IRQHandler;
    case SIM_EXC_IRQ0 + DMA1_Stream5_IRQn:
        return DMA1_Stream5_IRQHandler;
    case SIM_EXC_IRQ0 + DMA1_Stream6_IRQn:
        return DMA1_Stream6_IRQHandler;
    case SIM_EXC_IRQ0 + OTG_FS_IRQn:
        return OTG_FS_IRQHandler;
    default:
        return NULL;
    }
}

unsigned cpu_priority(int exc)
{
    if (exc >= SIM_EXC_IRQ0)
        return (unsigned)(*(volatile uint8_t *)mcu_alias((uintptr_t)&NVIC->IP[exc - SIM_EXC_IRQ0]) >> 4);
    if (exc >= 4)
        return (unsigned)(*(volatile uint8_t *)mcu_alias((uintptr_t)&SCB->SHP[exc - 4]) >> 4);
    return 0;
}

static bool is_owner(void)
{
    return (unsigned long)pthread_self() == atomic_load(&owner);
}

bool cpu_in_isr(void)
{
    return ipsr != 0;
}

static bool exc_masked(int exc)
{
    if (primask)
        return true;
    if (basepri && cpu_priority(exc) >= (basepri >> 4))
        return true;
    return false;
}

static Thread *current_thread(void)
{
    StackType_t *top = *(StackType_t *volatile *)pxCurrentTCB;
    Thread *t;
    memcpy(&t, (uint8_t *)(top + 3), sizeof t);
    return t;
}

static void do_switch(void) /* PendSV */
{
    switching = 1;
    Thread *old = current_thread();
    vTaskSwitchContext();
    Thread *next = current_thread();
    if (next != old)
    {
        ++cpu_stat_switches;
        atomic_store(&owner, (unsigned long)next->tid);
        sem_post(&next->sem);
        while (sem_wait(&old->sem) != 0)
        {
        }
    }
    switching = 0;
}

static void cpu_dispatch(void)
{
    if (in_dispatch || ipsr || model_depth || switching || !is_owner())
        return;
    in_dispatch = 1;
    for (;;)
    {
        if (primask)
            break;
        int best = -1;
        unsigned best_prio = 99;
        for (int w = 0; w < 2; ++w)
        {
            uint64_t bits = atomic_load(&pending[w]) & atomic_load(&enabled[w]);
            while (bits)
            {
                int b = __builtin_ctzll(bits);
                bits &= bits - 1;
                int exc = w * 64 + b;
                if (exc_masked(exc))
                    continue;
                unsigned p = cpu_priority(exc);
                if (p < best_prio)
                {
                    best_prio = p;
                    best = exc;
                }
            }
        }
        if (best < 0)
            break;
        atomic_fetch_and(&pending[best / 64], ~(1ULL << (best % 64)));
        if (best == SIM_EXC_PENDSV)
        {
            if (pxCurrentTCB && xTaskGetSchedulerState() != taskSCHEDULER_NOT_STARTED)
                do_switch();
            continue;
        }
        Vector v = vector(best);
        ipsr = best;
        ++cpu_stat_isr[best];
        if (v)
            v();
        mcu_after_isr(best);
        ipsr = 0;
    }
    in_dispatch = 0;
}

static void try_dispatch(void)
{
    if (mcu_in_trap())
        return;
    if (!ipsr && !primask && !model_depth && !switching && !in_dispatch && (atomic_load(&pending[0]) | atomic_load(&pending[1])))
        cpu_dispatch();
}

static void on_signal(int sig)
{
    (void)sig;
    int e = errno;
    cpu_dispatch();
    errno = e;
}

void cpu_pend(int exc)
{
    atomic_fetch_or(&pending[exc / 64], 1ULL << (exc % 64));
    unsigned long o = atomic_load(&owner);
    if (o == (unsigned long)pthread_self())
    {
        try_dispatch();
        return;
    }
    if (o)
        pthread_kill((pthread_t)o, SIGUSR1);
}

void cpu_irq_enable(int irqn, bool on)
{
    int exc = SIM_EXC_IRQ0 + irqn;
    if (on)
        atomic_fetch_or(&enabled[exc / 64], 1ULL << (exc % 64));
    else
        atomic_fetch_and(&enabled[exc / 64], ~(1ULL << (exc % 64)));
    if (on && is_owner())
        try_dispatch();
}

bool cpu_irq_enabled(int irqn)
{
    int exc = SIM_EXC_IRQ0 + irqn;
    return (atomic_load(&enabled[exc / 64]) >> (exc % 64)) & 1U;
}

bool cpu_irq_pending(int irqn)
{
    int exc = SIM_EXC_IRQ0 + irqn;
    return (atomic_load(&pending[exc / 64]) >> (exc % 64)) & 1U;
}

void cpu_irq_clear(int irqn)
{
    int exc = SIM_EXC_IRQ0 + irqn;
    atomic_fetch_and(&pending[exc / 64], ~(1ULL << (exc % 64)));
}

void cpu_model_enter(void)
{
    ++model_depth;
}

void cpu_model_exit(void)
{
    if (--model_depth == 0)
        try_dispatch();
}

static void on_dump(int sig)
{
    (void)sig;
    char line[256];
    int n = snprintf(line, sizeof line,
                     "[FWSIM] cpu: ipsr=%d primask=%u basepri=0x%x model=%u switching=%u in_dispatch=%u pend=0x%llx/0x%llx\n",
                     ipsr, primask, basepri, model_depth, switching, in_dispatch,
                     (unsigned long long)atomic_load(&pending[0]), (unsigned long long)atomic_load(&pending[1]));
    if (n > 0)
        (void)!write(2, line, (size_t)n);
    void *bt[64];
    int k = backtrace(bt, 64);
    backtrace_symbols_fd(bt, k, 2);
}

void cpu_debug_dump(void)
{
    unsigned long o = atomic_load(&owner);
    if (o)
        pthread_kill((pthread_t)o, SIGUSR2);
}

void cpu_init_main_thread(void)
{
    signal(SIGUSR2, on_dump);
    struct sigaction sa;
    memset(&sa, 0, sizeof sa);
    sa.sa_handler = on_signal;
    sa.sa_flags = SA_RESTART;
    sigemptyset(&sa.sa_mask);
    sigaction(SIGUSR1, &sa, NULL);
    atomic_store(&owner, (unsigned long)pthread_self());
}

/* ----------------------------------------------------------------------------- CMSIS intrinsics -------- */
uint32_t sim_get_primask(void)
{
    return primask;
}

void sim_set_primask(uint32_t value)
{
    primask = value & 1U;
    __atomic_signal_fence(__ATOMIC_SEQ_CST);
    if (!primask)
        try_dispatch();
}

uint32_t sim_get_ipsr(void)
{
    return (uint32_t)ipsr;
}

void sim_nop(void)
{
    __builtin_ia32_pause();
}

void sim_wfi(void)
{
    __builtin_ia32_pause();
}

/* ------------------------------------------------------------------------------------- FreeRTOS port ---- */
void vPortRaiseBASEPRI(void)
{
    basepri = configMAX_SYSCALL_INTERRUPT_PRIORITY;
    __atomic_signal_fence(__ATOMIC_SEQ_CST);
}

uint32_t ulPortRaiseBASEPRI(void)
{
    uint32_t old = basepri;
    basepri = configMAX_SYSCALL_INTERRUPT_PRIORITY;
    __atomic_signal_fence(__ATOMIC_SEQ_CST);
    return old;
}

void vPortSetBASEPRI(uint32_t value)
{
    basepri = value;
    __atomic_signal_fence(__ATOMIC_SEQ_CST);
    try_dispatch();
}

void vPortEnterCritical(void)
{
    vPortRaiseBASEPRI();
    uxCriticalNesting++;
    if (uxCriticalNesting == 1)
    {
        configASSERT(ipsr == 0); /* VECTACTIVE == 0: not the ISR-safe variant */
    }
}

void vPortExitCritical(void)
{
    configASSERT(uxCriticalNesting);
    uxCriticalNesting--;
    if (uxCriticalNesting == 0)
        vPortSetBASEPRI(0);
}

void vPortYield(void)
{
    cpu_pend(SIM_EXC_PENDSV);
}

void vPortYieldFromISR(void)
{
    atomic_fetch_or(&pending[0], 1ULL << SIM_EXC_PENDSV);
}

void xPortSysTickHandler(void)
{
    vPortRaiseBASEPRI();
    if (xTaskIncrementTick() != pdFALSE)
        atomic_fetch_or(&pending[0], 1ULL << SIM_EXC_PENDSV);
    basepri = 0; /* vPortClearBASEPRIFromISR */
}

void vPortValidateInterruptPriority(void)
{
    if (ipsr >= SIM_EXC_IRQ0)
    {
        configASSERT(cpu_priority(ipsr) >= configLIBRARY_MAX_SYSCALL_INTERRUPT_PRIORITY);
    }
    /* 4 priority bits: all of them must be preemption priority (NVIC_PRIORITYGROUP_4 = PRIGROUP 3) */
    configASSERT(((AREG(SCB->AIRCR) >> 8) & 7U) <= 3U);
}

BaseType_t xPortIsInsideInterrupt(void)
{
    return ipsr != 0 ? pdTRUE : pdFALSE;
}

/* SVC / PendSV vector names (FreeRTOSConfig maps vPortSVCHandler -> SVC_Handler): nothing to do on the host. */
void vPortSVCHandler(void)
{
}
void xPortPendSVHandler(void)
{
}

static void *task_thread(void *arg)
{
    Thread *t = arg;
    while (sem_wait(&t->sem) != 0)
    {
    }
    /* first run: we were handed the CPU by do_switch() / xPortStartScheduler() */
    switching = 0;
    in_dispatch = 0;
    try_dispatch();
    t->code(t->params);
    /* prvTaskExitError() on the M4: a task returned */
    configASSERT(uxCriticalNesting == ~0UL);
    sim_fatal(5, "task function returned");
}

StackType_t *pxPortInitialiseStack(StackType_t *pxTopOfStack, TaskFunction_t pxCode, void *pvParameters)
{
    Thread *t = calloc(1, sizeof *t);
    if (!t)
        sim_fatal(6, "out of memory");
    t->code = pxCode;
    t->params = pvParameters;
    sem_init(&t->sem, 0, 0);
    pthread_attr_t a;
    pthread_attr_init(&a);
    pthread_attr_setstacksize(&a, 1U << 20);
    pthread_attr_setdetachstate(&a, PTHREAD_CREATE_DETACHED);
    if (pthread_create(&t->tid, &a, task_thread, t) != 0)
        sim_fatal(6, "pthread_create failed");
    pthread_attr_destroy(&a);
    /* keep the Thread pointer in the top words of the task stack; the TCB's pxTopOfStack points below it and
     * never moves on this port, so the low end of the stack keeps its 0xa5 fill (high-water mark, overflow
     * check method 2 work as on the target, they just measure a host thread that does not use this memory) */
    memcpy((uint8_t *)(pxTopOfStack - 1), &t, sizeof t);
    return pxTopOfStack - 4;
}

BaseType_t xPortStartScheduler(void)
{
    /* as GCC/ARM_CM4F: PendSV and SysTick at the lowest (kernel) priority */
    *(volatile uint32_t *)0xe000ed20 |= ((uint32_t)configKERNEL_INTERRUPT_PRIORITY << 16UL);
    *(volatile uint32_t *)0xe000ed20 |= ((uint32_t)configKERNEL_INTERRUPT_PRIORITY << 24UL);
    /* vPortSetupTimerInterrupt() */
    SysTick->CTRL = 0UL;
    SysTick->VAL = 0UL;
    SysTick->LOAD = (configCPU_CLOCK_HZ / configTICK_RATE_HZ) - 1UL;
    SysTick->CTRL = SysTick_CTRL_CLKSOURCE_Msk | SysTick_CTRL_TICKINT_Msk | SysTick_CTRL_ENABLE_Msk;
    uxCriticalNesting = 0;
    Thread *first = current_thread();
    switching = 1;
    in_dispatch = 1;
    basepri = 0; /* vPortStartFirstTask: the first task runs with interrupts enabled */
    sigset_t s;
    sigemptyset(&s);
    sigaddset(&s, SIGUSR1);
    pthread_sigmask(SIG_BLOCK, &s, NULL);
    atomic_store(&owner, (unsigned long)first->tid);
    sem_post(&first->sem);
    for (;;)
        pause();
    return 0;
}

void vPortEndScheduler(void)
{
    sim_fatal(7, "vPortEndScheduler");
}

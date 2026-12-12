/* Simulated Cortex-M4 core of the firmware simulator: interrupt masking, NVIC, exception dispatch. */
#ifndef FWSIM_CPU_H
#define FWSIM_CPU_H
#include <stdint.h>
#include <stdbool.h>

#define SIM_EXC_PENDSV 14
#define SIM_EXC_SYSTICK 15
#define SIM_EXC_IRQ0 16
#define SIM_EXC_COUNT 128

/* Pend an exception (exception number = 16 + IRQn for device IRQs). Callable from any host thread. */
void cpu_pend(int exc);
/* NVIC enable state of a device IRQ (IRQn >= 0). */
void cpu_irq_enable(int irqn, bool on);
bool cpu_irq_enabled(int irqn);
bool cpu_irq_pending(int irqn);
void cpu_irq_clear(int irqn);
/* Current priority (0..15) of an exception, read from NVIC->IP / SCB->SHP like the hardware does. */
unsigned cpu_priority(int exc);

/* Called with the CPU owned (thread or ISR context): masks interrupts while a simulator model is entered from the
 * firmware side, so no ISR / context switch can run while a host mutex is held. */
void cpu_model_enter(void);
void cpu_model_exit(void);

/* Peripheral models hook: called on the CPU right after an ISR returned (level re-evaluation, w1c side effects). */
void mcu_after_isr(int exc);

/* The CPU-owning thread calls this at boot before fw_main(). */
void cpu_init_main_thread(void);
bool cpu_in_isr(void);
uint64_t sim_now_ns(void);
void sim_fatal(int code, const char *fmt, ...) __attribute__((noreturn, format(printf, 2, 3)));

/* statistics */
extern volatile uint64_t cpu_stat_isr[SIM_EXC_COUNT];
extern volatile uint64_t cpu_stat_switches;
#endif

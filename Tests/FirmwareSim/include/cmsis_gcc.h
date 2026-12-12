/* Host (x86-64) replacement for CMSIS cmsis_gcc.h used by the firmware simulator.
 *
 * Same macro/intrinsic names as the ARM header.  The instructions that matter for behaviour are mapped to the
 * simulated Cortex-M4 core (Tests/FirmwareSim/sim/cpu.c):
 *   __disable_irq/__enable_irq/__get_PRIMASK/__set_PRIMASK  -> interrupt mask of the simulated core
 *   __get_BASEPRI/__set_BASEPRI                             -> same mask (all firmware IRQs are <= syscall prio)
 *   __get_IPSR                                              -> exception number while an ISR runs, else 0
 * Everything else (barriers, bit tricks) is the plain host equivalent. */
#ifndef __CMSIS_GCC_H
#define __CMSIS_GCC_H

#include <stdint.h>

#ifndef __has_builtin
#define __has_builtin(x) (0)
#endif

#define __ASM __asm
#define __INLINE inline
#define __STATIC_INLINE static inline
#define __STATIC_FORCEINLINE __attribute__((always_inline)) static inline
#define __NO_RETURN __attribute__((__noreturn__))
#define __USED __attribute__((used))
#define __WEAK __attribute__((weak))
#define __PACKED __attribute__((packed, aligned(1)))
#define __PACKED_STRUCT struct __attribute__((packed, aligned(1)))
#define __PACKED_UNION union __attribute__((packed, aligned(1)))
#define __ALIGNED(x) __attribute__((aligned(x)))
#define __RESTRICT __restrict
#define __COMPILER_BARRIER() __asm volatile("" ::: "memory")

#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Wpacked"
#pragma GCC diagnostic ignored "-Wattributes"
struct __attribute__((packed)) T_UINT32 { uint32_t v; };
struct __attribute__((packed, aligned(1))) T_UINT16_WRITE { uint16_t v; };
struct __attribute__((packed, aligned(1))) T_UINT16_READ { uint16_t v; };
struct __attribute__((packed, aligned(1))) T_UINT32_WRITE { uint32_t v; };
struct __attribute__((packed, aligned(1))) T_UINT32_READ { uint32_t v; };
#pragma GCC diagnostic pop
#define __UNALIGNED_UINT32(x) (((struct T_UINT32 *)(x))->v)
#define __UNALIGNED_UINT16_WRITE(addr, val) (void)((((struct T_UINT16_WRITE *)(void *)(addr))->v) = (val))
#define __UNALIGNED_UINT16_READ(addr) (((const struct T_UINT16_READ *)(const void *)(addr))->v)
#define __UNALIGNED_UINT32_WRITE(addr, val) (void)((((struct T_UINT32_WRITE *)(void *)(addr))->v) = (val))
#define __UNALIGNED_UINT32_READ(addr) (((const struct T_UINT32_READ *)(const void *)(addr))->v)

/* ---- simulated core (sim/cpu.c) ---- */
uint32_t sim_get_primask(void);
void sim_set_primask(uint32_t value);
uint32_t sim_get_ipsr(void);
void sim_nop(void);
void sim_wfi(void);

#define __NOP() sim_nop()
#define __WFI() sim_wfi()
#define __WFE() sim_wfi()
#define __SEV() ((void)0)
#define __BKPT(value) __builtin_trap()

__STATIC_FORCEINLINE void __ISB(void) { __sync_synchronize(); }
__STATIC_FORCEINLINE void __DSB(void) { __sync_synchronize(); }
__STATIC_FORCEINLINE void __DMB(void) { __sync_synchronize(); }
__STATIC_FORCEINLINE uint32_t __REV(uint32_t v) { return __builtin_bswap32(v); }
__STATIC_FORCEINLINE uint32_t __REV16(uint32_t v)
{
    return ((v & 0xFF00FF00U) >> 8) | ((v & 0x00FF00FFU) << 8);
}
__STATIC_FORCEINLINE int16_t __REVSH(int16_t v) { return (int16_t)__builtin_bswap16((uint16_t)v); }
__STATIC_FORCEINLINE uint32_t __ROR(uint32_t a, uint32_t b)
{
    b %= 32U;
    return b ? (a >> b) | (a << (32U - b)) : a;
}
__STATIC_FORCEINLINE uint32_t __RBIT(uint32_t v)
{
    uint32_t r = 0;
    for (int i = 0; i < 32; ++i)
        r |= ((v >> i) & 1U) << (31 - i);
    return r;
}
__STATIC_FORCEINLINE uint8_t __CLZ(uint32_t v) { return v ? (uint8_t)__builtin_clz(v) : 32U; }
__STATIC_FORCEINLINE uint32_t __LDREXW(volatile uint32_t *a) { return *a; }
__STATIC_FORCEINLINE uint16_t __LDREXH(volatile uint16_t *a) { return *a; }
__STATIC_FORCEINLINE uint8_t __LDREXB(volatile uint8_t *a) { return *a; }
__STATIC_FORCEINLINE uint32_t __STREXW(uint32_t v, volatile uint32_t *a) { *a = v; return 0; }
__STATIC_FORCEINLINE uint32_t __STREXH(uint16_t v, volatile uint16_t *a) { *a = v; return 0; }
__STATIC_FORCEINLINE uint32_t __STREXB(uint8_t v, volatile uint8_t *a) { *a = v; return 0; }
__STATIC_FORCEINLINE void __CLREX(void) {}
__STATIC_FORCEINLINE int32_t __SSAT(int32_t val, uint32_t sat)
{
    if (sat >= 1U && sat <= 32U)
    {
        const int32_t max = (int32_t)((1U << (sat - 1U)) - 1U), min = -1 - max;
        return val > max ? max : (val < min ? min : val);
    }
    return val;
}
__STATIC_FORCEINLINE uint32_t __USAT(int32_t val, uint32_t sat)
{
    if (sat <= 31U)
    {
        const uint32_t max = (1U << sat) - 1U;
        return val > (int32_t)max ? max : (val < 0 ? 0U : (uint32_t)val);
    }
    return (uint32_t)val;
}

__STATIC_FORCEINLINE void __enable_irq(void) { sim_set_primask(0); }
__STATIC_FORCEINLINE void __disable_irq(void) { sim_set_primask(1); }
__STATIC_FORCEINLINE uint32_t __get_PRIMASK(void) { return sim_get_primask(); }
__STATIC_FORCEINLINE void __set_PRIMASK(uint32_t m) { sim_set_primask(m & 1U); }
__STATIC_FORCEINLINE uint32_t __get_BASEPRI(void) { return sim_get_primask() ? (5U << 4) : 0U; }
__STATIC_FORCEINLINE void __set_BASEPRI(uint32_t b) { sim_set_primask(b ? 1U : 0U); }
__STATIC_FORCEINLINE void __set_BASEPRI_MAX(uint32_t b) { if (b) sim_set_primask(1U); }
__STATIC_FORCEINLINE uint32_t __get_IPSR(void) { return sim_get_ipsr(); }
__STATIC_FORCEINLINE uint32_t __get_CONTROL(void) { return 2U; }
__STATIC_FORCEINLINE void __set_CONTROL(uint32_t c) { (void)c; }
__STATIC_FORCEINLINE uint32_t __get_APSR(void) { return 0U; }
__STATIC_FORCEINLINE uint32_t __get_xPSR(void) { return sim_get_ipsr(); }
__STATIC_FORCEINLINE uint32_t __get_PSP(void) { return 0x20010000U; }
__STATIC_FORCEINLINE void __set_PSP(uint32_t v) { (void)v; }
__STATIC_FORCEINLINE uint32_t __get_MSP(void) { return 0x20020000U; }
__STATIC_FORCEINLINE void __set_MSP(uint32_t v) { (void)v; }
__STATIC_FORCEINLINE uint32_t __get_FAULTMASK(void) { return 0U; }
__STATIC_FORCEINLINE void __set_FAULTMASK(uint32_t v) { (void)v; }
__STATIC_FORCEINLINE void __enable_fault_irq(void) {}
__STATIC_FORCEINLINE void __disable_fault_irq(void) {}
__STATIC_FORCEINLINE uint32_t __get_FPSCR(void) { return 0U; }
__STATIC_FORCEINLINE void __set_FPSCR(uint32_t v) { (void)v; }

#endif

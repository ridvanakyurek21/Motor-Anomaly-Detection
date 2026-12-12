/* STM32F407 model of the firmware simulator: memory map, MMIO traps, RCC, GPIO, NVIC/SysTick/SCB, IWDG, RNG,
 * TIM1/TIM3, DMA1 streams 5/6 + USART2 (bit-timed UART line), board wiring to the device models (devices.c).
 *
 * MMIO with side effects.  Peripheral memory is a memfd mapped twice: at the STM32 address for the firmware and
 * at an alias for the models.  Pages whose registers have side effects (write-1-to-clear flags, set/reset
 * registers, read-to-clear sequences, self-clearing bits, NVIC set/clear-enable ...) are PROT_NONE in the firmware
 * view: each firmware access faults (SIGSEGV), the page is opened, the faulting instruction is single-stepped
 * (EFLAGS.TF -> SIGTRAP), the page is closed again and the register semantics are applied with the old and the new
 * value.  So the unmodified ST HAL (UART, DMA, GPIO, RCC, TIM, CORTEX) and the firmware's own direct register
 * accesses (IWDG->KR, RNG, RCC->CSR, GPIOB->BSRR in AppFault, ...) run against registers that behave like the
 * silicon.  The models touch registers only through the alias, under mcu_lock(). */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <math.h>
#include <pthread.h>
#include <signal.h>
#include <stdarg.h>
#include <stdatomic.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/socket.h>
#include <time.h>
#include <ucontext.h>
#include <unistd.h>

#include "stm32f4xx.h"
#include "cpu.h"
#include "mcu.h"

/* ------------------------------------------------------------------------------------ memory map ---- */
#define PER_BASE 0x40000000UL
#define PER_SIZE 0x10070000UL
#define SCS_BASE_ 0xE0000000UL
#define SCS_SIZE 0x00100000UL
#define SYS_BASE 0x1FFF0000UL
#define SYS_SIZE 0x00010000UL
#define SRAM_LO 0x20000000UL
#define SRAM_HI 0x20020000UL

static uint8_t *per_alias, *scs_alias, *sys_alias;

void *mcu_alias(uintptr_t a)
{
    if (a >= PER_BASE && a < PER_BASE + PER_SIZE)
        return per_alias + (a - PER_BASE);
    if (a >= SCS_BASE_ && a < SCS_BASE_ + SCS_SIZE)
        return scs_alias + (a - SCS_BASE_);
    if (a >= SYS_BASE && a < SYS_BASE + SYS_SIZE)
        return sys_alias + (a - SYS_BASE);
    return (void *)a;
}

static uint8_t *map_twice(uintptr_t base, size_t size, const char *name)
{
    int fd = memfd_create(name, 0);
    if (fd < 0 || ftruncate(fd, (off_t)size) != 0)
        sim_fatal(10, "memfd %s: %s", name, strerror(errno));
    void *cpu = mmap((void *)base, size, PROT_READ | PROT_WRITE, MAP_SHARED | MAP_FIXED_NOREPLACE, fd, 0);
    if (cpu != (void *)base)
        sim_fatal(10, "cannot map %s at 0x%lx (got %p): %s", name, (unsigned long)base, cpu, strerror(errno));
    void *alias = mmap(NULL, size, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
    if (alias == MAP_FAILED)
        sim_fatal(10, "alias %s: %s", name, strerror(errno));
    close(fd);
    return alias;
}

/* ----------------------------------------------------------------------------------- shared state ---- */
static pthread_mutex_t hw = PTHREAD_RECURSIVE_MUTEX_INITIALIZER_NP;
void mcu_lock(void)
{
    pthread_mutex_lock(&hw);
}
void mcu_unlock(void)
{
    pthread_mutex_unlock(&hw);
}

static int uart_fd = -1, ctl_fd = -1;
static uint32_t lsi_hz = 32000;
static uint64_t boot_ns;

/* statistics (reported on "stats") */
static uint64_t st_rx_bytes, st_rx_lost, st_rx_ore, st_rx_fe, st_tx_bytes, st_ticks, st_ticks_lost, st_traps,
    st_dma_te, st_flags_at_enable, st_idle;

/* --------------------------------------------------------------------------------------- clocks ---- */
static uint32_t sysclk(void)
{
    uint32_t cfgr = AREG(RCC->CFGR), sws = (cfgr >> 2) & 3U;
    if (sws == 0)
        return HSI_VALUE;
    if (sws == 1)
        return HSE_VALUE;
    uint32_t p = AREG(RCC->PLLCFGR);
    double src = (p & RCC_PLLCFGR_PLLSRC) ? HSE_VALUE : HSI_VALUE;
    uint32_t m = p & 0x3FU, n = (p >> 6) & 0x1FFU, pp = (((p >> 16) & 3U) + 1U) * 2U;
    if (!m)
        return 0;
    return (uint32_t)(src / m * n / pp);
}

uint32_t mcu_hclk(void)
{
    static const uint16_t div[16] = {1, 1, 1, 1, 1, 1, 1, 1, 2, 4, 8, 16, 64, 128, 256, 512};
    return sysclk() / div[(AREG(RCC->CFGR) >> 4) & 0xFU];
}

static uint32_t apb(unsigned shift)
{
    static const uint8_t div[8] = {1, 1, 1, 1, 2, 4, 8, 16};
    return mcu_hclk() / div[(AREG(RCC->CFGR) >> shift) & 7U];
}
uint32_t mcu_pclk1(void)
{
    return apb(10);
}
uint32_t mcu_pclk2(void)
{
    return apb(13);
}

/* ----------------------------------------------------------------------------------------- report ---- */
static pthread_mutex_t report_mtx = PTHREAD_MUTEX_INITIALIZER;
void mcu_report(const char *fmt, ...)
{
    if (ctl_fd < 0)
        return;
    char line[512];
    va_list ap;
    va_start(ap, fmt);
    int n = vsnprintf(line, sizeof line - 1, fmt, ap);
    va_end(ap);
    if (n < 0)
        return;
    if (n > (int)sizeof line - 2)
        n = (int)sizeof line - 2;
    line[n++] = '\n';
    pthread_mutex_lock(&report_mtx);
    ssize_t off = 0;
    while (off < n)
    {
        ssize_t w = write(ctl_fd, line + off, (size_t)(n - off));
        if (w <= 0)
            break;
        off += w;
    }
    pthread_mutex_unlock(&report_mtx);
}

/* ======================================================================================= NVIC ====== */
static void nvic_write(uintptr_t a, uint32_t old, uint32_t v)
{
    uintptr_t off = a - 0xE000E100UL;
    unsigned group = (unsigned)(off / 0x80U), word = (unsigned)((off % 0x80U) / 4U);
    if (word >= 8)
        return;
    for (unsigned b = 0; b < 32; ++b)
    {
        if (!(v & (1U << b)))
            continue;
        int irqn = (int)(word * 32 + b);
        if (irqn >= SIM_EXC_COUNT - SIM_EXC_IRQ0)
            continue;
        switch (group)
        {
        case 0: /* ISER */
            cpu_irq_enable(irqn, true);
            break;
        case 1: /* ICER */
            cpu_irq_enable(irqn, false);
            break;
        case 2: /* ISPR */
            cpu_pend(SIM_EXC_IRQ0 + irqn);
            break;
        case 3: /* ICPR */
            cpu_irq_clear(irqn);
            break;
        default:
            break;
        }
    }
    (void)old;
    /* registers read back the state, not the written value */
    uint32_t en = 0, pe = 0;
    for (unsigned b = 0; b < 32; ++b)
    {
        int irqn = (int)(word * 32 + b);
        if (irqn >= SIM_EXC_COUNT - SIM_EXC_IRQ0)
            break;
        if (cpu_irq_enabled(irqn))
            en |= 1U << b;
        if (cpu_irq_pending(irqn))
            pe |= 1U << b;
    }
    AREG(NVIC->ISER[word]) = en;
    AREG(NVIC->ICER[word]) = en;
    AREG(NVIC->ISPR[word]) = pe;
    AREG(NVIC->ICPR[word]) = pe;
}

/* ===================================================================================== SysTick ====== */
static uint64_t tick_next, tick_period, tick_pend_since;
static uint32_t tick_owed;
static bool tick_pending;

static void systick_reconfigure(uint64_t now)
{
    uint32_t ctrl = AREG(SysTick->CTRL), load = AREG(SysTick->LOAD) & 0xFFFFFFU;
    uint32_t clk = (ctrl & SysTick_CTRL_CLKSOURCE_Msk) ? mcu_hclk() : mcu_hclk() / 8U;
    if (!(ctrl & SysTick_CTRL_ENABLE_Msk) || !clk || !load)
    {
        tick_period = 0;
        return;
    }
    tick_period = (uint64_t)((double)(load + 1U) * 1e9 / (double)clk);
    tick_next = now + tick_period;
}

static void systick_poll(uint64_t now)
{
    if (!tick_period)
        return;
    while (now >= tick_next)
    {
        tick_next += tick_period;
        AREG(SysTick->CTRL) |= SysTick_CTRL_COUNTFLAG_Msk;
        if (!(AREG(SysTick->CTRL) & SysTick_CTRL_TICKINT_Msk))
            continue;
        /* The NVIC keeps one pending bit: a tick the CPU did not take within a whole period (interrupts masked,
         * higher-priority ISR) is lost, as on the MCU.  Ticks that are merely late because this host thread woke
         * late are delivered (catch-up burst) so firmware time keeps up with wall time. */
        if (tick_pending && now - tick_pend_since > tick_period + tick_period / 2)
            ++st_ticks_lost;
        else
            ++tick_owed;
    }
    if (tick_owed && !tick_pending)
    {
        tick_pending = true;
        tick_pend_since = now;
        cpu_pend(SIM_EXC_SYSTICK);
    }
}

/* ====================================================================================== IWDG ======== */
static bool iwdg_running;
static uint64_t iwdg_deadline;

static uint64_t iwdg_timeout_ns(void)
{
    uint32_t pr = AREG(IWDG->PR) & 7U, rlr = AREG(IWDG->RLR) & 0xFFFU;
    if (pr > 6)
        pr = 6;
    return (uint64_t)((double)(rlr + 1U) * (double)(4U << pr) * 1e9 / (double)lsi_hz);
}

static void iwdg_write(uintptr_t a, uint32_t old, uint32_t v)
{
    uint64_t now = sim_now_ns();
    if (a == (uintptr_t)&IWDG->KR)
    {
        uint32_t key = v & 0xFFFFU;
        if (key == 0xCCCCU)
        {
            if (!iwdg_running)
            {
                iwdg_running = true;
                AREG(RCC->CSR) |= RCC_CSR_LSION | RCC_CSR_LSIRDY;
            }
            iwdg_deadline = now + iwdg_timeout_ns();
        }
        else if (key == 0xAAAAU)
        {
            iwdg_deadline = now + iwdg_timeout_ns();
            if (!iwdg_running)
                mcu_report("WARN iwdg reload before start");
        }
        AREG(IWDG->KR) = 0; /* write-only */
    }
    else if (a == (uintptr_t)&IWDG->SR)
        AREG(IWDG->SR) = old; /* read-only */
}

/* ======================================================================================= RCC ========= */
static void rcc_settle(void)
{
    uint32_t cr = AREG(RCC->CR);
    uint32_t rdy = 0;
    if (cr & RCC_CR_HSION)
        rdy |= RCC_CR_HSIRDY;
    if (cr & RCC_CR_HSEON)
        rdy |= RCC_CR_HSERDY;
    if (cr & RCC_CR_PLLON)
        rdy |= RCC_CR_PLLRDY;
    if (cr & RCC_CR_PLLI2SON)
        rdy |= RCC_CR_PLLI2SRDY;
    AREG(RCC->CR) = (cr & ~(RCC_CR_HSIRDY | RCC_CR_HSERDY | RCC_CR_PLLRDY | RCC_CR_PLLI2SRDY)) | rdy;
    uint32_t cfgr = AREG(RCC->CFGR);
    AREG(RCC->CFGR) = (cfgr & ~RCC_CFGR_SWS) | ((cfgr & RCC_CFGR_SW) << 2);
    uint32_t csr = AREG(RCC->CSR);
    if (csr & RCC_CSR_RMVF)
        csr &= ~(RCC_CSR_RMVF | 0xFE000000U);
    csr = (csr & ~RCC_CSR_LSIRDY) | ((csr & RCC_CSR_LSION) ? RCC_CSR_LSIRDY : 0U);
    AREG(RCC->CSR) = csr;
    uint32_t bdcr = AREG(RCC->BDCR);
    AREG(RCC->BDCR) = (bdcr & ~RCC_BDCR_LSERDY) | ((bdcr & RCC_BDCR_LSEON) ? RCC_BDCR_LSERDY : 0U);
}

/* ====================================================================================== GPIO ======== */
static GPIO_TypeDef *const ports[] = {GPIOA, GPIOB, GPIOC, GPIOD, GPIOE, GPIOF, GPIOG, GPIOH};

static void gpio_mirror(GPIO_TypeDef *g)
{
    uint32_t moder = AREG(g->MODER), out = 0;
    for (unsigned p = 0; p < 16; ++p)
        if (((moder >> (2 * p)) & 3U) == 1U)
            out |= 1U << p;
    AREG(g->IDR) = (AREG(g->IDR) & ~out) | (AREG(g->ODR) & out);
    if (g == GPIOB)
    {
        /* I2C1 lines (open drain, pull-ups): SDA PB9 reads low while a slave holds it; SCL PB6 high when released */
        uint32_t idr = AREG(g->IDR);
        if (!(out & (1U << 9)))
            idr |= 1U << 9;
        if (!(out & (1U << 6)))
            idr |= 1U << 6;
        if (dev_i2c_sda_stuck())
            idr &= ~(1U << 9);
        AREG(g->IDR) = idr;
    }
}

static void gpio_write(GPIO_TypeDef *g, uintptr_t a, uint32_t old, uint32_t v)
{
    uint32_t odr_before = AREG(g->ODR);
    if (a == (uintptr_t)&g->BSRR)
    {
        uint32_t odr = AREG(g->ODR);
        odr &= ~(v >> 16);
        odr |= v & 0xFFFFU; /* set wins over reset */
        AREG(g->ODR) = odr & 0xFFFFU;
        AREG(g->BSRR) = 0;
    }
    else if (a == (uintptr_t)&g->IDR)
        AREG(g->IDR) = old;
    else if (a == (uintptr_t)&g->ODR)
        odr_before = old;
    if (g == GPIOB && ((AREG(g->MODER) >> 12) & 3U) == 1U && !(odr_before & (1U << 6)) &&
        (AREG(g->ODR) & (1U << 6)))
        dev_i2c_scl_pulse(); /* rising SCL edge driven by software */
    gpio_mirror(g);
}

static bool pin_af(GPIO_TypeDef *g, unsigned pin, unsigned af)
{
    if (((AREG(g->MODER) >> (2 * pin)) & 3U) != 2U)
        return false;
    uint32_t afr = pin < 8 ? AREG(g->AFR[0]) : AREG(g->AFR[1]);
    return ((afr >> (4 * (pin % 8))) & 0xFU) == af;
}

/* ======================================================================================= RNG ======== */
static uint64_t rng_state;
static uint32_t rng_next(void)
{
    uint32_t v;
    do
    {
        rng_state ^= rng_state << 13;
        rng_state ^= rng_state >> 7;
        rng_state ^= rng_state << 17;
        v = (uint32_t)(rng_state >> 16);
    } while (!v || v == 0xa5a5a5a5U);
    return v;
}

static void rng_settle(void)
{
    if (AREG(RNG->CR) & RNG_CR_RNGEN)
    {
        AREG(RNG->SR) = RNG_SR_DRDY;
    }
    else
        AREG(RNG->SR) = 0;
}

/* ======================================================================================= TIM ========= */
static void tim_write(TIM_TypeDef *t, uintptr_t a, uint32_t old, uint32_t v)
{
    if (a == (uintptr_t)&t->SR)
        AREG(t->SR) = old & v; /* every flag is rc_w0 */
    else if (a == (uintptr_t)&t->EGR)
    {
        uint32_t sr = AREG(t->SR);
        if ((v & TIM_EGR_UG) && !(AREG(t->CR1) & TIM_CR1_URS))
            sr |= TIM_SR_UIF;
        if (v & TIM_EGR_UG)
        {
            uint32_t smcr = AREG(t->SMCR) & TIM_SMCR_SMS;
            if (smcr == 0) /* encoder modes keep their position */
                AREG(t->CNT) = 0;
        }
        sr |= (v & (TIM_EGR_CC1G | TIM_EGR_CC2G | TIM_EGR_CC3G | TIM_EGR_CC4G));
        AREG(t->SR) = sr;
        AREG(t->EGR) = 0;
    }
}

/* ================================================================================ DMA1 + USART2 ===== */
#define FRAME_LINE_NS 86806ULL /* 10 bits at the PC's 115200 baud */
enum
{
    REC_FE = 1,
    REC_NE = 2,
    REC_BREAK = 4
};
typedef struct
{
    uint8_t flags, byte;
    uint64_t t;
} RxRec;
#define RXQ 65536U
static RxRec rxq[RXQ];
static unsigned rx_head, rx_tail;
static uint64_t rx_line_free, rx_last_end;
static bool idle_armed;
static uint8_t txout[RXQ];
static unsigned txo_head, txo_tail;

typedef struct
{
    DMA_Stream_TypeDef *r;
    unsigned off; /* flag bit offset in HISR */
    bool active;
    uint32_t ndtr_init, pos;
    bool line;
} Stream;
static Stream s5 = {DMA1_Stream5, 6, false, 0, 0, false}, s6 = {DMA1_Stream6, 16, false, 0, 0, false};
static bool usart_line;
static uint32_t sr_read_flags;
static bool sr_read_armed;

/* TX path */
static bool tx_dr_full, tx_shift;
static uint8_t tx_dr, tx_byte;
static uint64_t tx_dr_t, tx_shift_end, tx_line_free;

#define F_FE 0x01U
#define F_DME 0x04U
#define F_TE 0x08U
#define F_HT 0x10U
#define F_TC 0x20U

static uint32_t sflags(Stream *s)
{
    return (AREG(DMA1->HISR) >> s->off) & 0x3DU;
}
static void sflag_set(Stream *s, uint32_t f)
{
    AREG(DMA1->HISR) |= f << s->off;
}

static bool stream_cond(Stream *s)
{
    uint32_t f = sflags(s), cr = AREG(s->r->CR), fcr = AREG(s->r->FCR);
    return ((f & F_TC) && (cr & DMA_SxCR_TCIE)) || ((f & F_HT) && (cr & DMA_SxCR_HTIE)) ||
           ((f & F_TE) && (cr & DMA_SxCR_TEIE)) || ((f & F_DME) && (cr & DMA_SxCR_DMEIE)) ||
           ((f & F_FE) && (fcr & DMA_SxFCR_FEIE));
}

static bool usart_cond(void)
{
    uint32_t sr = AREG(USART2->SR), c1 = AREG(USART2->CR1), c3 = AREG(USART2->CR3);
    return ((sr & USART_SR_IDLE) && (c1 & USART_CR1_IDLEIE)) || ((sr & USART_SR_RXNE) && (c1 & USART_CR1_RXNEIE)) ||
           ((sr & USART_SR_ORE) && (c1 & USART_CR1_RXNEIE)) ||
           ((sr & (USART_SR_FE | USART_SR_NE | USART_SR_ORE)) && (c3 & USART_CR3_EIE) && (c3 & USART_CR3_DMAR)) ||
           ((sr & USART_SR_PE) && (c1 & USART_CR1_PEIE)) || ((sr & USART_SR_TC) && (c1 & USART_CR1_TCIE)) ||
           ((sr & USART_SR_TXE) && (c1 & USART_CR1_TXEIE));
}

/* Interrupt request lines are level signals: pend on a rising edge, or again after the ISR if still high. */
static void eval_lines(int after_exc)
{
    bool c = usart_cond();
    if (c && (!usart_line || after_exc == SIM_EXC_IRQ0 + USART2_IRQn))
        cpu_pend(SIM_EXC_IRQ0 + USART2_IRQn);
    usart_line = c;
    c = stream_cond(&s5);
    if (c && (!s5.line || after_exc == SIM_EXC_IRQ0 + DMA1_Stream5_IRQn))
        cpu_pend(SIM_EXC_IRQ0 + DMA1_Stream5_IRQn);
    s5.line = c;
    c = stream_cond(&s6);
    if (c && (!s6.line || after_exc == SIM_EXC_IRQ0 + DMA1_Stream6_IRQn))
        cpu_pend(SIM_EXC_IRQ0 + DMA1_Stream6_IRQn);
    s6.line = c;
}

/* USART2 request mapping: DMA1 channel 4, stream 5 = RX (P->M), stream 6 = TX (M->P), bytes, PAR = &DR */
static bool stream_ok(Stream *s, bool rx)
{
    uint32_t cr = AREG(s->r->CR);
    if (((cr & DMA_SxCR_CHSEL) >> DMA_SxCR_CHSEL_Pos) != 4U)
        return false;
    if (((cr & DMA_SxCR_DIR) >> DMA_SxCR_DIR_Pos) != (rx ? 0U : 1U))
        return false;
    if ((cr & (DMA_SxCR_PSIZE | DMA_SxCR_MSIZE | DMA_SxCR_PINC | DMA_SxCR_DBM)) || !(cr & DMA_SxCR_MINC))
        return false;
    return AREG(s->r->PAR) == (uint32_t)(uintptr_t)&USART2->DR;
}

static uint8_t *dma_mem(Stream *s)
{
    uintptr_t a = (uintptr_t)AREG(s->r->M0AR) + s->pos;
    if (a < SRAM_LO || a >= SRAM_HI)
    {
        /* AHB bus error: TEIF, stream disabled by hardware */
        ++st_dma_te;
        sflag_set(s, F_TE);
        AREG(s->r->CR) &= ~DMA_SxCR_EN;
        s->active = false;
        mcu_report("WARN dma stream%u bus error at 0x%08lx", s == &s5 ? 5U : 6U, (unsigned long)a);
        return NULL;
    }
    return (uint8_t *)a;
}

static void dma_count(Stream *s)
{
    uint32_t ndtr = AREG(s->r->NDTR) - 1U;
    ++s->pos;
    AREG(s->r->NDTR) = ndtr;
    if (s->ndtr_init >= 2 && ndtr == s->ndtr_init / 2U)
        sflag_set(s, F_HT);
    if (ndtr == 0)
    {
        sflag_set(s, F_TC);
        if (AREG(s->r->CR) & DMA_SxCR_CIRC)
        {
            AREG(s->r->NDTR) = s->ndtr_init;
            s->pos = 0;
        }
        else
        {
            AREG(s->r->CR) &= ~DMA_SxCR_EN;
            s->active = false;
        }
    }
}

static bool usart_pins(void)
{
    return pin_af(GPIOA, 2, 7) && pin_af(GPIOA, 3, 7) && (AREG(RCC->APB1ENR) & RCC_APB1ENR_USART2EN);
}

static double usart_baud(void)
{
    uint32_t brr = AREG(USART2->BRR);
    double div = (double)(brr >> 4) + (double)(brr & 0xFU) / 16.0;
    if (AREG(USART2->CR1) & USART_CR1_OVER8)
        div = (double)(brr >> 4) + (double)(brr & 7U) / 8.0;
    if (div <= 0)
        return 0;
    return (double)mcu_pclk1() / ((AREG(USART2->CR1) & USART_CR1_OVER8 ? 8.0 : 16.0) * div);
}

static void usart_receive(uint8_t byte, uint8_t flags)
{
    uint32_t c1 = AREG(USART2->CR1), c3 = AREG(USART2->CR3);
    if (!(c1 & USART_CR1_UE) || !(c1 & USART_CR1_RE) || !usart_pins())
    {
        ++st_rx_lost;
        return;
    }
    double baud = usart_baud();
    if (baud <= 0 || fabs(baud / 115200.0 - 1.0) > 0.03)
    {
        flags |= REC_FE; /* receiver samples the wrong bits */
        byte = (uint8_t)(byte ^ 0x5A);
    }
    uint32_t sr = AREG(USART2->SR);
    if (flags & (REC_FE | REC_BREAK))
    {
        sr |= USART_SR_FE;
        ++st_rx_fe;
    }
    if (flags & REC_NE)
        sr |= USART_SR_NE;
    if ((c3 & USART_CR3_DMAR) && s5.active && stream_ok(&s5, true))
    {
        AREG(USART2->DR) = byte;
        uint8_t *m = dma_mem(&s5);
        if (m)
        {
            *m = byte;
            dma_count(&s5);
        }
    }
    else if (sr & USART_SR_RXNE)
    {
        sr |= USART_SR_ORE; /* the new byte is lost, DR keeps the unread one */
        ++st_rx_ore;
    }
    else
    {
        AREG(USART2->DR) = byte;
        sr |= USART_SR_RXNE;
    }
    AREG(USART2->SR) = sr;
    ++st_rx_bytes;
}

static void emit(uint8_t b)
{
    if (txo_head - txo_tail < RXQ)
        txout[txo_head++ % RXQ] = b;
    ++st_tx_bytes;
}

static void usart_poll(uint64_t now)
{
    uint32_t c1 = AREG(USART2->CR1);
    /* ---- receiver: bytes complete one frame after the line is free and the byte was sent ---- */
    while (rx_tail != rx_head)
    {
        RxRec *r = &rxq[rx_tail % RXQ];
        uint64_t start = r->t > rx_line_free ? r->t : rx_line_free;
        if (idle_armed && start >= rx_last_end + FRAME_LINE_NS && rx_last_end + FRAME_LINE_NS <= now)
        {
            if ((c1 & USART_CR1_UE) && (c1 & USART_CR1_RE))
            {
                AREG(USART2->SR) |= USART_SR_IDLE;
                ++st_idle;
            }
            idle_armed = false;
            eval_lines(-1);
        }
        uint64_t end = start + FRAME_LINE_NS;
        if (end > now)
            break;
        rx_line_free = rx_last_end = end;
        idle_armed = true;
        ++rx_tail;
        usart_receive(r->byte, r->flags);
        eval_lines(-1);
    }
    if (idle_armed && rx_tail == rx_head && now >= rx_last_end + FRAME_LINE_NS)
    {
        if ((c1 & USART_CR1_UE) && (c1 & USART_CR1_RE))
        {
            AREG(USART2->SR) |= USART_SR_IDLE;
            ++st_idle;
        }
        idle_armed = false;
    }
    /* ---- transmitter: DMA keeps DR full, the shift register sends one frame per 10 bit times ---- */
    double baud = usart_baud();
    uint64_t frame = baud > 0 ? (uint64_t)(10e9 / baud) : 0;
    bool on = (c1 & USART_CR1_UE) && (c1 & USART_CR1_TE) && frame && usart_pins();
    for (int guard = 0; guard < 4096 && on; ++guard)
    {
        if (!tx_dr_full && (AREG(USART2->CR3) & USART_CR3_DMAT) && s6.active && stream_ok(&s6, false))
        {
            uint8_t *m = dma_mem(&s6);
            if (!m)
                continue;
            tx_dr = *m;
            tx_dr_full = true;
            tx_dr_t = tx_shift ? tx_shift_end - frame : now;
            if (tx_dr_t > now)
                tx_dr_t = now;
            AREG(USART2->SR) &= ~(USART_SR_TXE | USART_SR_TC);
            dma_count(&s6);
            eval_lines(-1);
            continue;
        }
        if (!tx_shift && tx_dr_full)
        {
            uint64_t start = tx_dr_t > tx_line_free ? tx_dr_t : tx_line_free;
            tx_shift = true;
            tx_byte = tx_dr;
            tx_dr_full = false;
            tx_shift_end = start + frame;
            AREG(USART2->SR) |= USART_SR_TXE;
            eval_lines(-1);
            continue;
        }
        if (tx_shift && now >= tx_shift_end)
        {
            emit(tx_byte);
            tx_line_free = tx_shift_end;
            tx_shift = false;
            if (!tx_dr_full && !((AREG(USART2->CR3) & USART_CR3_DMAT) && s6.active))
                AREG(USART2->SR) |= USART_SR_TC;
            eval_lines(-1);
            continue;
        }
        break;
    }
}

/* DMA register writes (firmware view) */
static void dma_write(uintptr_t a, uint32_t old, uint32_t v)
{
    uintptr_t off = a - DMA1_BASE;
    if (off == 0x00 || off == 0x04)
    {
        *(volatile uint32_t *)mcu_alias(a) = old; /* LISR/HISR read-only */
        return;
    }
    if (off == 0x08 || off == 0x0C)
    {
        volatile uint32_t *isr = (volatile uint32_t *)mcu_alias(DMA1_BASE + off - 8U);
        *isr &= ~v;
        *(volatile uint32_t *)mcu_alias(a) = 0;
        eval_lines(-1);
        return;
    }
    if (off < 0x10 || off >= 0x10 + 8 * 0x18)
        return;
    unsigned n = (unsigned)((off - 0x10) / 0x18), reg = (unsigned)((off - 0x10) % 0x18);
    Stream *s = n == 5 ? &s5 : n == 6 ? &s6 : NULL;
    uint32_t cr_now = *(volatile uint32_t *)mcu_alias(DMA1_BASE + 0x10 + 0x18 * n);
    bool was_en = ((reg == 0) ? old : cr_now) & DMA_SxCR_EN;
    if (reg == 0)
    {
        uint32_t cr = v;
        if (old & DMA_SxCR_EN) /* configuration is read-only while enabled */
        {
            const uint32_t w = DMA_SxCR_EN | DMA_SxCR_TCIE | DMA_SxCR_HTIE | DMA_SxCR_TEIE | DMA_SxCR_DMEIE;
            cr = (old & ~w) | (v & w);
        }
        *(volatile uint32_t *)mcu_alias(a) = cr;
        if (s)
        {
            bool en = cr & DMA_SxCR_EN;
            if (en && !(old & DMA_SxCR_EN))
            {
                if (sflags(s))
                    ++st_flags_at_enable;
                s->active = true;
                s->ndtr_init = AREG(s->r->NDTR) & 0xFFFFU;
                s->pos = 0;
                if (!s->ndtr_init)
                {
                    sflag_set(s, F_TC);
                    AREG(s->r->CR) &= ~DMA_SxCR_EN;
                    s->active = false;
                }
            }
            else if (!en && (old & DMA_SxCR_EN))
            {
                /* software disable: the stream stops and TCIF is set (RM0090 10.3.17) */
                if (s->active)
                    sflag_set(s, F_TC);
                s->active = false;
            }
        }
    }
    else if (was_en && (reg == 4 || reg == 8 || reg == 0x0C || reg == 0x10 || reg == 0x14))
        *(volatile uint32_t *)mcu_alias(a) = old; /* read-only while EN = 1 */
    eval_lines(-1);
}

static void usart_access(uintptr_t a, bool write, uint32_t old, uint32_t v)
{
    if (a == (uintptr_t)&USART2->SR)
    {
        if (write)
        {
            const uint32_t w0 = USART_SR_CTS | USART_SR_LBD | USART_SR_TC | USART_SR_RXNE;
            AREG(USART2->SR) = (old & ~w0) | (old & v & w0);
        }
        else
        {
            sr_read_flags = old & (USART_SR_PE | USART_SR_FE | USART_SR_NE | USART_SR_ORE | USART_SR_IDLE);
            sr_read_armed = true;
        }
    }
    else if (a == (uintptr_t)&USART2->DR)
    {
        if (write)
        {
            AREG(USART2->DR) = old; /* RDR is not the TDR */
            if (!tx_dr_full)
            {
                tx_dr = (uint8_t)v;
                tx_dr_full = true;
                tx_dr_t = sim_now_ns();
                AREG(USART2->SR) &= ~(USART_SR_TXE | USART_SR_TC);
            }
        }
        else
        {
            uint32_t clr = USART_SR_RXNE;
            if (sr_read_armed)
                clr |= sr_read_flags;
            sr_read_armed = false;
            AREG(USART2->SR) &= ~clr;
        }
    }
    eval_lines(-1);
}

/* ================================================================================= SCB ============== */
static void scs_write(uintptr_t a, uint32_t old, uint32_t v)
{
    if (a >= 0xE000E100UL && a < 0xE000E300UL)
    {
        nvic_write(a, old, v);
        return;
    }
    if (a == (uintptr_t)&SysTick->CTRL || a == (uintptr_t)&SysTick->LOAD || a == (uintptr_t)&SysTick->VAL)
    {
        if (a == (uintptr_t)&SysTick->VAL)
            AREG(SysTick->VAL) = 0;
        if (a == (uintptr_t)&SysTick->CTRL)
            AREG(SysTick->CTRL) = (v & 7U) | (old & SysTick_CTRL_COUNTFLAG_Msk);
        if (a != (uintptr_t)&SysTick->LOAD || !tick_period)
            systick_reconfigure(sim_now_ns());
        return;
    }
    if (a == (uintptr_t)&SCB->ICSR)
    {
        AREG(SCB->ICSR) = old;
        if (v & SCB_ICSR_PENDSVSET_Msk)
            cpu_pend(SIM_EXC_PENDSV);
        if (v & SCB_ICSR_PENDSTSET_Msk)
            cpu_pend(SIM_EXC_SYSTICK);
        return;
    }
    if (a == (uintptr_t)&SCB->AIRCR)
    {
        if ((v >> 16) == 0x05FAU)
        {
            if (v & SCB_AIRCR_SYSRESETREQ_Msk)
                sim_fatal(4, "software reset (SCB->AIRCR SYSRESETREQ)");
            AREG(SCB->AIRCR) = 0xFA050000U | (v & SCB_AIRCR_PRIGROUP_Msk);
        }
        else
            AREG(SCB->AIRCR) = old;
        return;
    }
    if (a == (uintptr_t)&SCB->CPUID)
        AREG(SCB->CPUID) = old;
}

/* ========================================================================= trap: page table ========= */
typedef struct
{
    uintptr_t page;
} Trap;
static const uintptr_t trapped[] = {
    0x40000000UL, /* TIM2..TIM5 (TIM3 encoder) */
    0x40003000UL, /* IWDG */
    0x40004000UL, /* USART2 */
    0x40005000UL, /* I2C1..I2C3 (BUSY flag, SWRST) */
    0x40010000UL, /* TIM1 */
    0x40020000UL, /* GPIOA..GPIOD */
    0x40021000UL, /* GPIOE..GPIOH */
    0x40023000UL, /* RCC, FLASH */
    0x40026000UL, /* DMA1 */
    0x50060000UL, /* RNG */
    0xE000E000UL, /* NVIC, SysTick, SCB */
};

#define BB_BASE 0x42000000UL /* peripheral bit-band alias of 0x40000000..0x400FFFFF */
#define BB_SIZE 0x02000000UL
static bool is_bitband(uintptr_t a)
{
    return a >= BB_BASE && a < BB_BASE + BB_SIZE;
}
static uintptr_t bb_word(uintptr_t a)
{
    return (PER_BASE + (a - BB_BASE) / 32U) & ~3UL;
}
static uint32_t bb_mask(uintptr_t a)
{
    return 1U << (((a - BB_BASE) / 4U) % 32U);
}

static bool is_trapped(uintptr_t a)
{
    if (is_bitband(a))
        return true;
    uintptr_t p = a & ~0xFFFUL;
    for (size_t i = 0; i < sizeof trapped / sizeof trapped[0]; ++i)
        if (trapped[i] == p)
            return true;
    return false;
}

static void protect(uintptr_t page, bool open)
{
    if (mprotect((void *)page, 0x1000, open ? PROT_READ | PROT_WRITE : PROT_NONE) != 0)
        sim_fatal(11, "mprotect 0x%lx: %s", (unsigned long)page, strerror(errno));
}

static void word_access(uintptr_t a, bool write, uint32_t old, uint32_t v)
{
    if (a >= (uintptr_t)DMA1 && a < (uintptr_t)DMA1 + 0x400)
    {
        if (write)
            dma_write(a, old, v);
        return;
    }
    if (a >= (uintptr_t)USART2 && a < (uintptr_t)USART2 + 0x400)
    {
        usart_access(a, write, old, v);
        return;
    }
    if (a >= (uintptr_t)I2C1 && a < (uintptr_t)I2C1 + 0x400)
    {
        if (a == (uintptr_t)&I2C1->SR2 && write)
            AREG(I2C1->SR2) = old; /* read-only */
        if (a == (uintptr_t)&I2C1->CR1 && write && (v & I2C_CR1_SWRST))
            sim_i2c_swrst();
        return;
    }
    if (!write)
        return;
    if (a >= (uintptr_t)IWDG && a < (uintptr_t)IWDG + 0x400)
        iwdg_write(a, old, v);
    else if (a >= (uintptr_t)RCC && a < (uintptr_t)RCC + 0x400)
        rcc_settle();
    else if (a >= (uintptr_t)RNG && a < (uintptr_t)RNG + 0x400)
    {
        if (a == (uintptr_t)&RNG->SR || a == (uintptr_t)&RNG->DR)
            *(volatile uint32_t *)mcu_alias(a) = old;
        rng_settle();
    }
    else if (a >= (uintptr_t)TIM1 && a < (uintptr_t)TIM1 + 0x400)
        tim_write(TIM1, a, old, v);
    else if (a >= (uintptr_t)TIM3 && a < (uintptr_t)TIM3 + 0x400)
        tim_write(TIM3, a, old, v);
    else if (a >= (uintptr_t)TIM2 && a < (uintptr_t)TIM2 + 0x1000)
    {
        TIM_TypeDef *t = (TIM_TypeDef *)(a & ~0x3FFUL);
        tim_write(t, a, old, v);
    }
    else if (a >= GPIOA_BASE && a < GPIOA_BASE + 0x2000)
        gpio_write(ports[(a - GPIOA_BASE) / 0x400], a, old, v);
    else if (a >= 0xE000E000UL && a < 0xE000F000UL)
        scs_write(a, old, v);
}

/* ---- the fault / single-step pair ---- */
typedef struct
{
    bool armed;
    uintptr_t addr, page;
    bool write;
    uint32_t old[2];
    bool usr1_was_blocked;
} TrapState;
static __thread TrapState ts;
static __thread int trap_depth;

void HardFault_Handler(void);

static void on_segv(int sig, siginfo_t *si, void *ctx)
{
    (void)sig;
    ucontext_t *uc = ctx;
    uintptr_t a = (uintptr_t)si->si_addr;
    if (!is_trapped(a) || ts.armed)
    {
        static __thread int nested;
        fprintf(stderr, "\n[FWSIM] memory fault at %p (rip=0x%llx) -> HardFault\n", si->si_addr,
                (unsigned long long)uc->uc_mcontext.gregs[REG_RIP]);
        fflush(stderr);
        if (nested++)
            sim_fatal(12, "fault inside fault handler");
        AREG(SCB->CFSR) |= SCB_CFSR_PRECISERR_Msk | SCB_CFSR_BFARVALID_Msk;
        AREG(SCB->BFAR) = (uint32_t)a;
        AREG(SCB->HFSR) |= SCB_HFSR_FORCED_Msk;
        HardFault_Handler(); /* AppFault: logs, motor EN off, spins until the IWDG resets the MCU */
        sim_fatal(12, "HardFault_Handler returned");
    }
    ++st_traps;
    ts.armed = true;
    ts.addr = a & ~3UL;
    ts.page = a & ~0xFFFUL;
    ts.write = (uc->uc_mcontext.gregs[REG_ERR] & 2) != 0;
    ts.old[0] = *(volatile uint32_t *)mcu_alias(ts.addr);
    ts.old[1] = (ts.addr & 0xFFF) != 0xFFC ? *(volatile uint32_t *)mcu_alias(ts.addr + 4) : 0;
    if (is_bitband(a))
    {
        /* the alias word reads as the target bit */
        mcu_lock();
        *(volatile uint32_t *)mcu_alias(ts.addr) =
            (*(volatile uint32_t *)mcu_alias(bb_word(a)) & bb_mask(a)) ? 1U : 0U;
        ts.old[0] = *(volatile uint32_t *)mcu_alias(ts.addr);
        mcu_unlock();
    }
    if (!ts.write && (a & ~3UL) == (uintptr_t)&I2C1->SR2)
    {
        mcu_lock();
        AREG(I2C1->SR2) = (AREG(I2C1->SR2) & ~I2C_SR2_BUSY) | (sim_i2c_busy() ? I2C_SR2_BUSY : 0U);
        ts.old[0] = AREG(I2C1->SR2);
        mcu_unlock();
    }
    if (!ts.write && a >= (uintptr_t)&RNG->DR && a < (uintptr_t)&RNG->DR + 4)
    {
        mcu_lock();
        if (AREG(RNG->CR) & RNG_CR_RNGEN)
            AREG(RNG->DR) = rng_next();
        mcu_unlock();
    }
    ts.usr1_was_blocked = sigismember(&uc->uc_sigmask, SIGUSR1);
    sigaddset(&uc->uc_sigmask, SIGUSR1); /* no interrupt between the stepped instruction and its effects */
    protect(ts.page, true);
    uc->uc_mcontext.gregs[REG_EFL] |= 0x100; /* TF */
}

static void on_trap(int sig, siginfo_t *si, void *ctx)
{
    (void)sig;
    (void)si;
    ucontext_t *uc = ctx;
    if (!ts.armed)
        sim_fatal(13, "unexpected SIGTRAP at rip=0x%llx", (unsigned long long)uc->uc_mcontext.gregs[REG_RIP]);
    uc->uc_mcontext.gregs[REG_EFL] &= ~0x100LL;
    protect(ts.page, false);
    ts.armed = false;
    ++trap_depth;
    mcu_lock();
    uint32_t now0 = *(volatile uint32_t *)mcu_alias(ts.addr);
    if (is_bitband(ts.addr))
    {
        if (ts.write)
        {
            uintptr_t w = bb_word(ts.addr);
            uint32_t m = bb_mask(ts.addr), o = *(volatile uint32_t *)mcu_alias(w);
            uint32_t n = (now0 & 1U) ? (o | m) : (o & ~m);
            *(volatile uint32_t *)mcu_alias(w) = n;
            word_access(w, true, o, n);
        }
        *(volatile uint32_t *)mcu_alias(ts.addr) = 0;
    }
    else
        word_access(ts.addr, ts.write, ts.old[0], now0);
    if (ts.write && !is_bitband(ts.addr) && (ts.addr & 0xFFF) != 0xFFC)
    {
        uint32_t now1 = *(volatile uint32_t *)mcu_alias(ts.addr + 4);
        if (now1 != ts.old[1])
            word_access(ts.addr + 4, true, ts.old[1], now1);
    }
    mcu_unlock();
    --trap_depth;
    if (!ts.usr1_was_blocked)
        sigdelset(&uc->uc_sigmask, SIGUSR1);
    /* an interrupt made pending by this access is taken right after the instruction */
    pthread_kill(pthread_self(), SIGUSR1);
}

bool mcu_in_trap(void)
{
    return trap_depth != 0;
}

/* ============================================================================ after an ISR ============ */
void mcu_after_isr(int exc)
{
    mcu_lock();
    if (exc == SIM_EXC_SYSTICK)
    {
        ++st_ticks;
        if (tick_owed)
            --tick_owed;
        tick_pending = false;
        if (tick_owed)
        {
            tick_pending = true;
            tick_pend_since = sim_now_ns();
            cpu_pend(SIM_EXC_SYSTICK);
        }
    }
    eval_lines(exc);
    mcu_unlock();
}

/* ================================================================================ board wiring ======= */
static int32_t last_duty = 0x7fffffff;
static bool last_en, last_brake;
static uint64_t report_ms;

static void motor_poll(uint64_t now)
{
    uint32_t arr = AREG(TIM1->ARR), cr1 = AREG(TIM1->CR1), bdtr = AREG(TIM1->BDTR), ccer = AREG(TIM1->CCER);
    uint32_t ccmr1 = AREG(TIM1->CCMR1);
    bool run = (cr1 & TIM_CR1_CEN) && (bdtr & TIM_BDTR_MOE) && (AREG(RCC->APB2ENR) & RCC_APB2ENR_TIM1EN);
    double r = 0, l = 0;
    if (run && arr)
    {
        if ((ccer & TIM_CCER_CC1E) && ((ccmr1 >> 4) & 7U) == 6U && pin_af(GPIOE, 9, 1))
            r = fmin((double)AREG(TIM1->CCR1), arr + 1.0) / (arr + 1.0);
        if ((ccer & TIM_CCER_CC2E) && ((ccmr1 >> 12) & 7U) == 6U && pin_af(GPIOE, 11, 1))
            l = fmin((double)AREG(TIM1->CCR2), arr + 1.0) / (arr + 1.0);
    }
    uint32_t odr = AREG(GPIOB->ODR), moder = AREG(GPIOB->MODER);
    bool en_r = (odr & 1U) && ((moder & 3U) == 1U), en_l = (odr & 2U) && (((moder >> 2) & 3U) == 1U);
    bool en = en_r && en_l;
    bool brake = en && r > 0 && l > 0;
    int32_t duty = en ? (int32_t)lround((r - l) * 10000.0) : 0;
    dev_motor(duty, en, brake, now);
    uint64_t ms = (now - boot_ns) / 1000000ULL;
    if (duty != last_duty || en != last_en || brake != last_brake || ms - report_ms >= 100)
    {
        mcu_report("M %ld %u %u %llu", (long)duty, (unsigned)en, (unsigned)brake, (unsigned long long)ms);
        last_duty = duty;
        last_en = en;
        last_brake = brake;
        report_ms = ms;
    }
}

static double enc_acc;
static void encoder_poll(uint64_t now)
{
    enc_acc += dev_encoder_delta(now);
    long whole = (long)enc_acc;
    if (!whole)
        return;
    enc_acc -= (double)whole;
    uint32_t cr1 = AREG(TIM3->CR1), smcr = AREG(TIM3->SMCR) & TIM_SMCR_SMS;
    if (!(cr1 & TIM_CR1_CEN) || smcr < 1 || smcr > 3 || !(AREG(RCC->APB1ENR) & RCC_APB1ENR_TIM3EN))
        return;
    uint32_t top = (AREG(TIM3->ARR) & 0xFFFFU) + 1U;
    uint32_t cnt = AREG(TIM3->CNT) & 0xFFFFU;
    long next = ((long)cnt + whole) % (long)top;
    if (next < 0)
        next += top;
    AREG(TIM3->CNT) = (uint32_t)next;
    if (whole < 0)
        AREG(TIM3->CR1) |= TIM_CR1_DIR;
    else
        AREG(TIM3->CR1) &= ~TIM_CR1_DIR;
}

/* ===================================================================================== threads ======= */
static void uart_io(uint64_t now)
{
    uint8_t buf[4096];
    static uint8_t carry;
    static bool have_carry;
    for (;;)
    {
        ssize_t n = read(uart_fd, buf, sizeof buf);
        if (n <= 0)
        {
            if (n == 0)
                sim_fatal(0, "uart socket closed");
            break;
        }
        mcu_lock();
        ssize_t i = 0;
        if (have_carry)
        {
            if (rx_head - rx_tail < RXQ)
                rxq[rx_head++ % RXQ] = (RxRec){carry, buf[0], now};
            have_carry = false;
            i = 1;
        }
        for (; i + 1 < n; i += 2)
            if (rx_head - rx_tail < RXQ)
                rxq[rx_head++ % RXQ] = (RxRec){buf[i], buf[i + 1], now};
        if (i < n)
        {
            carry = buf[i];
            have_carry = true;
        }
        mcu_unlock();
    }
    mcu_lock();
    while (txo_tail != txo_head)
    {
        unsigned n = txo_head - txo_tail, at = txo_tail % RXQ;
        if (n > RXQ - at)
            n = RXQ - at;
        ssize_t w = write(uart_fd, txout + at, n);
        if (w <= 0)
            break;
        txo_tail += (unsigned)w;
    }
    mcu_unlock();
}

static void print_stats(void)
{
    fprintf(stderr,
            "[FWSIM] stats t=%.1fs ticks=%llu lost=%llu switches=%llu traps=%llu rx=%llu lost=%llu ore=%llu "
            "fe=%llu idle=%llu tx=%llu dma_te=%llu flags_at_en=%llu isr_usart=%llu isr_s5=%llu isr_s6=%llu\n",
            (double)(sim_now_ns() - boot_ns) / 1e9, (unsigned long long)st_ticks,
            (unsigned long long)st_ticks_lost, (unsigned long long)cpu_stat_switches,
            (unsigned long long)st_traps, (unsigned long long)st_rx_bytes, (unsigned long long)st_rx_lost,
            (unsigned long long)st_rx_ore, (unsigned long long)st_rx_fe, (unsigned long long)st_idle,
            (unsigned long long)st_tx_bytes, (unsigned long long)st_dma_te,
            (unsigned long long)st_flags_at_enable,
            (unsigned long long)cpu_stat_isr[SIM_EXC_IRQ0 + USART2_IRQn],
            (unsigned long long)cpu_stat_isr[SIM_EXC_IRQ0 + DMA1_Stream5_IRQn],
            (unsigned long long)cpu_stat_isr[SIM_EXC_IRQ0 + DMA1_Stream6_IRQn]);
}

static void *poller(void *arg)
{
    (void)arg;
    uint64_t last_stats = sim_now_ns();
    for (;;)
    {
        struct timespec d = {0, 20000};
        nanosleep(&d, NULL);
        uint64_t now = sim_now_ns();
        uart_io(now);
        mcu_lock();
        systick_poll(now);
        if (iwdg_running && now >= iwdg_deadline)
        {
            print_stats();
            sim_fatal(3, "IWDG reset (watchdog not refreshed for %.2f s)", (double)iwdg_timeout_ns() / 1e9);
        }
        usart_poll(now);
        eval_lines(-1);
        motor_poll(now);
        encoder_poll(now);
        mcu_unlock();
        dev_tick(now);
        if (now - last_stats >= 10000000000ULL)
        {
            last_stats = now;
            print_stats();
        }
    }
    return NULL;
}

static void *control(void *arg)
{
    (void)arg;
    char buf[8192];
    size_t have = 0;
    for (;;)
    {
        ssize_t n = read(ctl_fd, buf + have, sizeof buf - 1 - have);
        if (n <= 0)
            sim_fatal(0, "control socket closed");
        have += (size_t)n;
        char *start = buf, *nl;
        while ((nl = memchr(start, '\n', have - (size_t)(start - buf))))
        {
            *nl = 0;
            if (!strcmp(start, "stats"))
                print_stats();
            else if (!strcmp(start, "where"))
            {
                void cpu_debug_dump(void);
                cpu_debug_dump();
            }
            else if (!strncmp(start, "reset", 5))
                sim_fatal(8, "external reset (NRST)");
            else if (!strncmp(start, "clr ", 4) || !strncmp(start, "set ", 4) || !strncmp(start, "peek ", 5))
            {
                /* hardware upset of a register (e.g. "clr 0x40010044 0x8000": TIM1 MOE lost) */
                char *e;
                uintptr_t a = (uintptr_t)strtoul(start + 4 + (start[0] == 'p'), &e, 0);
                uint32_t m = (uint32_t)strtoul(e, NULL, 0);
                if (a < PER_BASE || a >= PER_BASE + 0x00100000UL || (a & 3U))
                    mcu_report("ERR bad address %s", start);
                else
                {
                    mcu_lock();
                    volatile uint32_t *r = (volatile uint32_t *)mcu_alias(a);
                    if (start[0] == 'c')
                        *r &= ~m;
                    else if (start[0] == 's')
                        *r |= m;
                    mcu_report("PEEK 0x%08lx 0x%08x", (unsigned long)a, *r);
                    mcu_unlock();
                }
            }
            else if (!strncmp(start, "lsi ", 4))
                lsi_hz = (uint32_t)strtoul(start + 4, NULL, 10);
            else if (!dev_control(start))
                mcu_report("ERR unknown command: %s", start);
            start = nl + 1;
        }
        have -= (size_t)(start - buf);
        memmove(buf, start, have);
        if (have >= sizeof buf - 1)
            have = 0;
    }
    return NULL;
}

/* ===================================================================================== reset ========= */
static void reset_values(const char *reason)
{
    AREG(RCC->CR) = 0x00000083U;
    AREG(RCC->PLLCFGR) = 0x24003010U;
    AREG(RCC->CFGR) = 0;
    AREG(RCC->AHB1ENR) = 0x00100000U;
    uint32_t csr = 0x0C000000U | RCC_CSR_BORRSTF; /* POR/BOR + PIN */
    if (!strcmp(reason, "iwdg"))
        csr = RCC_CSR_IWDGRSTF | RCC_CSR_PINRSTF;
    else if (!strcmp(reason, "pin"))
        csr = RCC_CSR_PINRSTF;
    else if (!strcmp(reason, "sw"))
        csr = RCC_CSR_SFTRSTF | RCC_CSR_PINRSTF;
    AREG(RCC->CSR) = csr;
    AREG(GPIOA->MODER) = 0xA8000000U;
    AREG(GPIOA->PUPDR) = 0x64000000U;
    AREG(GPIOA->OSPEEDR) = 0x0C000000U;
    AREG(GPIOB->MODER) = 0x00000280U;
    AREG(GPIOB->PUPDR) = 0x00000100U;
    AREG(GPIOB->OSPEEDR) = 0x000000C0U;
    AREG(USART2->SR) = USART_SR_TXE | USART_SR_TC;
    AREG(IWDG->RLR) = 0xFFFU;
    AREG(PWR->CR) = 0x4000U;
    AREG(SCB->CPUID) = 0x410FC241U;
    AREG(SCB->AIRCR) = 0xFA050000U;
    AREG(SysTick->CALIB) = 0x40002903U;
    *(volatile uint32_t *)mcu_alias(0xE0042000UL) = 0x10076413U; /* DBGMCU IDCODE: STM32F40x rev 1 */
    /* bench board unique id (same as the real board, hybrid.DEVICE) and 1 MB flash */
    *(volatile uint32_t *)mcu_alias(UID_BASE) = 0x00410017U;
    *(volatile uint32_t *)mcu_alias(UID_BASE + 4) = 0x3235510CU;
    *(volatile uint32_t *)mcu_alias(UID_BASE + 8) = 0x36363436U;
    *(volatile uint16_t *)mcu_alias(FLASHSIZE_BASE) = 1024;
}

/* the firmware's main() is compiled as fw_main() */
int fw_main(void);

uint32_t SystemCoreClock = 16000000U;
const uint8_t AHBPrescTable[16] = {0, 0, 0, 0, 0, 0, 0, 0, 1, 2, 3, 4, 6, 7, 8, 9};
const uint8_t APBPrescTable[8] = {0, 0, 0, 0, 1, 2, 3, 4};

int main(void)
{
    const char *e;
    uart_fd = (e = getenv("FWSIM_UART_FD")) ? atoi(e) : 3;
    ctl_fd = (e = getenv("FWSIM_CTL_FD")) ? atoi(e) : 4;
    if ((e = getenv("FWSIM_LSI_HZ")))
        lsi_hz = (uint32_t)atoi(e);
    const char *reason = (e = getenv("FWSIM_RESET")) ? e : "por";
    rng_state = ((e = getenv("FWSIM_SEED")) ? strtoull(e, NULL, 0) : (uint64_t)time(NULL) * 2654435761ULL) ^
                ((uint64_t)getpid() << 21) ^ 0x9E3779B97F4A7C15ULL;
    if (!rng_state)
        rng_state = 1;
    boot_ns = sim_now_ns();
    fcntl(uart_fd, F_SETFL, fcntl(uart_fd, F_GETFL) | O_NONBLOCK);

    per_alias = map_twice(PER_BASE, PER_SIZE, "stm32-peripherals");
    scs_alias = map_twice(SCS_BASE_, SCS_SIZE, "stm32-scs");
    sys_alias = map_twice(SYS_BASE, SYS_SIZE, "stm32-system");
    reset_values(reason);
    dev_init();

    struct sigaction sa;
    memset(&sa, 0, sizeof sa);
    sa.sa_sigaction = on_segv;
    sa.sa_flags = SA_SIGINFO | SA_NODEFER;
    sigemptyset(&sa.sa_mask);
    sigaddset(&sa.sa_mask, SIGUSR1);
    sigaction(SIGSEGV, &sa, NULL);
    sigaction(SIGBUS, &sa, NULL);
    sa.sa_sigaction = on_trap;
    sa.sa_flags = SA_SIGINFO;
    sigaction(SIGTRAP, &sa, NULL);

    cpu_init_main_thread();
    sigset_t s, old;
    sigemptyset(&s);
    sigaddset(&s, SIGUSR1);
    pthread_sigmask(SIG_BLOCK, &s, &old);
    pthread_t t;
    pthread_create(&t, NULL, poller, NULL);
    pthread_create(&t, NULL, control, NULL);
    pthread_sigmask(SIG_SETMASK, &old, NULL);

    for (size_t i = 0; i < sizeof trapped / sizeof trapped[0]; ++i)
        protect(trapped[i], false);
    if (mprotect((void *)BB_BASE, BB_SIZE, PROT_NONE) != 0)
        sim_fatal(11, "mprotect bit-band: %s", strerror(errno));
    mcu_report("BOOT reset=%s", reason);
    return fw_main();
}

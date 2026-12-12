#include "uart_link_stm32.h"
#include <string.h>
_Static_assert(UL_DMA_RX_BYTES <= UINT16_MAX && UL_DMA_RX_BYTES % 2U == 0, "DMA RX size");

static uintptr_t lock(void *ctx)
{
    (void)ctx;
    uint32_t key = __get_PRIMASK();
    __disable_irq();
    __DMB();
    return key;
}

static void unlock(void *ctx, uintptr_t key)
{
    (void)ctx;
    __DMB();
    __set_PRIMASK((uint32_t)key);
}

static UL_Status start_tx(void *ctx, const uint8_t *data, uint16_t size)
{
    UL_STM32 *p = ctx;
    if (!p->accepting)
    {
        return UL_IO;
    }
    /* HAL_BUSY is an ownership/configuration error for our exclusive UART. */
    return HAL_UART_Transmit_DMA(p->uart, (uint8_t *)(uintptr_t)data, size) == HAL_OK ? UL_OK
                                                                                      : UL_IO;
}

static bool memory_ok(const void *ptr, size_t size)
{
#if defined(STM32F407xx)
    uintptr_t a = (uintptr_t)ptr;
    return a >= UINT32_C(0x20000000) && a < UINT32_C(0x20020000) &&
           size <= UINT32_C(0x20020000) - a;
#else
    /* Other STM32F4 targets: integrator must validate DMA-accessible placement. */
    (void)ptr;
    (void)size;
    return true;
#endif
}

static bool config_ok(UART_HandleTypeDef *u)
{
    if (!u || !u->Instance || !u->hdmarx || !u->hdmatx || u->hdmarx == u->hdmatx ||
        !u->hdmarx->Instance || !u->hdmatx->Instance ||
        u->hdmarx->Instance == u->hdmatx->Instance || u->hdmarx->Parent != u ||
        u->hdmatx->Parent != u || u->Init.WordLength != UART_WORDLENGTH_8B ||
        u->Init.Parity != UART_PARITY_NONE || u->Init.StopBits != UART_STOPBITS_1 ||
        u->Init.Mode != UART_MODE_TX_RX || !u->Init.BaudRate)
    {
        return false;
    }
    DMA_InitTypeDef *r = &u->hdmarx->Init, *t = &u->hdmatx->Init;
    return r->Mode == DMA_CIRCULAR && t->Mode == DMA_NORMAL &&
           r->Direction == DMA_PERIPH_TO_MEMORY && t->Direction == DMA_MEMORY_TO_PERIPH &&
           r->PeriphInc == DMA_PINC_DISABLE && t->PeriphInc == DMA_PINC_DISABLE &&
           r->MemInc == DMA_MINC_ENABLE && t->MemInc == DMA_MINC_ENABLE &&
           r->PeriphDataAlignment == DMA_PDATAALIGN_BYTE &&
           t->PeriphDataAlignment == DMA_PDATAALIGN_BYTE &&
           r->MemDataAlignment == DMA_MDATAALIGN_BYTE &&
           t->MemDataAlignment == DMA_MDATAALIGN_BYTE && r->FIFOMode == DMA_FIFOMODE_DISABLE &&
           t->FIFOMode == DMA_FIFOMODE_DISABLE;
}

static UL_Status receive_start(UL_STM32 *p)
{
    uintptr_t key = lock(NULL);
    p->rx_position = 0;
    p->accepting = true;
    HAL_StatusTypeDef s = HAL_UARTEx_ReceiveToIdle_DMA(p->uart, p->dma_rx, UL_DMA_RX_BYTES);
    if (s != HAL_OK)
    {
        p->accepting = false;
        UL_ErrorISR(p->link, UL_IO);
    }
    unlock(NULL, key);
    return s == HAL_OK ? UL_OK : UL_IO;
}

UL_Status UL_STM32_Init(UL_STM32 *p, UL_Link *l, UART_HandleTypeDef *u, uint32_t timeout)
{
    if (!p || !l || !config_ok(u) || !memory_ok(p, sizeof(*p)) || !memory_ok(l, sizeof(*l)))
    {
        return UL_INVALID;
    }
    if (p->attached || l->initialized || u->gState != HAL_UART_STATE_READY ||
        u->RxState != HAL_UART_STATE_READY)
    {
        return UL_NOT_READY;
    }
    UL_Interface io = {p, lock, unlock, start_tx};
    UL_Status s = UL_Init(l, &io, timeout);
    if (s != UL_OK)
    {
        return s;
    }
    p->uart = u;
    p->link = l;
    p->attached = true;
    return receive_start(p); /* Failed start may have partially enabled DMA: Stop before reuse. */
}

UL_Status UL_STM32_Stop(UL_STM32 *p)
{
    if (!p || !p->attached)
    {
        return UL_NOT_READY;
    }
    uintptr_t key = lock(NULL);
    p->accepting = false;
    UL_ErrorISR(p->link, UL_NOT_READY);
    unlock(NULL, key);
    if (HAL_UART_Abort(p->uart) != HAL_OK)
    {
        return UL_IO;
    }
    /* HAL abort clears stream interrupt flags. Explicitly verify EN is clear. */
    if ((p->uart->hdmarx->Instance->CR & DMA_SxCR_EN) ||
        (p->uart->hdmatx->Instance->CR & DMA_SxCR_EN))
    {
        return UL_IO;
    }
    return UL_OK;
}

UL_Status UL_STM32_Restart(UL_STM32 *p)
{
    if (!p || !p->attached)
    {
        return UL_NOT_READY;
    }
    UL_Status s = UL_STM32_Stop(p);
    if (s != UL_OK)
    {
        return s;
    }
    if (!config_ok(p->uart))
    {
        return UL_INVALID;
    }
    (void)UL_ResetStopped(p->link);
    return receive_start(p);
}

UL_Status UL_STM32_Deinit(UL_STM32 *p)
{
    UL_Status s = UL_STM32_Stop(p);
    if (s != UL_OK)
    {
        return s;
    }
    p->link->initialized = false;
    memset(p, 0, sizeof(*p));
    return UL_OK;
}

void UL_STM32_RxEvent(UL_STM32 *p, UART_HandleTypeDef *u, uint16_t size)
{
    if (!p || !p->attached || !p->accepting || u != p->uart)
    {
        return;
    }
    uintptr_t key = lock(NULL);
    uint32_t remaining = __HAL_DMA_GET_COUNTER(u->hdmarx);
    if (!size || size > UL_DMA_RX_BYTES || remaining > UL_DMA_RX_BYTES)
    {
        UL_ErrorISR(p->link, UL_IO);
    }
    else
    {
        /* Read LIVE DMA cursor, not callback Size. Delayed HT/IDLE events can
         * otherwise replay old bytes. A full unseen wrap is unobservable:
         * mandatory worst-case IRQ latency < half-buffer fill time. */
        uint16_t pos = (uint16_t)((UL_DMA_RX_BYTES - remaining) % UL_DMA_RX_BYTES);
        uint16_t old = p->rx_position;
        __DMB();
        if (pos < old)
        {
            (void)UL_RxISR(p->link, p->dma_rx + old, UL_DMA_RX_BYTES - old);
            old = 0;
        }
        if (pos > old)
        {
            (void)UL_RxISR(p->link, p->dma_rx + old, (size_t)pos - old);
        }
        p->rx_position = pos;
    }
    unlock(NULL, key);
}

void UL_STM32_TxComplete(UL_STM32 *p, UART_HandleTypeDef *u)
{
    if (p && p->attached && p->accepting && u == p->uart)
    {
        UL_TxDoneISR(p->link);
    }
}

void UL_STM32_Error(UL_STM32 *p, UART_HandleTypeDef *u)
{
    if (!p || !p->attached || !p->accepting || u != p->uart)
    {
        return;
    }
    /* Line noise on RX (framing/noise/parity/overrun): HAL has aborted the RX DMA, the damaged byte is
     * already in the buffer and the frame CRC rejects it.  Re-arm reception instead of failing the link. */
    uint32_t e = u->ErrorCode;
    if (!(e & HAL_UART_ERROR_DMA) &&
        (e & (HAL_UART_ERROR_FE | HAL_UART_ERROR_NE | HAL_UART_ERROR_PE | HAL_UART_ERROR_ORE)) &&
        u->RxState == HAL_UART_STATE_READY && receive_start(p) == UL_OK)
    {
        return;
    }
    UL_ErrorISR(p->link, UL_IO);
}

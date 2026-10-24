#include "uart_link.h"
#include <string.h>
#include <limits.h>

static void count(uint32_t *n)
{
    if (*n != UINT32_MAX)
    {
        ++*n;
    }
}

static void fault(UL_Link *l, UL_Status s)
{
    if (l->fault == UL_OK)
    {
        l->fault = s;
    }
}

UL_Status UL_Init(UL_Link *l, const UL_Interface *io, uint32_t timeout)
{
    if (!l || !io || !io->lock || !io->unlock || !io->start_tx || !timeout || timeout > INT32_MAX)
    {
        return UL_INVALID;
    }
    if (l->initialized)
    {
        return UL_NOT_READY;
    }
    memset(l, 0, sizeof(*l));
    l->io = *io;
    l->tx_timeout_ms = timeout;
    l->initialized = true;
    return UL_OK;
}

UL_Status UL_Write(UL_Link *l, const uint8_t *data, size_t n)
{
    if (!l || !data || !n || n > UL_WIRE_MAX)
    {
        return UL_INVALID;
    }
    if (!l->initialized)
    {
        return UL_NOT_READY;
    }
    uintptr_t key = l->io.lock(l->io.ctx);
    UL_Status s = l->fault;
    if (s == UL_OK)
    {
        if (l->tx_count == UL_TX_SLOTS)
        {
            s = UL_WOULD_BLOCK;
        }
        else
        {
            UL_TxSlot *slot = &l->tx[l->tx_head];
            memcpy(slot->data, data, n);
            slot->size = (uint16_t)n;
            l->tx_head = (l->tx_head + 1U) % UL_TX_SLOTS;
            ++l->tx_count;
        }
    }
    l->io.unlock(l->io.ctx, key);
    return s;
}

UL_Status UL_Read(UL_Link *l, uint8_t *data, size_t cap, size_t *n)
{
    if (!l || !data || !n || !cap)
    {
        return UL_INVALID;
    }
    if (!l->initialized)
    {
        return UL_NOT_READY;
    }
    uintptr_t key = l->io.lock(l->io.ctx);
    UL_Status s = l->fault;
    *n = 0;
    if (s == UL_OK)
    {
        size_t take = l->rx_count < cap ? l->rx_count : cap;
        for (size_t i = 0; i < take; ++i)
        {
            data[i] = l->rx[l->rx_tail];
            l->rx_tail = (l->rx_tail + 1U) % UL_RX_BYTES;
        }
        l->rx_count -= take;
        *n = take;
        if (!take)
        {
            s = UL_EMPTY;
        }
    }
    l->io.unlock(l->io.ctx, key);
    return s;
}

UL_Status UL_RxISR(UL_Link *l, const uint8_t *data, size_t n)
{
    if (!l || (!data && n))
    {
        return UL_INVALID;
    }
    if (!l->initialized)
    {
        return UL_NOT_READY;
    }
    uintptr_t key = l->io.lock(l->io.ctx);
    if (l->fault == UL_OK)
    {
        if (n > UL_RX_BYTES - l->rx_count)
        {
            count(&l->rx_overflows);
            fault(l, UL_OVERFLOW);
        }
        else
        {
            for (size_t i = 0; i < n; ++i)
            {
                l->rx[l->rx_head] = data[i];
                l->rx_head = (l->rx_head + 1U) % UL_RX_BYTES;
            }
            l->rx_count += n;
        }
    }
    UL_Status s = l->fault;
    l->io.unlock(l->io.ctx, key);
    return s;
}

void UL_TxDoneISR(UL_Link *l)
{
    if (!l || !l->initialized)
    {
        return;
    }
    uintptr_t key = l->io.lock(l->io.ctx);
    if (!l->active || l->done)
    {
        fault(l, UL_IO);
        count(&l->io_errors);
    }
    else
    {
        l->done = true;
    }
    l->io.unlock(l->io.ctx, key);
}

void UL_ErrorISR(UL_Link *l, UL_Status error)
{
    if (!l || !l->initialized)
    {
        return;
    }
    uintptr_t key = l->io.lock(l->io.ctx);
    fault(l, error < 0 ? error : UL_IO);
    count(&l->io_errors);
    l->io.unlock(l->io.ctx, key);
}

UL_Status UL_GetFault(UL_Link *l)
{
    if (!l || !l->initialized)
    {
        return UL_NOT_READY;
    }
    uintptr_t key = l->io.lock(l->io.ctx);
    UL_Status s = l->fault;
    l->io.unlock(l->io.ctx, key);
    return s;
}

UL_Status UL_Service(UL_Link *l, uint32_t now)
{
    if (!l || !l->initialized)
    {
        return UL_NOT_READY;
    }
    uintptr_t key = l->io.lock(l->io.ctx);
    if (l->fault == UL_OK && l->active)
    {
        if (l->done)
        {
            l->active = false;
            l->done = false;
            l->tx_tail = (l->tx_tail + 1U) % UL_TX_SLOTS;
            --l->tx_count;
            count(&l->tx_completed);
        }
        else if ((uint32_t)(now - l->tx_started_ms) >= l->tx_timeout_ms)
        {
            fault(l, UL_TIMEOUT);
        }
    }
    UL_Status s = l->fault;
    if (s == UL_OK && !l->active && l->tx_count)
    {
        UL_TxSlot *slot = &l->tx[l->tx_tail];
        l->active = true;
        l->tx_started_ms = now;
        s = l->io.start_tx(l->io.ctx, slot->data, slot->size);
        if (s != UL_OK)
        {
            l->active = false;
            l->done = false;
            if (s != UL_WOULD_BLOCK)
            {
                fault(l, UL_IO);
                count(&l->io_errors);
                s = UL_IO;
            }
        }
    }
    l->io.unlock(l->io.ctx, key);
    return s;
}

UL_Status UL_ResetStopped(UL_Link *l)
{
    if (!l || !l->initialized)
    {
        return UL_NOT_READY;
    }
    uintptr_t key = l->io.lock(l->io.ctx);
    l->active = false;
    l->done = false;
    l->fault = UL_OK;
    l->tx_head = 0;
    l->tx_tail = 0;
    l->tx_count = 0;
    l->rx_head = 0;
    l->rx_tail = 0;
    l->rx_count = 0;
    l->io.unlock(l->io.ctx, key);
    return UL_OK;
}

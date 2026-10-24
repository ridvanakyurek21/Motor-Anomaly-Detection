#ifndef UART_LINK_H
#define UART_LINK_H
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

/* All callers must use the same build configuration. No heap allocation. */
#define UL_WIRE_MAX 280U
#define UL_TX_SLOTS 8U
#define UL_RX_BYTES 4096U

typedef enum
{
    UL_OK = 0,
    UL_WOULD_BLOCK = 1,
    UL_EMPTY = 2,
    UL_INVALID = -1,
    UL_IO = -2,
    UL_FAULT = -3,
    UL_TIMEOUT = -4,
    UL_OVERFLOW = -5,
    UL_NOT_READY = -6,
    UL_EXHAUSTED = -7
} UL_Status;

typedef uintptr_t (*UL_Lock)(void *ctx);
typedef void (*UL_Unlock)(void *ctx, uintptr_t key);
typedef UL_Status (*UL_StartTx)(void *ctx, const uint8_t *data, uint16_t size);

typedef struct
{
    void *ctx;
    UL_Lock lock;
    UL_Unlock unlock;
    UL_StartTx start_tx;
} UL_Interface;

typedef struct
{
    uint16_t size;
    uint8_t data[UL_WIRE_MAX];
} UL_TxSlot;

typedef struct
{
    UL_Interface io;
    UL_TxSlot tx[UL_TX_SLOTS];
    uint8_t rx[UL_RX_BYTES];
    uint32_t tx_started_ms, tx_timeout_ms;
    uint32_t rx_overflows, io_errors, tx_completed;
    size_t rx_head, rx_tail, rx_count, tx_head, tx_tail, tx_count;
    UL_Status fault;
    bool initialized, active, done;
} UL_Link;

/* Zero-initialize before first Init. Init/Reset only with hardware quiescent.
 * Main APIs: one serialized task. ISR APIs use the same IRQ-safe lock.
 * Locks must preserve previous mask, provide memory barriers, never block.
 * start_tx is bounded/nonblocking; UL_OK owns data until TxDone or abort.
 * Any other result must NOT retain the buffer or produce a completion. */
UL_Status UL_Init(UL_Link *link, const UL_Interface *io, uint32_t tx_timeout_ms);
UL_Status UL_Write(UL_Link *link, const uint8_t *data, size_t size);
UL_Status UL_Read(UL_Link *link, uint8_t *data, size_t capacity, size_t *size);
UL_Status UL_Service(UL_Link *link, uint32_t now_ms);
UL_Status UL_RxISR(UL_Link *link, const uint8_t *data, size_t size);
void UL_TxDoneISR(UL_Link *link);
void UL_ErrorISR(UL_Link *link, UL_Status error);
UL_Status UL_GetFault(UL_Link *link);
/* Caller must first stop DMA + mask/clear old callbacks. Drops transport
 * copies only; reliable protocol keeps its own unacknowledged packets. */
UL_Status UL_ResetStopped(UL_Link *link);
#endif

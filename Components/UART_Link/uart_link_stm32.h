#ifndef UART_LINK_STM32_H
#define UART_LINK_STM32_H
#include "uart_link.h"
#include "stm32f4xx_hal.h"
#define UL_DMA_RX_BYTES 1024U

typedef struct
{
    UL_Link *link;
    UART_HandleTypeDef *uart;
    uint8_t dma_rx[UL_DMA_RX_BYTES];
    uint16_t rx_position;
    bool attached, accepting;
} UL_STM32;

/* Zero-initialized handles, exclusively owned initialized UART and linked DMA.
 * GPIO/clocks/DMA stream/channel/NVIC are BOARD configuration, not core policy.
 * RX circular byte/minc, TX normal byte/minc, 8N1, TX+RX. */
UL_Status UL_STM32_Init(UL_STM32 *port, UL_Link *link, UART_HandleTypeDef *uart,
                        uint32_t tx_timeout_ms);
/* Abort in main context. Failed abort retains ownership, do not reuse buffers. */
UL_Status UL_STM32_Stop(UL_STM32 *port);
UL_Status UL_STM32_Restart(UL_STM32 *port);
/* Final release; discards all transport data. Stop protocol use first. */
UL_Status UL_STM32_Deinit(UL_STM32 *port);
/* Forward matching global HAL callbacks here; unrelated UART is ignored.
 * USART + RX DMA + TX DMA IRQ must have the SAME preemption priority. */
void UL_STM32_RxEvent(UL_STM32 *port, UART_HandleTypeDef *uart, uint16_t size);
void UL_STM32_TxComplete(UL_STM32 *port, UART_HandleTypeDef *uart);
void UL_STM32_Error(UL_STM32 *port, UART_HandleTypeDef *uart);
#endif

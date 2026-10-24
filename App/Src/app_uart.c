/* Active USART2 DMA board binding for the FreeRTOS application.
 * Stream5 RX circular, Stream6 TX normal, channel4; IRQ priority5. */
#include "app_uart.h"
static UL_Link pc_transport;
static UL_STM32 pc_port;
UP_Endpoint pc_endpoint;
static DMA_HandleTypeDef rx_dma, tx_dma;

UL_Status PC_Link_Init(UART_HandleTypeDef *uart, uint32_t local, uint32_t peer)
{
    if (!uart || uart->Instance != USART2 || !local || !peer || pc_port.attached || uart->hdmarx ||
        uart->hdmatx)
    {
        return UL_INVALID;
    }
    __HAL_RCC_DMA1_CLK_ENABLE();
    rx_dma.Instance = DMA1_Stream5;
    rx_dma.Init.Channel = DMA_CHANNEL_4;
    rx_dma.Init.Direction = DMA_PERIPH_TO_MEMORY;
    rx_dma.Init.PeriphInc = DMA_PINC_DISABLE;
    rx_dma.Init.MemInc = DMA_MINC_ENABLE;
    rx_dma.Init.PeriphDataAlignment = DMA_PDATAALIGN_BYTE;
    rx_dma.Init.MemDataAlignment = DMA_MDATAALIGN_BYTE;
    rx_dma.Init.Mode = DMA_CIRCULAR;
    rx_dma.Init.Priority = DMA_PRIORITY_HIGH;
    rx_dma.Init.FIFOMode = DMA_FIFOMODE_DISABLE;
    tx_dma.Instance = DMA1_Stream6;
    tx_dma.Init = rx_dma.Init;
    tx_dma.Init.Direction = DMA_MEMORY_TO_PERIPH;
    tx_dma.Init.Mode = DMA_NORMAL;
    tx_dma.Init.Priority = DMA_PRIORITY_MEDIUM;
    if (HAL_DMA_Init(&rx_dma) != HAL_OK)
    {
        return UL_IO;
    }
    if (HAL_DMA_Init(&tx_dma) != HAL_OK)
    {
        (void)HAL_DMA_DeInit(&rx_dma);
        return UL_IO;
    }
    __HAL_LINKDMA(uart, hdmarx, rx_dma);
    __HAL_LINKDMA(uart, hdmatx, tx_dma);
    /* Equal preemption priority prevents reentrant HAL callbacks. Choose an
     * appropriate priority for the whole application; 5 is an example. */
    HAL_NVIC_SetPriority(DMA1_Stream5_IRQn, 5, 0);
    HAL_NVIC_SetPriority(DMA1_Stream6_IRQn, 5, 0);
    HAL_NVIC_SetPriority(USART2_IRQn, 5, 0);
    HAL_NVIC_ClearPendingIRQ(DMA1_Stream5_IRQn);
    HAL_NVIC_ClearPendingIRQ(DMA1_Stream6_IRQn);
    HAL_NVIC_ClearPendingIRQ(USART2_IRQn);
    UL_Status s = UL_STM32_Init(&pc_port, &pc_transport, uart, 1000);
    if (s != UL_OK)
    {
        return s;
    }
    s = UP_Init(&pc_endpoint, &pc_transport, local, peer, 250);
    if (s != UL_OK)
    {
        return s;
    }
    HAL_NVIC_EnableIRQ(DMA1_Stream5_IRQn);
    HAL_NVIC_EnableIRQ(DMA1_Stream6_IRQn);
    HAL_NVIC_EnableIRQ(USART2_IRQn);
    return UL_OK;
}

UL_Status PC_Link_Service(void)
{
    /* 512 is parser budget per call, NOT DMA RX buffer size. */
    return UP_Service(&pc_endpoint, HAL_GetTick(), 512);
}

UL_Status PC_Link_Recover(void)
{
    UL_Status s = UL_STM32_Restart(&pc_port);
    if (s == UL_OK)
    {
        UP_TransportReset(&pc_endpoint);
    }
    return s;
}

void DMA1_Stream5_IRQHandler(void)
{
    HAL_DMA_IRQHandler(&rx_dma);
}

void DMA1_Stream6_IRQHandler(void)
{
    HAL_DMA_IRQHandler(&tx_dma);
}

void PC_Link_IRQHandler(void)
{
    if (pc_port.uart)
    {
        HAL_UART_IRQHandler(pc_port.uart);
    }
}

void HAL_UARTEx_RxEventCallback(UART_HandleTypeDef *u, uint16_t size)
{
    UL_STM32_RxEvent(&pc_port, u, size);
}

void HAL_UART_TxCpltCallback(UART_HandleTypeDef *u)
{
    UL_STM32_TxComplete(&pc_port, u);
}

void HAL_UART_ErrorCallback(UART_HandleTypeDef *u)
{
    UL_STM32_Error(&pc_port, u);
}

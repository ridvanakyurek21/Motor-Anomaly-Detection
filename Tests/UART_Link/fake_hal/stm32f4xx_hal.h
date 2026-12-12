#ifndef TEST_HAL_H
#define TEST_HAL_H
#include <stdint.h>

typedef enum
{
    HAL_OK,
    HAL_ERROR,
    HAL_BUSY,
    HAL_TIMEOUT
} HAL_StatusTypeDef;

typedef struct
{
    uint32_t CR, NDTR;
} DMA_Stream_TypeDef;

typedef struct
{
    uint32_t Mode, Direction, PeriphInc, MemInc, PeriphDataAlignment, MemDataAlignment, FIFOMode;
} DMA_InitTypeDef;

typedef struct
{
    DMA_Stream_TypeDef *Instance;
    DMA_InitTypeDef Init;
    void *Parent;
} DMA_HandleTypeDef;

typedef struct
{
    uint32_t WordLength, Parity, StopBits, Mode, BaudRate;
} UART_InitTypeDef;

typedef struct
{
    void *Instance;
    UART_InitTypeDef Init;
    DMA_HandleTypeDef *hdmarx, *hdmatx;
    uint32_t gState, RxState;
    uint32_t ErrorCode;
} UART_HandleTypeDef;

#define UART_WORDLENGTH_8B 8U
#define UART_PARITY_NONE 0U
#define UART_STOPBITS_1 1U
#define UART_MODE_TX_RX 3U
#define DMA_CIRCULAR 1U
#define DMA_NORMAL 0U
#define DMA_PERIPH_TO_MEMORY 0U
#define DMA_MEMORY_TO_PERIPH 1U
#define DMA_PINC_DISABLE 0U
#define DMA_MINC_ENABLE 1U
#define DMA_PDATAALIGN_BYTE 0U
#define DMA_MDATAALIGN_BYTE 0U
#define DMA_FIFOMODE_DISABLE 0U
#define HAL_UART_STATE_READY 0U
#define HAL_UART_STATE_BUSY_RX 0x22U
#define HAL_UART_ERROR_PE 0x01U /* values of the ST HAL F4 */
#define HAL_UART_ERROR_NE 0x02U
#define HAL_UART_ERROR_FE 0x04U
#define HAL_UART_ERROR_ORE 0x08U
#define HAL_UART_ERROR_DMA 0x10U
#define DMA_SxCR_EN 1U
#define __HAL_DMA_GET_COUNTER(d) ((d)->Instance->NDTR)
uint32_t __get_PRIMASK(void);
void __disable_irq(void);
void __set_PRIMASK(uint32_t);
void __DMB(void);
HAL_StatusTypeDef HAL_UART_Transmit_DMA(UART_HandleTypeDef *, uint8_t *, uint16_t);
HAL_StatusTypeDef HAL_UARTEx_ReceiveToIdle_DMA(UART_HandleTypeDef *, uint8_t *, uint16_t);
HAL_StatusTypeDef HAL_UART_Abort(UART_HandleTypeDef *);
#endif

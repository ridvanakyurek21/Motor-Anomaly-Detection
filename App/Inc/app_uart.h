#ifndef APP_UART_H
#define APP_UART_H
#include "../../Components/UART_Link/uart_protocol.h"
#include "../../Components/UART_Link/uart_link_stm32.h"
extern UP_Endpoint pc_endpoint;
UL_Status PC_Link_Init(UART_HandleTypeDef *uart2, uint32_t local_session, uint32_t peer_session);
UL_Status PC_Link_Service(void);
UL_Status PC_Link_Recover(void);
#endif

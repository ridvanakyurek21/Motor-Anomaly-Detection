#ifndef UART_PROTOCOL_H
#define UART_PROTOCOL_H
#include "uart_link.h"
#define UP_PAYLOAD_MAX 256U
#define UP_WINDOW 8U
#define UP_RX_SLOTS 8U
#define UP_RAW_MAX (12U + UP_PAYLOAD_MAX + 4U)
#define UP_DATA 1U
#define UP_ACK 2U
/* Unreliable discovery frame; application/gateway consumes it outside DATA sequencing. */
#define UP_DISCOVERY 3U

typedef struct
{
    uint32_t sequence;
    uint16_t size;
    uint8_t data[UP_PAYLOAD_MAX];
} UP_Message;

typedef struct
{
    UP_Message message;
    uint32_t last_ms;
    bool sent;
} UP_Pending;

typedef struct
{
    UL_Link *link;
    UP_Pending tx[UP_WINDOW];
    UP_Message rx[UP_RX_SLOTS];
    uint8_t encoded[UL_WIRE_MAX];
    size_t encoded_size, tx_head, tx_tail, tx_count, rx_head, rx_tail, rx_count;
    uint32_t local_session, peer_session, next_tx, next_rx, highest_sent;
    uint32_t retry_ms, invalid_frames, retransmits, duplicates, rx_backpressure;
    bool initialized, discard, ack_pending;
} UP_Endpoint;

/* Main/task context ONLY, serialized. Session IDs agreed out of band; fresh
 * session pair after reboot/reset. No encryption/authentication. */
UL_Status UP_Init(UP_Endpoint *p, UL_Link *link, uint32_t local_session, uint32_t peer_session,
                  uint32_t retry_ms);
UL_Status UP_Send(UP_Endpoint *p, const uint8_t *data, size_t size, uint32_t *sequence);
UL_Status UP_Receive(UP_Endpoint *p, UP_Message *message);
/* Bounded RX budget; at most window+one ACK attempted per call. */
UL_Status UP_Service(UP_Endpoint *p, uint32_t now_ms, size_t rx_budget);
/* After transport abort/restart: preserve TX, RX queue, sequences; discard
 * partial frame and retry outstanding data. No session reset. */
void UP_TransportReset(UP_Endpoint *p);
uint32_t UP_CRC32(const uint8_t *data, size_t size);
UL_Status UP_Encode(uint8_t kind, uint32_t session, uint32_t sequence, const uint8_t *payload,
                    size_t size, uint8_t *wire, size_t capacity, size_t *wire_size);
#endif

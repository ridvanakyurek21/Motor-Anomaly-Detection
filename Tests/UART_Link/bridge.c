#include "uart_protocol.h"
#include <string.h>
static UL_Link link;
static UP_Endpoint endpoint;
static const uint8_t *active;
static uint16_t active_size;

static uintptr_t lock(void *ctx)
{
    (void)ctx;
    return 0;
}

static void unlock(void *ctx, uintptr_t key)
{
    (void)ctx;
    (void)key;
}

static UL_Status start(void *ctx, const uint8_t *data, uint16_t size)
{
    (void)ctx;
    if (active)
    {
        return UL_IO;
    }
    active = data;
    active_size = size;
    return UL_OK;
}

int bridge_init(void)
{
    memset(&link, 0, sizeof(link));
    memset(&endpoint, 0, sizeof(endpoint));
    active = NULL;
    UL_Interface io = {NULL, lock, unlock, start};
    if (UL_Init(&link, &io, 1000) != UL_OK)
    {
        return -1;
    }
    return UP_Init(&endpoint, &link, 1, 2, 30);
}

int bridge_feed(const uint8_t *data, size_t size)
{
    return UL_RxISR(&link, data, size);
}

int bridge_service(uint32_t now)
{
    return UP_Service(&endpoint, now, 4096);
}

int bridge_send(const uint8_t *data, size_t size)
{
    return UP_Send(&endpoint, data, size, NULL);
}

int bridge_receive(uint8_t *data)
{
    UP_Message m;
    UL_Status s = UP_Receive(&endpoint, &m);
    if (s != UL_OK)
    {
        return -1;
    }
    memcpy(data, m.data, m.size);
    return m.size;
}

int bridge_wire(uint8_t *data)
{
    if (!active)
    {
        return 0;
    }
    int n = active_size;
    memcpy(data, active, active_size);
    active = NULL;
    UL_TxDoneISR(&link);
    return n;
}

int bridge_pending(void)
{
    return (int)endpoint.tx_count;
}

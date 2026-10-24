#include "uart_protocol.h"
#include <limits.h>
#include <string.h>
_Static_assert(UL_WIRE_MAX >= UP_RAW_MAX + UP_RAW_MAX / 254U + 3U, "wire buffer too small");

static void count(uint32_t *n)
{
    if (*n != UINT32_MAX)
    {
        ++*n;
    }
}

static void put32(uint8_t *b, uint32_t v)
{
    for (unsigned i = 0; i < 4U; ++i)
    {
        b[i] = (uint8_t)(v >> (8U * i));
    }
}

static uint32_t get32(const uint8_t *b)
{
    return (uint32_t)b[0] | ((uint32_t)b[1] << 8) | ((uint32_t)b[2] << 16) | ((uint32_t)b[3] << 24);
}

uint32_t UP_CRC32(const uint8_t *data, size_t n)
{
    uint32_t crc = UINT32_MAX;
    for (size_t i = 0; i < n; ++i)
    {
        crc ^= data[i];
        for (unsigned bit = 0; bit < 8U; ++bit)
        {
            crc = (crc >> 1) ^ ((crc & 1U) ? UINT32_C(0xedb88320) : 0U);
        }
    }
    return ~crc;
}

UL_Status UP_Encode(uint8_t kind, uint32_t session, uint32_t seq, const uint8_t *data, size_t n,
                    uint8_t *wire, size_t cap, size_t *out)
{
    if (!wire || !out || (!data && n) || n > UP_PAYLOAD_MAX || !session ||
        (kind != UP_DATA && kind != UP_ACK && kind != UP_DISCOVERY) || (kind == UP_ACK && n) ||
        (kind == UP_DISCOVERY && seq != 0U) || (kind == UP_DATA && (!seq || seq == UINT32_MAX)))
    {
        return UL_INVALID;
    }
    /* Conservative bound, no partial output on capacity error. */
    size_t raw_size = 16U + n;
    if (cap < raw_size + raw_size / 254U + 3U)
    {
        return UL_INVALID;
    }
    uint8_t raw[UP_RAW_MAX];
    raw[0] = 1;
    raw[1] = kind;
    put32(raw + 2, session);
    put32(raw + 6, seq);
    raw[10] = (uint8_t)n;
    raw[11] = (uint8_t)(n >> 8);
    if (n)
    {
        memcpy(raw + 12, data, n);
    }
    put32(raw + 12 + n, UP_CRC32(raw, 12U + n));
    size_t code_at = 1, pos = 2;
    uint8_t code = 1;
    wire[0] = 0;
    for (size_t i = 0; i < raw_size; ++i)
    {
        if (!raw[i])
        {
            wire[code_at] = code;
            code_at = pos++;
            code = 1;
        }
        else
        {
            wire[pos++] = raw[i];
            ++code;
            if (code == 255U)
            {
                wire[code_at] = code;
                code_at = pos++;
                code = 1;
            }
        }
    }
    wire[code_at] = code;
    wire[pos++] = 0;
    *out = pos;
    return UL_OK;
}

UL_Status UP_Init(UP_Endpoint *p, UL_Link *l, uint32_t local, uint32_t peer, uint32_t retry)
{
    if (!p || !l || !l->initialized || !local || !peer || !retry || retry > INT32_MAX)
    {
        return UL_INVALID;
    }
    if (p->initialized)
    {
        return UL_NOT_READY;
    }
    memset(p, 0, sizeof(*p));
    p->link = l;
    p->local_session = local;
    p->peer_session = peer;
    p->retry_ms = retry;
    p->next_tx = 1;
    p->next_rx = 1;
    p->initialized = true;
    return UL_OK;
}

UL_Status UP_Send(UP_Endpoint *p, const uint8_t *data, size_t n, uint32_t *seq)
{
    if (!p || (!data && n) || n > UP_PAYLOAD_MAX)
    {
        return UL_INVALID;
    }
    if (!p->initialized)
    {
        return UL_NOT_READY;
    }
    if (p->next_tx == UINT32_MAX)
    {
        return UL_EXHAUSTED;
    }
    if (p->tx_count == UP_WINDOW)
    {
        return UL_WOULD_BLOCK;
    }
    UP_Pending *slot = &p->tx[p->tx_head];
    slot->message.sequence = p->next_tx++;
    slot->message.size = (uint16_t)n;
    if (n)
    {
        memcpy(slot->message.data, data, n);
    }
    slot->sent = false;
    slot->last_ms = 0;
    if (seq)
    {
        *seq = slot->message.sequence;
    }
    p->tx_head = (p->tx_head + 1U) % UP_WINDOW;
    ++p->tx_count;
    return UL_OK;
}

UL_Status UP_Receive(UP_Endpoint *p, UP_Message *m)
{
    if (!p || !m)
    {
        return UL_INVALID;
    }
    if (!p->initialized)
    {
        return UL_NOT_READY;
    }
    if (!p->rx_count)
    {
        return UL_EMPTY;
    }
    *m = p->rx[p->rx_tail];
    p->rx_tail = (p->rx_tail + 1U) % UP_RX_SLOTS;
    --p->rx_count;
    return UL_OK;
}

static void invalid(UP_Endpoint *p)
{
    count(&p->invalid_frames);
}

static void frame(UP_Endpoint *p)
{
    uint8_t raw[UP_RAW_MAX];
    size_t i = 0, n = 0;
    while (i < p->encoded_size)
    {
        unsigned code = p->encoded[i++];
        if (!code || (size_t)(code - 1U) > p->encoded_size - i)
        {
            invalid(p);
            return;
        }
        for (unsigned k = 1; k < code; ++k)
        {
            if (n == sizeof(raw))
            {
                invalid(p);
                return;
            }
            raw[n++] = p->encoded[i++];
        }
        if (code != 255U && i < p->encoded_size)
        {
            if (n == sizeof(raw))
            {
                invalid(p);
                return;
            }
            raw[n++] = 0;
        }
    }
    if (n < 16U || raw[0] != 1U)
    {
        invalid(p);
        return;
    }
    size_t size = (size_t)raw[10] | ((size_t)raw[11] << 8);
    if (size > UP_PAYLOAD_MAX || n != 16U + size || UP_CRC32(raw, n - 4U) != get32(raw + n - 4U))
    {
        invalid(p);
        return;
    }
    uint32_t session = get32(raw + 2), seq = get32(raw + 6);
    if (raw[1] == UP_ACK)
    {
        if (size || session != p->local_session || seq > p->highest_sent)
        {
            invalid(p);
            return;
        }
        while (p->tx_count && p->tx[p->tx_tail].message.sequence <= seq)
        {
            p->tx_tail = (p->tx_tail + 1U) % UP_WINDOW;
            --p->tx_count;
        }
    }
    else if (raw[1] == UP_DATA)
    {
        if (session != p->peer_session || !seq || seq == UINT32_MAX)
        {
            invalid(p);
            return;
        }
        if (seq == p->next_rx)
        {
            if (p->rx_count < UP_RX_SLOTS)
            {
                UP_Message *m = &p->rx[p->rx_head];
                m->sequence = seq;
                m->size = (uint16_t)size;
                if (size)
                {
                    memcpy(m->data, raw + 12, size);
                }
                p->rx_head = (p->rx_head + 1U) % UP_RX_SLOTS;
                ++p->rx_count;
                ++p->next_rx;
            }
            else
            {
                count(&p->rx_backpressure);
            }
        }
        else if (seq < p->next_rx)
        {
            count(&p->duplicates);
        }
        p->ack_pending = true;
    }
    else
    {
        invalid(p);
    }
}

static void feed(UP_Endpoint *p, uint8_t b)
{
    if (!b)
    {
        if (!p->discard && p->encoded_size)
        {
            frame(p);
        }
        p->discard = false;
        p->encoded_size = 0;
    }
    else if (!p->discard)
    {
        if (p->encoded_size == sizeof(p->encoded))
        {
            invalid(p);
            p->discard = true;
            p->encoded_size = 0;
        }
        else
        {
            p->encoded[p->encoded_size++] = b;
        }
    }
}

static UL_Status send_frame(UP_Endpoint *p, uint8_t kind, uint32_t session, uint32_t seq,
                            const uint8_t *data, size_t n)
{
    uint8_t wire[UL_WIRE_MAX];
    size_t size = 0;
    UL_Status s = UP_Encode(kind, session, seq, data, n, wire, sizeof(wire), &size);
    return s == UL_OK ? UL_Write(p->link, wire, size) : s;
}

UL_Status UP_Service(UP_Endpoint *p, uint32_t now, size_t budget)
{
    if (!p || !p->initialized)
    {
        return UL_NOT_READY;
    }
    UL_Status s = UL_Service(p->link, now);
    if (s < 0)
    {
        return s;
    }
    while (budget)
    {
        uint8_t bytes[64];
        size_t n;
        size_t cap = budget < sizeof(bytes) ? budget : sizeof(bytes);
        s = UL_Read(p->link, bytes, cap, &n);
        if (s == UL_EMPTY)
        {
            break;
        }
        if (s != UL_OK)
        {
            return s;
        }
        for (size_t i = 0; i < n; ++i)
        {
            feed(p, bytes[i]);
        }
        budget -= n;
    }
    if (p->ack_pending)
    {
        s = send_frame(p, UP_ACK, p->peer_session, p->next_rx - 1U, NULL, 0);
        if (s != UL_OK)
        {
            return s;
        }
        p->ack_pending = false;
    }
    for (size_t j = 0; j < p->tx_count; ++j)
    {
        UP_Pending *slot = &p->tx[(p->tx_tail + j) % UP_WINDOW];
        if (!slot->sent || (uint32_t)(now - slot->last_ms) >= p->retry_ms)
        {
            s = send_frame(p, UP_DATA, p->local_session, slot->message.sequence, slot->message.data,
                           slot->message.size);
            if (s != UL_OK)
            {
                return s;
            }
            if (slot->sent)
            {
                count(&p->retransmits);
            }
            slot->sent = true;
            slot->last_ms = now;
            if (slot->message.sequence > p->highest_sent)
            {
                p->highest_sent = slot->message.sequence;
            }
        }
    }
    return UL_Service(p->link, now);
}

void UP_TransportReset(UP_Endpoint *p)
{
    if (!p || !p->initialized)
    {
        return;
    }
    p->encoded_size = 0;
    p->discard = false;
    p->ack_pending = true;
    for (size_t j = 0; j < p->tx_count; ++j)
    {
        p->tx[(p->tx_tail + j) % UP_WINDOW].sent = false;
    }
}

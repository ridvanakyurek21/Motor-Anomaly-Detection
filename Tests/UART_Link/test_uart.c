#include "uart_protocol.h"
#include "uart_link_stm32.h"
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <inttypes.h>

static uint64_t checks;
#define CHECK(x)                                                                                   \
    do                                                                                             \
    {                                                                                              \
        ++checks;                                                                                  \
        if (!(x))                                                                                  \
        {                                                                                          \
            fprintf(stderr, "FAIL %s:%d: %s\n", __FILE__, __LINE__, #x);                           \
            abort();                                                                               \
        }                                                                                          \
    } while (0)
static uint32_t rng = UINT32_C(0x9e3779b9);

static uint32_t random32(void)
{
    rng ^= rng << 13;
    rng ^= rng >> 17;
    rng ^= rng << 5;
    return rng;
}

typedef struct
{
    UL_Link link;
    const uint8_t *inflight;
    uint8_t saved[UL_WIRE_MAX];
    uint16_t size;
    unsigned depth;
    UL_Status result;
    bool immediate;
} Mock;

static uintptr_t mock_lock(void *ctx)
{
    Mock *m = ctx;
    return m->depth++;
}

static void mock_unlock(void *ctx, uintptr_t key)
{
    Mock *m = ctx;
    CHECK(m->depth == key + 1U);
    m->depth = (unsigned)key;
}

static UL_Status mock_start(void *ctx, const uint8_t *data, uint16_t size)
{
    Mock *m = ctx;
    CHECK(m->depth > 0);
    if (m->result != UL_OK)
    {
        return m->result;
    }
    CHECK(!m->inflight);
    CHECK(size > 0 && size <= UL_WIRE_MAX);
    m->inflight = data;
    m->size = size;
    memcpy(m->saved, data, size);
    if (m->immediate)
    {
        m->inflight = NULL;
        UL_TxDoneISR(&m->link);
    }
    return UL_OK;
}

static void mock_init(Mock *m)
{
    memset(m, 0, sizeof(*m));
    UL_Interface io = {m, mock_lock, mock_unlock, mock_start};
    CHECK(UL_Init(&m->link, &io, 1000) == UL_OK);
}

static void complete(Mock *m)
{
    CHECK(m->inflight);
    CHECK(memcmp(m->inflight, m->saved, m->size) == 0);
    m->inflight = NULL;
    UL_TxDoneISR(&m->link);
}

static void transport_tests(void)
{
    Mock m;
    mock_init(&m);
    uint8_t data[UL_RX_BYTES], out[UL_RX_BYTES];
    size_t got;
    for (size_t i = 0; i < sizeof(data); ++i)
    {
        data[i] = (uint8_t)i;
    }
    CHECK(UL_Write(NULL, data, 1) == UL_INVALID);
    CHECK(UL_Write(&m.link, NULL, 1) == UL_INVALID);
    CHECK(UL_Write(&m.link, data, 0) == UL_INVALID);
    CHECK(UL_Write(&m.link, data, UL_WIRE_MAX + 1U) == UL_INVALID);
    for (unsigned i = 0; i < UL_TX_SLOTS; ++i)
    {
        CHECK(UL_Write(&m.link, data, UL_WIRE_MAX) == UL_OK);
    }
    CHECK(UL_Write(&m.link, data, 1) == UL_WOULD_BLOCK);
    CHECK(UL_Service(&m.link, UINT32_MAX - 500U) == UL_OK);
    memset(data, 0xaa, UL_WIRE_MAX);
    CHECK(m.inflight[1] == 1);
    CHECK(UL_Service(&m.link, 498) == UL_OK);
    CHECK(UL_Service(&m.link, 499) == UL_TIMEOUT);
    CHECK(UL_Write(&m.link, data, 1) == UL_TIMEOUT);
    CHECK(m.inflight && m.link.tx_count == UL_TX_SLOTS);
    m.inflight = NULL;
    CHECK(UL_ResetStopped(&m.link) == UL_OK);
    CHECK(UL_RxISR(&m.link, data, UL_RX_BYTES) == UL_OK);
    CHECK(UL_RxISR(&m.link, data, 1) == UL_OVERFLOW);
    CHECK(UL_Read(&m.link, out, sizeof(out), &got) == UL_OVERFLOW && got == 0);
    CHECK(m.link.rx_count == UL_RX_BYTES);
    CHECK(UL_ResetStopped(&m.link) == UL_OK);
    m.result = UL_WOULD_BLOCK;
    CHECK(UL_Write(&m.link, data, 1) == UL_OK);
    CHECK(UL_Service(&m.link, 0) == UL_WOULD_BLOCK && m.link.tx_count == 1);
    m.result = UL_IO;
    CHECK(UL_Service(&m.link, 1) == UL_IO && m.link.tx_count == 1);
    CHECK(UL_ResetStopped(&m.link) == UL_OK);
    m.result = UL_OK;
    m.immediate = true;
    CHECK(UL_Write(&m.link, data, 1) == UL_OK);
    CHECK(UL_Service(&m.link, 0) == UL_OK);
    CHECK(UL_Service(&m.link, 1) == UL_OK && m.link.tx_count == 0);
    UL_TxDoneISR(&m.link);
    CHECK(UL_GetFault(&m.link) == UL_IO);
    CHECK(UL_ResetStopped(&m.link) == UL_OK);
    m.immediate = false;
    /* Independent FIFO model: random sizes/read chunks over repeated wraps. */
    uint8_t reference[UL_RX_BYTES];
    size_t head = 0, tail = 0, count = 0;
    for (unsigned step = 0; step < 1000000U; ++step)
    {
        size_t n = (size_t)(random32() % 73U) + 1U;
        if (random32() & 1U)
        {
            if (n > UL_RX_BYTES - count)
            {
                n = UL_RX_BYTES - count;
            }
            for (size_t j = 0; j < n; ++j)
            {
                data[j] = (uint8_t)random32();
                reference[head] = data[j];
                head = (head + 1U) % UL_RX_BYTES;
            }
            CHECK(UL_RxISR(&m.link, data, n) == UL_OK);
            count += n;
        }
        else
        {
            UL_Status s = UL_Read(&m.link, out, n, &got);
            size_t expect = count < n ? count : n;
            CHECK(got == expect);
            CHECK(s == (expect ? UL_OK : UL_EMPTY));
            for (size_t j = 0; j < got; ++j)
            {
                CHECK(out[j] == reference[tail]);
                tail = (tail + 1U) % UL_RX_BYTES;
            }
            count -= got;
        }
        CHECK(m.link.rx_count == count);
    }
    /* TX ownership and ordering across random enqueue/complete cycles. */
    uint32_t produced = 0, consumed = 0;
    for (unsigned step = 0; step < 250000U; ++step)
    {
        if (random32() & 1U)
        {
            memcpy(data, &produced, sizeof(produced));
            UL_Status s = UL_Write(&m.link, data, sizeof(produced));
            CHECK(s == UL_OK || s == UL_WOULD_BLOCK);
            if (s == UL_OK)
            {
                ++produced;
            }
        }
        else if (m.inflight)
        {
            uint32_t value;
            memcpy(&value, m.inflight, sizeof(value));
            CHECK(value == consumed++);
            complete(&m);
        }
        CHECK(UL_Service(&m.link, 0) == UL_OK);
        CHECK(m.link.tx_count == (size_t)(produced - consumed));
    }
    while (m.inflight)
    {
        uint32_t v;
        memcpy(&v, m.inflight, 4);
        CHECK(v == consumed++);
        complete(&m);
        CHECK(UL_Service(&m.link, 0) == UL_OK);
    }
    CHECK(produced == consumed);
    printf("transport: 1,000,000 RX model steps + 250,000 TX ownership steps passed\n");
}

static void deliver(Mock *from, Mock *to, unsigned mode)
{
    if (!from->inflight)
    {
        return;
    }
    CHECK(memcmp(from->inflight, from->saved, from->size) == 0);
    if (mode != 1U)
    {
        uint8_t bytes[UL_WIRE_MAX];
        memcpy(bytes, from->saved, from->size);
        if (mode == 2U)
        {
            bytes[from->size / 2U] ^= 0x40U;
        }
        size_t n = mode == 3U ? (size_t)from->size / 2U : from->size;
        size_t offset = 0;
        while (offset < n)
        {
            size_t chunk = (size_t)(random32() % 19U) + 1U;
            if (chunk > n - offset)
            {
                chunk = n - offset;
            }
            CHECK(UL_RxISR(&to->link, bytes + offset, chunk) == UL_OK);
            offset += chunk;
        }
        if (mode == 4U)
        {
            CHECK(UL_RxISR(&to->link, bytes, n) == UL_OK);
        }
    }
    complete(from);
}

static void payload(uint8_t *b, uint32_t seq, size_t n)
{
    for (size_t i = 0; i < n; ++i)
    {
        b[i] = (uint8_t)((seq * 17U + (uint32_t)i * 31U) ^ (seq >> 8));
    }
}

static void check_receive(UP_Endpoint *p, uint32_t *expected)
{
    UP_Message m;
    while (UP_Receive(p, &m) == UL_OK)
    {
        CHECK(m.sequence == (*expected)++);
        CHECK(m.size == (m.sequence % 257U));
        uint8_t b[UP_PAYLOAD_MAX];
        payload(b, m.sequence, m.size);
        CHECK(memcmp(b, m.data, m.size) == 0);
    }
}

static void protocol_tests(void)
{
    Mock a, b;
    mock_init(&a);
    mock_init(&b);
    UP_Endpoint pa = {0}, pb = {0};
    CHECK(UP_Init(&pa, &a.link, 0x1234, 0x5678, 30) == UL_OK);
    CHECK(UP_Init(&pb, &b.link, 0x5678, 0x1234, 30) == UL_OK);
    CHECK(UP_CRC32((const uint8_t *)"123456789", 9) == UINT32_C(0xcbf43926));
    uint32_t ar = 1, br = 1;
    uint8_t bytes[UP_PAYLOAD_MAX];
    uint32_t now = UINT32_MAX - 100000U;
    /* Bidirectional lossy link; delays, dropped/corrupt/truncated/duplicate frames,
     * ring wraps, receiver stall, queue pressure, uint32 time wrap. */
    for (unsigned step = 0; step < 500000U; ++step, ++now)
    {
        for (unsigned side = 0; side < 2U; ++side)
        {
            UP_Endpoint *p = side ? &pb : &pa;
            if (random32() % 3U == 0U)
            {
                uint32_t seq = p->next_tx;
                size_t n = seq % 257U;
                payload(bytes, seq, n);
                UL_Status s = UP_Send(p, bytes, n, NULL);
                CHECK(s == UL_OK || s == UL_WOULD_BLOCK);
                memset(bytes, 0xcc, sizeof(bytes)); /* producer may immediately reuse */
            }
        }
        UL_Status sa = UP_Service(&pa, now, 4096), sb = UP_Service(&pb, now, 4096);
        CHECK(sa == UL_OK || sa == UL_WOULD_BLOCK);
        CHECK(sb == UL_OK || sb == UL_WOULD_BLOCK);
        unsigned ma = random32() % 32U, mb = random32() % 32U;
        if (ma != 5U)
        {
            deliver(&a, &b, ma);
        }
        if (mb != 5U)
        {
            deliver(&b, &a, mb);
        }
        /* Long bursts of consumer backpressure. */
        if (step % 500U > 100U)
        {
            check_receive(&pa, &ar);
            check_receive(&pb, &br);
        }
        if (step % 10007U == 0U)
        { /* DMA/error recovery loses transport copies, retains protocol */
            a.inflight = NULL;
            b.inflight = NULL;
            CHECK(UL_ResetStopped(&a.link) == UL_OK);
            CHECK(UL_ResetStopped(&b.link) == UL_OK);
            UP_TransportReset(&pa);
            UP_TransportReset(&pb);
        }
    }
    for (unsigned step = 0;
         step < 20000U && (pa.tx_count || pb.tx_count || a.inflight || b.inflight); ++step, ++now)
    {
        UL_Status sa = UP_Service(&pa, now, 4096), sb = UP_Service(&pb, now, 4096);
        CHECK(sa >= 0 && sb >= 0);
        deliver(&a, &b, 0);
        deliver(&b, &a, 0);
        check_receive(&pa, &ar);
        check_receive(&pb, &br);
    }
    check_receive(&pa, &ar);
    check_receive(&pb, &br);
    CHECK(pa.tx_count == 0 && pb.tx_count == 0);
    CHECK(ar == pb.next_tx && br == pa.next_tx);
    CHECK(pa.retransmits && pb.retransmits && pa.invalid_frames && pb.invalid_frames);
    CHECK(pa.duplicates && pb.duplicates && pa.rx_backpressure && pb.rx_backpressure);
    printf("protocol: 500,000 full-duplex loss/fault steps, %" PRIu32 " + %" PRIu32
           " ordered payloads delivered once\n",
           ar - 1U, br - 1U);
    /* ACK must not retire unsent data; wrong sessions and full malformed frames. */
    Mock m;
    mock_init(&m);
    UP_Endpoint p = {0};
    CHECK(UP_Init(&p, &m.link, 10, 20, 10) == UL_OK);
    uint8_t wire[UL_WIRE_MAX];
    size_t n;
    CHECK(UP_Send(&p, NULL, 0, NULL) == UL_OK);
    CHECK(UP_Encode(UP_ACK, 10, 1, NULL, 0, wire, sizeof(wire), &n) == UL_OK);
    CHECK(UL_RxISR(&m.link, wire, n) == UL_OK);
    CHECK(UP_Service(&p, 0, 4096) == UL_OK);
    CHECK(p.tx_count == 1 && p.invalid_frames == 1);
    CHECK(UP_Encode(UP_ACK, 99, 1, NULL, 0, wire, sizeof(wire), &n) == UL_OK);
    CHECK(UL_RxISR(&m.link, wire, n) == UL_OK);
    CHECK(UP_Service(&p, 0, 4096) == UL_OK);
    CHECK(p.tx_count == 1);
    CHECK(UP_Encode(UP_ACK, 10, 1, NULL, 0, wire, sizeof(wire), &n) == UL_OK);
    CHECK(UL_RxISR(&m.link, wire, n) == UL_OK);
    CHECK(UP_Service(&p, 0, 4096) == UL_OK);
    CHECK(p.tx_count == 0);
    p.next_tx = UINT32_MAX - 1U;
    CHECK(UP_Send(&p, NULL, 0, NULL) == UL_OK);
    CHECK(UP_Send(&p, NULL, 0, NULL) == UL_EXHAUSTED);
    CHECK(UP_Encode(UP_DATA, 1, 0, NULL, 0, wire, sizeof(wire), &n) == UL_INVALID);
    CHECK(UP_Encode(UP_DATA, 1, 1, NULL, 0, wire, 1, &n) == UL_INVALID);
    /* Parser arbitrary byte fuzz: never deliver unverified random messages. */
    Mock f;
    mock_init(&f);
    UP_Endpoint fp = {0};
    CHECK(UP_Init(&fp, &f.link, 3, 4, 10) == UL_OK);
    for (unsigned step = 0; step < 100000U; ++step)
    {
        n = (size_t)(random32() % UL_WIRE_MAX) + 1U;
        for (size_t j = 0; j < n; ++j)
        {
            wire[j] = (uint8_t)random32();
        }
        CHECK(UL_RxISR(&f.link, wire, n) == UL_OK);
        CHECK(UP_Service(&fp, 0, 4096) == UL_OK);
        CHECK(fp.rx_count == 0 && fp.tx_count == 0);
    }
    printf("parser: 100,000 arbitrary chunks passed\n");
}

static void boundary_tests(void)
{
    uint8_t wire[UL_WIRE_MAX], bad[UL_WIRE_MAX], data[UP_PAYLOAD_MAX];
    size_t n;
    for (size_t i = 0; i < sizeof(data); ++i)
    {
        data[i] = (uint8_t)i;
    }
    CHECK(UP_Encode(UP_DATA, 2, 1, data, sizeof(data), wire, sizeof(wire), &n) == UL_OK);
    /* Every single wire bit, including COBS/delimiters/header/payload/CRC:
     * corrupt frame must never deliver; following valid frame must resync. */
    for (size_t bit = 0; bit < n * 8U; ++bit)
    {
        Mock m;
        mock_init(&m);
        UP_Endpoint p = {0};
        CHECK(UP_Init(&p, &m.link, 1, 2, 100) == UL_OK);
        memcpy(bad, wire, n);
        bad[bit / 8U] ^= (uint8_t)(1U << (bit % 8U));
        CHECK(UL_RxISR(&m.link, bad, n) == UL_OK);
        CHECK(UP_Service(&p, 0, 4096) == UL_OK);
        CHECK(p.rx_count == 0);
        CHECK(UL_RxISR(&m.link, wire, n) == UL_OK);
        CHECK(UP_Service(&p, 0, 4096) == UL_OK);
        UP_Message message;
        CHECK(UP_Receive(&p, &message) == UL_OK);
        CHECK(message.size == sizeof(data) && memcmp(message.data, data, sizeof(data)) == 0);
        CHECK(UP_Receive(&p, &message) == UL_EMPTY);
    }
    Mock m;
    mock_init(&m);
    UP_Endpoint p = {0};
    CHECK(UP_Init(&p, &m.link, 1, 2, 100) == UL_OK);
    for (uint32_t seq = 1; seq <= UP_RX_SLOTS + 1U; ++seq)
    {
        CHECK(UP_Encode(UP_DATA, 2, seq, NULL, 0, wire, sizeof(wire), &n) == UL_OK);
        CHECK(UL_RxISR(&m.link, wire, n) == UL_OK);
        UL_Status status = UP_Service(&p, 0, 4096);
        CHECK(status == UL_OK || status == UL_WOULD_BLOCK);
        if (m.inflight)
        {
            complete(&m);
        }
    }
    CHECK(p.rx_count == UP_RX_SLOTS && p.next_rx == UP_RX_SLOTS + 1U && p.rx_backpressure == 1);
    UP_Message message;
    CHECK(UP_Receive(&p, &message) == UL_OK && message.sequence == 1);
    CHECK(UL_RxISR(&m.link, wire, n) == UL_OK);
    CHECK(UP_Service(&p, 0, 4096) == UL_OK);
    CHECK(p.rx_count == UP_RX_SLOTS && p.next_rx == UP_RX_SLOTS + 2U);
    /* Receiver accepts last usable sequence once, never wraps to zero. */
    p.rx_count = 0;
    p.rx_tail = p.rx_head;
    p.next_rx = UINT32_MAX - 1U;
    CHECK(UP_Encode(UP_DATA, 2, UINT32_MAX - 1U, NULL, 0, wire, sizeof(wire), &n) == UL_OK);
    CHECK(UL_RxISR(&m.link, wire, n) == UL_OK);
    CHECK(UP_Service(&p, 0, 4096) == UL_OK);
    CHECK(p.next_rx == UINT32_MAX && p.rx_count == 1);
    CHECK(UL_RxISR(&m.link, wire, n) == UL_OK);
    CHECK(UP_Service(&p, 0, 4096) == UL_OK);
    CHECK(p.next_rx == UINT32_MAX && p.rx_count == 1);
    printf("boundaries: every single frame bit corrupted, resync, queue pressure, sequence "
           "exhaustion passed\n");
}

static uint32_t primask;
static HAL_StatusTypeDef tx_result = HAL_OK, rx_result = HAL_OK, abort_result = HAL_OK;
static uint8_t *hal_tx;
static uint16_t hal_size;

uint32_t __get_PRIMASK(void)
{
    return primask;
}

void __disable_irq(void)
{
    primask = 1;
}

void __set_PRIMASK(uint32_t k)
{
    CHECK(k <= 1U);
    primask = k;
}

void __DMB(void)
{
}

HAL_StatusTypeDef HAL_UART_Transmit_DMA(UART_HandleTypeDef *u, uint8_t *b, uint16_t n)
{
    CHECK(primask == 1);
    if (tx_result == HAL_OK)
    {
        hal_tx = b;
        hal_size = n;
        u->hdmatx->Instance->CR = DMA_SxCR_EN;
    }
    return tx_result;
}

HAL_StatusTypeDef HAL_UARTEx_ReceiveToIdle_DMA(UART_HandleTypeDef *u, uint8_t *b, uint16_t n)
{
    CHECK(primask == 1 && b && n == UL_DMA_RX_BYTES);
    if (rx_result == HAL_OK)
    {
        u->hdmarx->Instance->NDTR = n;
        u->hdmarx->Instance->CR = DMA_SxCR_EN;
    }
    return rx_result;
}

HAL_StatusTypeDef HAL_UART_Abort(UART_HandleTypeDef *u)
{
    CHECK(primask == 0);
    if (abort_result == HAL_OK)
    {
        u->hdmarx->Instance->CR = 0;
        u->hdmatx->Instance->CR = 0;
        hal_tx = NULL;
    }
    return abort_result;
}

static void adapter_tests(void)
{
    DMA_Stream_TypeDef rs = {0}, ts = {0};
    DMA_HandleTypeDef r = {0}, t = {0};
    UART_HandleTypeDef u = {0}, other = {0};
    r.Instance = &rs;
    t.Instance = &ts;
    u.Instance = &u;
    u.hdmarx = &r;
    u.hdmatx = &t;
    r.Parent = &u;
    t.Parent = &u;
    r.Init.Mode = DMA_CIRCULAR;
    t.Init.Direction = DMA_MEMORY_TO_PERIPH;
    r.Init.MemInc = DMA_MINC_ENABLE;
    t.Init.MemInc = DMA_MINC_ENABLE;
    u.Init.WordLength = UART_WORDLENGTH_8B;
    u.Init.StopBits = UART_STOPBITS_1;
    u.Init.Mode = UART_MODE_TX_RX;
    u.Init.BaudRate = 115200;
    UL_STM32 port = {0};
    UL_Link link = {0};
    r.Init.Mode = DMA_NORMAL;
    CHECK(UL_STM32_Init(&port, &link, &u, 100) == UL_INVALID);
    r.Init.Mode = DMA_CIRCULAR;
    CHECK(UL_STM32_Init(&port, &link, &u, 100) == UL_OK);
    CHECK(UL_STM32_Init(&port, &link, &u, 100) == UL_NOT_READY);
    uint8_t out[UL_DMA_RX_BYTES];
    size_t n;
    uint32_t produced = 0, consumed = 0;
    /* Live cursor advances, delayed callback sizes deliberately stale. */
    for (unsigned step = 0; step < 100000U; ++step)
    {
        unsigned chunk = random32() % 400U + 1U;
        for (unsigned j = 0; j < chunk; ++j)
        {
            port.dma_rx[produced % UL_DMA_RX_BYTES] = (uint8_t)produced;
            ++produced;
        }
        rs.NDTR = UL_DMA_RX_BYTES - (produced % UL_DMA_RX_BYTES);
        primask = step & 1U;
        UL_STM32_RxEvent(&port, &u, (step & 1U) ? 512U : 1024U);
        CHECK(primask == (step & 1U));
        primask = 0;
        UL_STM32_RxEvent(&port, &u, 512); /* duplicate/stale event must not replay */
        UL_STM32_RxEvent(&port, &other, 512);
        CHECK(UL_Read(&link, out, sizeof(out), &n) == UL_OK && n == chunk);
        for (size_t j = 0; j < n; ++j)
        {
            CHECK(out[j] == (uint8_t)consumed++);
        }
    }
    CHECK(produced == consumed);
    uint8_t b[] = {1, 2, 3};
    CHECK(UL_Write(&link, b, sizeof(b)) == UL_OK);
    CHECK(UL_Service(&link, 0) == UL_OK && hal_size == 3 && hal_tx[1] == 2);
    UL_STM32_TxComplete(&port, &other);
    CHECK(!link.done);
    UL_STM32_TxComplete(&port, &u);
    CHECK(UL_Service(&link, 1) == UL_OK && link.tx_count == 0);
    UL_STM32_Error(&port, &other);
    CHECK(UL_GetFault(&link) == UL_OK);
    /* RX line noise (framing/noise/parity/overrun): reception re-armed, the link stays up */
    static const uint32_t line_errors[] = {HAL_UART_ERROR_FE, HAL_UART_ERROR_NE, HAL_UART_ERROR_PE,
                                           HAL_UART_ERROR_ORE, HAL_UART_ERROR_FE | HAL_UART_ERROR_NE};
    for (unsigned k = 0; k < sizeof(line_errors) / sizeof(line_errors[0]); ++k)
    {
        u.ErrorCode = line_errors[k];
        UL_STM32_Error(&port, &u);
        CHECK(UL_GetFault(&link) == UL_OK && port.accepting && port.rx_position == 0);
    }
    u.ErrorCode = HAL_UART_ERROR_FE; /* HAL still busy with the abort: cannot re-arm -> link error */
    u.RxState = HAL_UART_STATE_BUSY_RX;
    UL_STM32_Error(&port, &u);
    CHECK(UL_GetFault(&link) == UL_IO);
    u.RxState = HAL_UART_STATE_READY;
    CHECK(UL_STM32_Restart(&port) == UL_OK && UL_GetFault(&link) == UL_OK);
    u.ErrorCode = HAL_UART_ERROR_FE; /* re-arm refused by the HAL -> link error */
    rx_result = HAL_ERROR;
    UL_STM32_Error(&port, &u);
    CHECK(UL_GetFault(&link) == UL_IO && !port.accepting);
    rx_result = HAL_OK;
    CHECK(UL_STM32_Restart(&port) == UL_OK);
    u.ErrorCode = HAL_UART_ERROR_DMA | HAL_UART_ERROR_FE; /* DMA error is never "noise" */
    UL_STM32_Error(&port, &u);
    CHECK(UL_GetFault(&link) == UL_IO);
    u.ErrorCode = 0;
    CHECK(UL_STM32_Restart(&port) == UL_OK);
    UL_STM32_Error(&port, &u);
    CHECK(UL_GetFault(&link) == UL_IO);
    abort_result = HAL_TIMEOUT;
    CHECK(UL_STM32_Restart(&port) == UL_IO && !port.accepting);
    abort_result = HAL_OK;
    CHECK(UL_STM32_Restart(&port) == UL_OK);
    UL_STM32_RxEvent(&port, &u, 0);
    CHECK(UL_GetFault(&link) == UL_IO);
    CHECK(UL_STM32_Restart(&port) == UL_OK);
    rs.NDTR = 1025;
    UL_STM32_RxEvent(&port, &u, 1);
    CHECK(UL_GetFault(&link) == UL_IO);
    for (int failure = HAL_ERROR; failure <= HAL_TIMEOUT; ++failure)
    {
        CHECK(UL_STM32_Restart(&port) == UL_OK);
        tx_result = (HAL_StatusTypeDef)failure;
        CHECK(UL_Write(&link, b, 3) == UL_OK);
        CHECK(UL_Service(&link, 0) == UL_IO);
        CHECK(link.tx_count == 1 && !link.active);
    }
    tx_result = HAL_OK;
    rx_result = HAL_ERROR;
    CHECK(UL_STM32_Restart(&port) == UL_IO && !port.accepting);
    rx_result = HAL_OK;
    CHECK(UL_STM32_Restart(&port) == UL_OK);
    CHECK(UL_STM32_Stop(&port) == UL_OK && !port.accepting);
    abort_result = HAL_TIMEOUT;
    CHECK(UL_STM32_Deinit(&port) == UL_IO && port.attached && link.initialized);
    abort_result = HAL_OK;
    CHECK(UL_STM32_Deinit(&port) == UL_OK && !port.attached && !link.initialized);
    CHECK(UL_STM32_Init(&port, &link, &u, 100) == UL_OK);
    CHECK(UL_STM32_Deinit(&port) == UL_OK);
    printf("STM32 adapter: 100,000 cursor/IRQ-order steps + HAL failures passed\n");
}

int main(void)
{
    transport_tests();
    protocol_tests();
    boundary_tests();
    adapter_tests();
    printf("PASS: %" PRIu64 " checked invariants; 1,950,000 randomized/model steps\n", checks);
    return 0;
}

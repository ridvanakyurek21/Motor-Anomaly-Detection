#include "app_core.h"
static AppControl state;

static int motor(void *ctx, unsigned op, int32_t arg)
{
    (void)ctx;
    (void)op;
    (void)arg;
    return 0;
}

void bench_init(void)
{
    AppControlInit(&state, 123, true, motor, 0);
}

int bench_command(const uint8_t *bytes, uint32_t now, uint8_t *out)
{
    AppCommand command;
    if (!AppDecodeCommand(bytes, 24, &command))
        return -1;
    AppResult result = AppExecute(&state, &command, now);
    size_t n = AppEncodeResult(&state, &result, out);
    AppPut32(out + n, now);
    return (int)n + 4;
}

void bench_tick(uint32_t now)
{
    AppControlTick(&state, now);
}

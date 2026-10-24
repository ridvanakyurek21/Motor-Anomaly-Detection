#include "app_core.h"

static int motor(void *ctx, unsigned op, int32_t value)
{
    (void)ctx;
    (void)op;
    (void)value;
    return 0;
}

int application_command(const uint8_t *input, size_t length, uint32_t now, uint8_t *output)
{
    AppCommand c;
    if (!AppDecodeCommand(input, length, &c))
    {
        return -1;
    }
    AppControl a;
    AppControlInit(&a, 123, true, motor, 0);
    AppResult r = AppExecute(&a, &c, now);
    return (int)AppEncodeResult(&a, &r, output);
}

int application_sample(uint8_t *out)
{
    AppSpool spool;
    AppSpoolInit(&spool, 123);
    AppSample sample = {1, 1, 1000, 1, 0, {-1, 2, 3}};
    if (!AppSpoolPush(&spool, &sample))
    {
        return -1;
    }
    for (unsigned i = 0; i < APP_SAMPLE_BYTES; ++i)
    {
        out[i] = spool.records[0].bytes[i];
    }
    return APP_SAMPLE_BYTES;
}

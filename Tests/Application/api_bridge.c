#include "app_core.h"
static AppControl control;
static unsigned applies;
static int apply_mode;

static int motor(void *ctx, unsigned op, int32_t value)
{
    (void)ctx;
    (void)op;
    (void)value;
    return 0;
}

static int configure(void *ctx, const AppConfig *config)
{
    (void)ctx;
    (void)config;
    ++applies;
    return apply_mode;
}

static int diagnostics(void *ctx, uint32_t sensor, uint32_t *out)
{
    (void)ctx;
    if (sensor)
    {
        out[0] = sensor;
        out[1] = 100;
        out[2] = 1;
        out[3] = UINT32_MAX - 4U;
        out[7] = 1;
    }
    else
    {
        out[0] = 0x0e000000;
        out[13] = 512;
    }
    return apply_mode > 0 ? 1 : 0;
}

void api_init(uint32_t boot)
{
    applies = 0;
    apply_mode = 0;
    AppControlInit(&control, boot, true, motor, 0);
    control.api.configure = configure;
    control.api.diagnostics = diagnostics;
}

void api_mode(int mode)
{
    apply_mode = mode;
}

unsigned api_applies(void)
{
    return applies;
}

uint32_t api_setting(unsigned key)
{
    return key >= 1U && key <= APP_CONFIG_KEYS ? control.api.config.value[key - 1U] : 0U;
}

int api_acquiring(void)
{
    return control.acquiring ? 1 : 0;
}

int api_state(void)
{
    return (int)control.state;
}

int32_t api_duty(void)
{
    return control.duty;
}

void api_tick(uint32_t now)
{
    AppControlTick(&control, now);
}

int api_command(const uint8_t *data, size_t length, uint32_t now, uint8_t *out, size_t cap)
{
    AppCommand command;
    if (!AppDecodeCommand(data, length, &command))
    {
        return -1;
    }
    AppResult r = AppExecute(&control, &command, now);
    return (int)AppEncodeReply(&control, &r, now, out, cap);
}

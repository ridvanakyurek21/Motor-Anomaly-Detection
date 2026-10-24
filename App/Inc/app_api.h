#ifndef APP_API_H
#define APP_API_H
#include <stdbool.h>
#include <stdint.h>
/* Wire v1 is append-only. Existing commands 1..10 and message layouts stay fixed. */
#define APP_API_MAJOR 1U
#define APP_API_MINOR 1U
#define APP_FIRMWARE_VERSION UINT32_C(0x00010000)
#define APP_FIRMWARE_RC 1U
#define APP_API_WORDS 48U
#define APP_CONFIG_KEYS 12U
#define APP_KIND_API_RESULT 133U

enum
{
    APP_CAPABILITIES = 11,
    APP_GET_CONFIG,
    APP_SET_CONFIG,
    APP_DIAGNOSTICS,
    APP_SENSOR_DESCRIPTOR,
    APP_RESET_CONFIG,
    APP_STATUS_EXT
};

enum
{
    APP_CFG_SENSOR_MASK = 1,
    APP_CFG_ADXL_HZ,
    APP_CFG_INA_HZ,
    APP_CFG_NTC_HZ,
    APP_CFG_BME_HZ,
    APP_CFG_ENCODER_HZ,
    APP_CFG_ENCODER_CPR,
    APP_CFG_NTC_BETA,
    APP_CFG_NTC_R0,
    APP_CFG_NTC_SERIES,
    APP_CFG_SHUNT_UOHM,
    APP_CFG_INA_MAX_MA
};

typedef struct
{
    uint32_t value[APP_CONFIG_KEYS];
} AppConfig;

typedef int (*AppConfigureFn)(void *, const AppConfig *);
typedef int (*AppDiagnosticsFn)(void *, uint32_t, uint32_t *);

typedef struct
{
    AppConfig config;
    uint32_t revision, selector, word[APP_API_WORDS];
    uint8_t count;
    AppConfigureFn configure;
    AppDiagnosticsFn diagnostics;
    void *context;
} AppApi;

void AppConfigDefaults(AppConfig *);
bool AppConfigValid(const AppConfig *);
#endif
